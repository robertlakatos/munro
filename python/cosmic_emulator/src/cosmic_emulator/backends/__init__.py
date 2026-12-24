"""Computation backends of the emulator (T09).

A backend runs the four costly parts of a muon step: ray queries through the scene, bar crossings in
the tracker, muon sampling and hit generation. The physics is the same in every backend
(``docs/physics_models.md``); the backends differ in where it runs:

* ``reference``: numpy on the CPU, the definition the others are tested against (default);
* ``warp``: NVIDIA Warp kernels on the CPU or a CUDA device (:mod:`cosmic_emulator.backends.warp_backend`).
  With ``rng="host"`` it draws every random number from the same host streams as the reference, so
  the event stream is the reference's; with ``rng="device"`` sampling and hit generation run in
  kernels with Warp's counter-based generator, seeded from the host streams, and agree with the
  reference statistically (``docs/guides/performance.md``).

The Warp kernels live in :mod:`cosmic_emulator.backends.warp_kernels`, free of ROS and Isaac Sim
imports, so the Isaac Sim extension (T11) can share them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Protocol

import numpy as np
import numpy.typing as npt

from cosmic_emulator import detector
from cosmic_emulator.geometry import RayScene, Segments
from cosmic_emulator.muon_source import MuonSource, SampledMuons

if TYPE_CHECKING:
    from cosmic_emulator.detector import BarBoxes, Fired, HitModel

FloatArray = npt.NDArray[np.float64]

BACKENDS: Final = ("reference", "warp")
RNG_MODES: Final = ("host", "device")
#: ``device="auto"`` picks the first CUDA device if there is one, else the CPU.
DEVICES: Final = ("auto", "cpu", "cuda")


class Backend(Protocol):
    """The costly parts of a muon step."""

    name: str

    def segments(self, scene: RayScene, origins_m: FloatArray, directions: FloatArray) -> Segments:
        """Material segments along rays (as :meth:`RayScene.segments`)."""
        ...

    def bar_path_lengths(
        self, origin_m: FloatArray, direction: FloatArray, boxes: BarBoxes
    ) -> tuple[FloatArray, FloatArray]:
        """Path length and middle parameter of every bar crossing (as :func:`detector.bar_path_lengths`)."""
        ...

    def sample_muons(self, source: MuonSource, count: int, rng: np.random.Generator) -> SampledMuons:
        """Draw ``count`` muons (as :meth:`MuonSource.sample`)."""
        ...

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
        """Hits of each muon (as :func:`detector.fire`)."""
        ...


class ReferenceBackend:
    """numpy on the CPU: the definition of the results."""

    name = "reference"

    def segments(self, scene: RayScene, origins_m: FloatArray, directions: FloatArray) -> Segments:
        """See :meth:`Backend.segments`."""
        return scene.segments(origins_m, directions)

    def bar_path_lengths(
        self, origin_m: FloatArray, direction: FloatArray, boxes: BarBoxes
    ) -> tuple[FloatArray, FloatArray]:
        """See :meth:`Backend.bar_path_lengths`."""
        return detector.bar_path_lengths(origin_m, direction, boxes)

    def sample_muons(self, source: MuonSource, count: int, rng: np.random.Generator) -> SampledMuons:
        """See :meth:`Backend.sample_muons`."""
        return source.sample(count, rng)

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
        return detector.fire(length_m, t_mid_m, speed_m_s, boxes, model=model, rng=rng)


def make_backend(name: str = "reference", *, device: str = "auto", rng: str = "host") -> Backend:
    """Create a backend by name.

    Raises:
        ValueError: if the name, device or random-number mode is unknown.
        ImportError: if ``warp`` is requested and Warp is not installed (``cosmic-emulator[warp]``).
    """
    if name not in BACKENDS:
        raise ValueError(f"unknown backend {name!r}; allowed {BACKENDS}")
    if rng not in RNG_MODES:
        raise ValueError(f"unknown rng mode {rng!r}; allowed {RNG_MODES}")
    if name == "reference":
        return ReferenceBackend()
    from cosmic_emulator.backends.warp_backend import WarpBackend  # noqa: PLC0415 - Warp is optional

    return WarpBackend(device=device, rng=rng)
