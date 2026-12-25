"""The Warp backend (T09): kernels of :mod:`cosmic_emulator.backends.warp_kernels` behind :class:`Backend`.

Ray queries and bar crossings always run in kernels; their float64 results are the reference's. The
hits of each solid are then sorted, merged and paired by the same host code as the reference
(:meth:`cosmic_emulator.geometry.RayScene.assemble`).

With ``rng="host"`` muon sampling and hit generation are the reference's, so the event stream is
the reference's. With ``rng="device"`` they run in kernels; each call draws one 31-bit seed from
the component's host stream, so runs stay reproducible on one device.

The hierarchy of a scene is built once per :class:`RayScene` object (the emulator keeps one per set
of poses) from the reference's triangle chunks: a top-down median split of the chunk centres along the
axis of largest extent, stored in depth-first order with miss links.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

import numpy as np
import numpy.typing as npt
import warp as _warp

from cosmic_emulator import detector
from cosmic_emulator.backends import DEVICES, RNG_MODES, warp_kernels
from cosmic_emulator.geometry import (
    CHUNK_TRIANGLES,
    PARALLEL_EPSILON,
    RayScene,
    Segments,
    merge_duplicates,
    ragged_to_matrix,
)
from cosmic_emulator.models import muon
from cosmic_emulator.muon_source import (
    BATCH_FACTOR,
    MIN_BATCH,
    PROPOSAL_EXPONENT,
    EnvelopeError,
    MuonSource,
    SampledMuons,
)

if TYPE_CHECKING:
    from cosmic_emulator.detector import BarBoxes, Fired, HitModel

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]

LOGGER: Final = logging.getLogger("cosmic_emulator")
#: Warp has partial type information; the host side treats it as dynamic.
wp: Any = _warp
#: Hit slots per ray of the first trace; a ray with more hits makes the trace run again, wider.
INITIAL_HIT_CAPACITY: Final = 16
#: Seeds of the device generator are drawn from [0, 2^31) (``wp.rand_init`` takes an int32).
SEED_LIMIT: Final = 1 << 31
INF: Final = math.inf


@dataclass(frozen=True)
class _DeviceScene:
    """A scene's triangles and hierarchy on the device."""

    node_low: Any
    node_high: Any
    node_chunk: Any
    node_miss: Any
    chunk_start: Any
    chunk_count: Any
    v0: Any
    v1: Any
    v2: Any
    triangle_solid: IntArray


def _build_hierarchy(low: FloatArray, high: FloatArray) -> tuple[FloatArray, FloatArray, IntArray, IntArray]:
    """Depth-first nodes (low, high, chunk or −1, miss link) over chunk boxes."""
    node_low: list[FloatArray] = []
    node_high: list[FloatArray] = []
    node_chunk: list[int] = []
    node_miss: list[int] = []
    centres = 0.5 * (low + high)

    def build(chunks: IntArray) -> None:
        index = len(node_chunk)
        node_low.append(low[chunks].min(axis=0))
        node_high.append(high[chunks].max(axis=0))
        node_miss.append(-1)
        if len(chunks) == 1:
            node_chunk.append(int(chunks[0]))
        else:
            node_chunk.append(warp_kernels.INNER_NODE)
            points = centres[chunks]
            axis = int(np.argmax(points.max(axis=0) - points.min(axis=0)))
            ranked = chunks[np.argsort(points[:, axis], kind="stable")]
            half = len(ranked) // 2
            build(ranked[:half])
            build(ranked[half:])
        node_miss[index] = len(node_chunk)

    build(np.arange(len(low)))
    return np.array(node_low), np.array(node_high), np.array(node_chunk), np.array(node_miss)


class WarpBackend:
    """Warp kernels on the CPU or a CUDA device."""

    name = "warp"

    def __init__(self, *, device: str = "auto", rng: str = "host") -> None:
        """Initialise Warp and pick the device.

        Raises:
            ValueError: if the device or random-number mode is unknown, or CUDA is requested but absent.
        """
        if rng not in RNG_MODES:
            raise ValueError(f"unknown rng mode {rng!r}; allowed {RNG_MODES}")
        if device not in DEVICES:
            raise ValueError(f"unknown device {device!r}; allowed {DEVICES}")
        wp.config.quiet = True  # Warp before 1.20
        if hasattr(wp, "LOG_WARNING"):  # Warp 1.20 replaced `quiet` with a log level
            wp.config.log_level = wp.LOG_WARNING
        wp.init()
        if device == "auto":
            device = "cuda" if wp.is_cuda_available() else "cpu"
        elif device == "cuda" and not wp.is_cuda_available():
            raise ValueError("device 'cuda' requested but no CUDA device is available")
        self.device = device
        self.rng = rng
        self._scene: tuple[RayScene, _DeviceScene] | None = None
        self._boxes: tuple[BarBoxes, Any, Any] | None = None
        self._source: tuple[MuonSource, dict[str, Any]] | None = None
        LOGGER.info("backend warp on %s, random numbers on the %s", device, rng)

    def _array(self, values: npt.ArrayLike, dtype: Any) -> Any:
        return wp.array(np.ascontiguousarray(values), dtype=dtype, device=self.device)

    # --- ray queries ------------------------------------------------------------------------------------
    def _device_scene(self, scene: RayScene) -> _DeviceScene:
        if self._scene is not None and self._scene[0] is scene:
            return self._scene[1]
        lows, highs, starts, counts, owners, triangles = [], [], [], [], [], []
        offset = 0
        for index, solid in enumerate(scene.solids):
            lows.append(solid.chunk_low_m)
            highs.append(solid.chunk_high_m)
            total = len(solid.triangles_m)
            chunk_starts = np.arange(0, total, CHUNK_TRIANGLES)
            starts.append(offset + chunk_starts)
            counts.append(np.minimum(CHUNK_TRIANGLES, total - chunk_starts))
            owners.append(np.full(total, index, dtype=np.int64))
            triangles.append(solid.triangles_m)
            offset += total
        all_triangles = np.concatenate(triangles)
        node_low, node_high, node_chunk, node_miss = _build_hierarchy(np.concatenate(lows), np.concatenate(highs))
        device_scene = _DeviceScene(
            node_low=self._array(node_low, wp.vec3d),
            node_high=self._array(node_high, wp.vec3d),
            node_chunk=self._array(node_chunk.astype(np.int32), wp.int32),
            node_miss=self._array(node_miss.astype(np.int32), wp.int32),
            chunk_start=self._array(np.concatenate(starts).astype(np.int32), wp.int32),
            chunk_count=self._array(np.concatenate(counts).astype(np.int32), wp.int32),
            v0=self._array(all_triangles[:, 0], wp.vec3d),
            v1=self._array(all_triangles[:, 1], wp.vec3d),
            v2=self._array(all_triangles[:, 2], wp.vec3d),
            triangle_solid=np.concatenate(owners),
        )
        self._scene = (scene, device_scene)
        return device_scene

    def segments(self, scene: RayScene, origins_m: FloatArray, directions: FloatArray) -> Segments:
        """See :meth:`Backend.segments`."""
        n = len(origins_m)
        if not scene.solids or n == 0:
            return scene.assemble(origins_m, directions, {})
        device_scene = self._device_scene(scene)
        origins = self._array(origins_m, wp.vec3d)
        rays = self._array(directions, wp.vec3d)
        capacity = INITIAL_HIT_CAPACITY
        while True:
            counts = wp.zeros(n, dtype=wp.int32, device=self.device)
            hit_t = wp.zeros((n, capacity), dtype=wp.float64, device=self.device)
            hit_cos = wp.zeros((n, capacity), dtype=wp.float64, device=self.device)
            hit_triangle = wp.zeros((n, capacity), dtype=wp.int32, device=self.device)
            wp.launch(
                warp_kernels.trace_rays,
                dim=n,
                inputs=[
                    origins,
                    rays,
                    device_scene.node_low,
                    device_scene.node_high,
                    device_scene.node_chunk,
                    device_scene.node_miss,
                    device_scene.chunk_start,
                    device_scene.chunk_count,
                    device_scene.v0,
                    device_scene.v1,
                    device_scene.v2,
                    PARALLEL_EPSILON,
                    INF,
                    capacity,
                    counts,
                    hit_t,
                    hit_cos,
                    hit_triangle,
                ],
                device=self.device,
            )
            found = counts.numpy()
            widest = int(found.max())
            if widest <= capacity:
                break
            capacity = widest
        used = np.arange(capacity)[np.newaxis, :] < found[:, np.newaxis]
        rows = np.nonzero(used)[0]
        values = hit_t.numpy()[used]
        cosines = hit_cos.numpy()[used]
        owner = device_scene.triangle_solid[hit_triangle.numpy()[used]]
        hits: dict[int, tuple[FloatArray, FloatArray]] = {}
        for index in np.unique(owner):
            mine = owner == index
            matrix, cos_matrix = ragged_to_matrix(rows[mine], values[mine], cosines[mine], n)
            hits[int(index)] = merge_duplicates(matrix, cos_matrix)
        return scene.assemble(origins_m, directions, hits)

    # --- bar crossings --------------------------------------------------------------------------------
    def bar_path_lengths(
        self, origin_m: FloatArray, direction: FloatArray, boxes: BarBoxes
    ) -> tuple[FloatArray, FloatArray]:
        """See :meth:`Backend.bar_path_lengths`."""
        n, bars = len(origin_m), len(boxes.low_m)
        if n == 0:
            return np.zeros((0, bars)), np.zeros((0, bars))
        if self._boxes is None or self._boxes[0] is not boxes:
            self._boxes = (boxes, self._array(boxes.low_m, wp.vec3d), self._array(boxes.high_m, wp.vec3d))
        _, low, high = self._boxes
        length = wp.zeros((n, bars), dtype=wp.float64, device=self.device)
        middle = wp.zeros((n, bars), dtype=wp.float64, device=self.device)
        wp.launch(
            warp_kernels.bar_chords,
            dim=(n, bars),
            inputs=[self._array(origin_m, wp.vec3d), self._array(direction, wp.vec3d), low, high, INF, length, middle],
            device=self.device,
        )
        return length.numpy(), middle.numpy()

    # --- muon source -----------------------------------------------------------------------------------
    def _source_tables(self, source: MuonSource) -> dict[str, Any]:
        if self._source is None or self._source[0] is not source:
            tables = {
                "theta_edges": self._array(source.theta_edges, wp.float64),
                "u_edges": self._array(source.u_edges, wp.float64),
                "cell_cdf": self._array(source.cell_cdf.ravel(), wp.float64),
                "envelope": self._array(source.envelope.ravel(), wp.float64),
                "bin_integral": self._array(source.bin_integral, wp.float64),
            }
            self._source = (source, tables)
        return self._source[1]

    def sample_muons(self, source: MuonSource, count: int, rng: np.random.Generator) -> SampledMuons:
        """See :meth:`Backend.sample_muons`.

        Raises:
            EnvelopeError: if a proposal lies above the envelope.
        """
        if self.rng == "host":
            return source.sample(count, rng)
        tables = self._source_tables(source)
        parts: list[tuple[FloatArray, FloatArray, FloatArray, npt.NDArray[np.bool_]]] = []
        accepted = 0
        while accepted < count:
            batch = max(MIN_BATCH, BATCH_FACTOR * (count - accepted))
            seed = int(rng.integers(0, SEED_LIMIT))
            outputs = {
                name: wp.zeros(batch, dtype=dtype, device=self.device)
                for name, dtype in (
                    ("theta", wp.float64),
                    ("u", wp.float64),
                    ("phi", wp.float64),
                    ("positive", wp.int32),
                    ("keep", wp.int32),
                    ("above", wp.int32),
                )
            }
            wp.launch(
                warp_kernels.sample_proposals,
                dim=batch,
                inputs=[
                    seed,
                    0,
                    source.theta_max_rad,
                    muon.zenith_norm(PROPOSAL_EXPONENT, source.theta_max_rad),
                    tables["theta_edges"],
                    tables["u_edges"],
                    tables["cell_cdf"],
                    tables["envelope"],
                    tables["bin_integral"],
                    source.max_integral,
                    muon.positive_fraction(),
                    *outputs.values(),
                ],
                device=self.device,
            )
            values = {name: array.numpy() for name, array in outputs.items()}
            if np.any(values["above"]):
                theta = values["theta"][values["above"] == 1][0]
                raise EnvelopeError(f"muon proposal above the envelope at theta {theta} rad")
            keep = values["keep"] == 1
            parts.append(
                (values["theta"][keep], np.exp(values["u"][keep]), values["phi"][keep], values["positive"][keep] == 1)
            )
            accepted += int(np.sum(keep))
        theta = np.concatenate([part[0] for part in parts])[:count]
        energy = np.concatenate([part[1] for part in parts])[:count]
        phi = np.concatenate([part[2] for part in parts])[:count]
        positive = np.concatenate([part[3] for part in parts])[:count]
        return SampledMuons(theta, phi, energy, positive)

    # --- hits ----------------------------------------------------------------------------------------------
    def fire(
        self,
        length_m: FloatArray,
        t_mid_m: FloatArray,
        speed_m_s: FloatArray,
        boxes: BarBoxes,
        *,
        model: HitModel,
        rng: np.random.Generator,
    ) -> list[Fired | None]:
        """See :meth:`Backend.fire`."""
        if self.rng == "host" or len(length_m) == 0:
            return detector.fire(length_m, t_mid_m, speed_m_s, boxes, model=model, rng=rng)
        n, bars = length_m.shape
        amplitude = wp.zeros((n, bars), dtype=wp.int64, device=self.device)
        time_ps = wp.zeros((n, bars), dtype=wp.int64, device=self.device)
        wp.launch(
            warp_kernels.fire_bars,
            dim=(n, bars),
            inputs=[
                int(rng.integers(0, SEED_LIMIT)),
                self._array(length_m, wp.float64),
                self._array(t_mid_m, wp.float64),
                self._array(speed_m_s, wp.float64),
                model.light_yield_pe_per_mm * detector.MM_PER_M,
                model.time_jitter_ps,
                detector.PS_PER_S,
                amplitude,
                time_ps,
            ],
            device=self.device,
        )
        amplitudes = amplitude.numpy()
        times = time_ps.numpy()
        fired = (length_m > 0.0) & (amplitudes >= model.threshold_pe)
        planes_hit = np.stack(
            [np.any(fired[:, boxes.plane == plane], axis=1) for plane in range(detector.PLANES)], axis=1
        )
        coincidence = np.all(planes_hit, axis=1)
        result: list[Fired | None] = []
        for row in range(n):
            if not coincidence[row]:
                result.append(None)
                continue
            channels = np.flatnonzero(fired[row])
            result.append((channels.astype(np.int64), amplitudes[row, channels], times[row, channels]))
        return result
