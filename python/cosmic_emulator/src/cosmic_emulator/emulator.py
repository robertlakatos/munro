"""The emulator core: (scene, capsule poses, time step) → raw detector records (spec sections 3 and 5).

One :class:`Emulator` serves every capsule of the environment file (ADR-0003). Each call of
:meth:`Emulator.step` covers the simulation time since the previous call; the physical exposure runs
``time_acceleration`` times faster (spec section 3). Per capsule and step:

* **muons** (``docs/physics_models.md`` sections 2-3, 5.1): the number crossing the generation plane is
  Poisson with mean A · rate · exposure; each is sampled, traced upward through the scene, slowed down to
  the top face of the tracker (absorbed if it stops), scattered there (Highland), and only then tested
  for the 3-plane coincidence and turned into tracker hits (T16);
* **neutrons** (section 4, 5.2): pulses are Poisson with the expected rate at the module position;
* **housekeeping** and **neutron truth** once per simulated second.

The generation plane is horizontal, through the highest corner of the top plane's active volume, and
covers every line that crosses that volume for zenith angles up to θ_max: the projection of the
volume enlarged by its height times tan θ_max. Scattering turns each line about its point on this
plane, so the margin uses the largest zenith angle of a line through the top and bottom planes
instead if that exceeds θ_max (a strongly tilted pod): the region then holds every muon that scattering can
carry into the acceptance (tested). Muons are generated at the
detector instead of on a plane above the scene (section 2.4): the sky flux is uniform over horizontal
planes, so this samples the same lines, and the scene enters through the opacity along each line (QUESTIONS.md Q32).

Record ids: ``MuonEvent.event_id`` and ``NeutronPulse.pulse_id`` count from 0 per capsule without gaps.
Truth is published for every muon whose straight line crosses all three planes and for every muon
that reaches the detector and whose scattered line crosses them; its direction is the travel through
the scene, before scattering. A ``MuonTruth`` of a muon that gave no event (absorbed, or no 3-plane
coincidence after scattering and thresholds) carries ``TRUTH_ONLY_ID_BASE`` plus its own counter, so
truth never leaks into the gaps of the event stream (QUESTIONS.md Q33).

A consumer that never reads truth can switch it off (``truth=False``), and the capsules can be split over
several emulators (``active``): every capsule has its own random streams and every pod's geometry stays
in the scene, so a capsule's records do not depend on which emulator produces them (T14).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_core.config import EnvironmentConfig
from cosmic_core.frames import CAPSULE_FOOTPRINT, MUON_DETECTOR_LINK, NEUTRON_DETECTOR_LINK, translation_m
from cosmic_core.rng import make_generator
from cosmic_core.units import NS_PER_S
from cosmic_emulator import detector, neutron_field, records, shielding, transport
from cosmic_emulator.backends import Backend, ReferenceBackend
from cosmic_emulator.geometry import RayScene, Solid, placed
from cosmic_emulator.models import muon
from cosmic_emulator.muon_source import MuonSource
from cosmic_emulator.poses import Pose
from cosmic_emulator.tables import DetectorResponse, EnergyThresholdTables
from cosmic_scene.raster import MoistureRaster
from cosmic_scene.usd import GeometryPrim, Scene

FloatArray = npt.NDArray[np.float64]

LOGGER: Final = logging.getLogger("cosmic_emulator")

#: Accepted values of ``cosmic_ray.muon_generator`` (section 2.1; QUESTIONS.md Q19).
MUON_GENERATORS: Final = ("guan2015_sea_level", "ecomug_sea_level")
#: QUESTION(Q33): ids of truth messages without an event.
TRUTH_ONLY_ID_BASE: Final = 1 << 63
#: Rays start this far above the generation plane, so the own tracker surface (float32 vertices) is not hit.
RAY_START_OFFSET_M: Final = 1.0e-6
DOWNWARD: Final = np.array([0.0, 0.0, -1.0])
#: QUESTION(Q31): relative humidity is not computed without a cited saturation formula.
RELATIVE_HUMIDITY_UNKNOWN: Final = math.nan
#: QUESTION(Q34): housekeeping and neutron truth at every simulated second; rates per exposure second.
HOUSEKEEPING_PERIOD_NS: Final = NS_PER_S


@dataclass
class _CapsuleState:
    """Per-capsule streams and counters."""

    capsule_id: str
    source_rng: np.random.Generator
    transport_rng: np.random.Generator
    detector_rng: np.random.Generator
    neutron_rng: np.random.Generator
    pulse_rng: np.random.Generator
    next_event_id: int = 0
    next_truth_only_id: int = TRUTH_ONLY_ID_BASE
    next_pulse_id: int = 0
    events_since_housekeeping: int = 0
    pulses_since_housekeeping: int = 0
    exposure_at_housekeeping_ns: int = 0
    warned: set[str] = field(default_factory=set)
    neutron_cache: tuple[Pose, RayScene, neutron_field.NeutronState] | None = None


@dataclass(frozen=True)
class EmulatorTables:
    """The tables the reference backend needs."""

    energy_threshold: EnergyThresholdTables
    response: DetectorResponse


class Emulator:
    """CPU reference implementation of the detector emulator."""

    def __init__(
        self,
        config: EnvironmentConfig,
        scene: Scene,
        tables: EmulatorTables,
        *,
        pod_prims: Sequence[GeometryPrim] = (),
        raster: MoistureRaster | None = None,
        backend: Backend | None = None,
        active: Collection[str] | None = None,
        truth: bool = True,
    ) -> None:
        """Prepare the static scene, the muon source and one set of random streams per capsule.

        Args:
            config: the environment file.
            scene: the loaded USD scene (static solids and terrain).
            tables: energy-threshold and detector-response tables.
            pod_prims: geometry of the pod asset in ``capsule_footprint``; placed at every pod's pose so
                pods shadow muons like other scene objects (QUESTIONS.md Q09, Q32).
            raster: the soil-moisture raster of the terrain, if any.
            backend: where the ray queries, bar crossings, muon sampling and hit generation run
                (T09); the CPU reference by default.
            active: the capsules whose records this emulator produces; all by default. Every capsule
                still needs a pose in :meth:`step`, because every pod shadows muons.
            truth: produce the ``sim/truth`` records; switch off when nothing reads them.

        Raises:
            ValueError: if the muon generator is unknown or ``active`` names an unknown capsule.
        """
        if config.cosmic_ray.muon_generator not in MUON_GENERATORS:
            raise ValueError(f"unknown muon_generator {config.cosmic_ray.muon_generator!r}; allowed {MUON_GENERATORS}")
        self.config = config
        self.tables = tables
        self.backend: Backend = backend if backend is not None else ReferenceBackend()
        response = tables.response
        self.hit_model = detector.HitModel(
            response.light_yield_pe_per_mm, response.muon_threshold_pe, response.muon_time_jitter_ps
        )
        self.acceleration = Fraction(config.simulation.time_acceleration)
        self.theta_max_rad = math.radians(config.cosmic_ray.muon_theta_max_deg)
        self.source = MuonSource(
            self.theta_max_rad, config.cosmic_ray.muon_energy_min_gev, config.cosmic_ray.muon_energy_max_gev
        )
        self.boxes = detector.bar_boxes()
        self.static_solids: tuple[Solid, ...] = RayScene.from_prims(scene.geometry).solids
        for prim in scene.geometry:
            if prim.material is None:
                LOGGER.warning(
                    "prim %s has no usable cosmic:materialId; treated as air (spec section 6, rule 3)", prim.path
                )
        self.pod_solids: tuple[Solid, ...] = RayScene.from_prims(pod_prims).solids
        self.soil: neutron_field.SoilModel | None = None
        self.terrain_paths: set[str] = set()
        if scene.terrains:
            terrain = scene.terrains[0]
            if len(scene.terrains) > 1:
                LOGGER.warning(
                    "scene has %d terrain prims; the neutron model uses %s", len(scene.terrains), terrain.path
                )
            self.soil = neutron_field.SoilModel.from_terrain(terrain, raster)
            self.terrain_paths = {terrain.path}
        else:
            LOGGER.warning("scene has no terrain prim with soil attributes; neutron emulation is disabled")
        seed = config.simulation.rng_seed
        self.capsules = {
            capsule_id: _CapsuleState(
                capsule_id,
                make_generator(seed, "muon_source", capsule_id),
                make_generator(seed, "muon_transport", capsule_id),
                make_generator(seed, "muon_detector", capsule_id),
                make_generator(seed, "neutron_counts", capsule_id),
                make_generator(seed, "neutron_pulse_shape", capsule_id),
            )
            for capsule_id in config.capsule_ids
        }
        unknown_active = sorted(set(active or ()) - set(self.capsules))
        if unknown_active:
            raise ValueError(f"active capsules {unknown_active} are not in the environment file")
        self.active: tuple[str, ...] = tuple(c for c in self.capsules if active is None or c in active)
        self.truth = truth
        self.start_ns: int | None = None
        self.previous_ns: int | None = None
        self.next_housekeeping_ns = 0
        self._scene_cache: tuple[tuple[object, ...], RayScene] | None = None
        self._shielding_cache: tuple[tuple[object, ...], shielding.ShieldingRaster | None] | None = None
        self._motion: tuple[object, ...] = ()
        self._object_paths = frozenset(solid.path for solid in self.static_solids)
        self._log_start_up()

    # --- set-up -------------------------------------------------------------------------------------
    def _log_start_up(self) -> None:
        names = ", ".join(sorted(self.tables.response.parameters()))
        LOGGER.info("needs_measurement (detector response, physics_models.md section 5): %s", names)
        LOGGER.info(
            "needs_measurement: neutron.n0_counts_per_hour = %g, attenuation length 135 g/cm2 (Q21), "
            "height factor f_h = 1 (Q23), muon site normalisation (section 2.2)",
            self.config.neutron.n0_counts_per_hour,
        )
        LOGGER.info(
            "muon source: %.4g m^-2 s^-1 through a horizontal plane, theta <= %.1f deg, E %.4g..%.4g GeV",
            self.source.rate_m2_s,
            self.config.cosmic_ray.muon_theta_max_deg,
            self.source.energy_lo_gev,
            self.source.energy_max_gev,
        )

    def exposure_ns(self, stamp_ns: int) -> int:
        """Physical exposure clock at a simulation time (spec section 3)."""
        if self.start_ns is None:
            return 0
        return round((stamp_ns - self.start_ns) * self.acceleration)

    def _ray_scene(self, poses: Mapping[str, Pose], object_poses: Mapping[str, Pose]) -> RayScene:
        key = (
            tuple((capsule_id, poses[capsule_id]) for capsule_id in self.capsules),
            tuple(sorted(object_poses.items())),
        )
        if self._scene_cache is not None and self._scene_cache[0] == key:
            return self._scene_cache[1]
        solids = [
            placed(solid, object_poses[solid.path].row_matrix(), solid.path) if solid.path in object_poses else solid
            for solid in self.static_solids
        ]
        for capsule_id in self.capsules:
            matrix = poses[capsule_id].row_matrix()
            solids += [placed(solid, matrix, f"{capsule_id}:{solid.path}") for solid in self.pod_solids]
        scene = RayScene(solids)
        self._scene_cache = (key, scene)
        return scene

    # --- stepping -----------------------------------------------------------------------------------
    def step(
        self, stamp_ns: int, poses: Mapping[str, Pose], object_poses: Mapping[str, Pose] | None = None
    ) -> list[records.Message]:
        """Advance to ``stamp_ns`` and return the messages of every capsule produced in this step.

        The first call starts the exposure clock and produces no events; housekeeping and neutron
        truth are published at simulated seconds 0, 1, 2, ...

        Args:
            stamp_ns: simulation time of the step.
            poses: pose of every capsule's ``capsule_footprint`` in ``map``.
            object_poses: optional rigid motion of scene prims for this step, by prim path: the
                transform in ``map`` applied to the prim's geometry as loaded (CLAUDE.md section 3:
                the core API does not assume a static scene; v0 scenes do not move).

        Raises:
            ValueError: if time goes backwards, a capsule has no pose or an object path is unknown.
        """
        missing = [capsule_id for capsule_id in self.capsules if capsule_id not in poses]
        if missing:
            raise ValueError(f"no pose for capsules {missing}")
        motion = dict(object_poses or {})
        unknown = sorted(set(motion) - self._object_paths)
        if unknown:
            raise ValueError(f"unknown scene prims in object_poses: {unknown}")
        if self.previous_ns is not None and stamp_ns < self.previous_ns:
            raise ValueError(f"time went backwards: {stamp_ns} ns after {self.previous_ns} ns")
        if self.start_ns is None:
            self.start_ns = stamp_ns
            self.previous_ns = stamp_ns
            self.next_housekeeping_ns = stamp_ns
        assert self.previous_ns is not None  # noqa: S101 - set above
        exposure_from = self.exposure_ns(self.previous_ns)
        exposure_to = self.exposure_ns(stamp_ns)
        publish_slow = stamp_ns >= self.next_housekeeping_ns
        scene = self._ray_scene(poses, motion)
        self._motion = tuple(sorted(motion.items()))
        messages: list[records.Message] = []
        for capsule_id in self.active:
            state, pose = self.capsules[capsule_id], poses[capsule_id]
            messages += self._muons(
                state, pose, scene, stamp_ns=stamp_ns, exposure_from=exposure_from, exposure_to=exposure_to
            )
            neutron_state = self._neutron_state(state, pose, scene)
            messages += self._neutrons(state, neutron_state, stamp_ns, exposure_from, exposure_to)
            if publish_slow:
                messages += self._slow(state, neutron_state, stamp_ns, exposure_to)
        if publish_slow:
            while self.next_housekeeping_ns <= stamp_ns:
                self.next_housekeeping_ns += HOUSEKEEPING_PERIOD_NS
        self.previous_ns = stamp_ns
        return messages

    # --- muons --------------------------------------------------------------------------------------
    # QUESTION(Q32): generation at the detector instead of on a plane above the scene.
    def _region(self, pose: Pose) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray, float]:
        offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
        half = detector.HALF_WIDTH_M
        corners = np.array(
            [
                [x, y, z]
                for x in (-half, half)
                for y in (-half, half)
                for z in (detector.TOP_PLANE_BOTTOM_M, detector.TOP_FACE_M)
            ]
        )
        corners_map = pose.apply(corners + offset)
        z_src = float(np.max(corners_map[:, 2]))
        depth = z_src - float(np.min(corners_map[:, 2]))
        heading = pose.rotation_matrix()[:, 0]
        horizontal = np.array([heading[0], heading[1], 0.0])
        norm = float(np.linalg.norm(horizontal))
        axis_u = horizontal / norm if norm > 0.0 else np.array([1.0, 0.0, 0.0])
        axis_v = np.array([-axis_u[1], axis_u[0], 0.0])
        u = corners_map @ axis_u
        v = corners_map @ axis_v
        # A scattered line turns about its point on this plane and may lean more than θ_max: the margin
        # also covers the most inclined line through the top and bottom planes (T16).
        bottom = pose.apply(detector.plane_corners(0) + offset)
        rise = corners_map[:, np.newaxis, :] - bottom[np.newaxis, :, :]
        inclined = float(np.max(np.hypot(rise[..., 0], rise[..., 1]) / rise[..., 2]))
        margin = depth * max(math.tan(self.theta_max_rad), inclined)
        low = np.array([u.min() - margin, v.min() - margin])
        high = np.array([u.max() + margin, v.max() + margin])
        return axis_u, axis_v, low, high, z_src

    def _muons(
        self,
        state: _CapsuleState,
        pose: Pose,
        scene: RayScene,
        *,
        stamp_ns: int,
        exposure_from: int,
        exposure_to: int,
    ) -> list[records.Message]:
        if exposure_to <= exposure_from:
            return []
        axis_u, axis_v, low, high, z_src = self._region(pose)
        area_m2 = float(np.prod(high - low))
        duration_s = (exposure_to - exposure_from) / NS_PER_S
        rng = state.source_rng
        count = int(rng.poisson(area_m2 * self.source.rate_m2_s * duration_s))
        if count == 0:
            return []
        sampled = self.backend.sample_muons(self.source, count, rng)
        uv = low + rng.random((count, 2)) * (high - low)
        times = np.sort(rng.integers(exposure_from, exposure_to, size=count, endpoint=False), kind="stable")
        entry = uv[:, :1] * axis_u + uv[:, 1:] * axis_v
        entry[:, 2] = z_src
        travel = sampled.travel_direction
        # Lines in the tracker frame: p_local = R^T (p_map - t) - offset.
        rotation = pose.rotation_matrix()
        offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
        local_entry = (entry - np.asarray(pose.translation_m)) @ rotation - offset
        local_travel = travel @ rotation
        column, face_energy_mev, reached, scattered = self._propagate(
            state, scene, entry=entry, travel=travel, kinetic_mev=sampled.kinetic_energy_mev, rotation=rotation
        )
        lengths, t_mid = self.backend.bar_path_lengths(local_entry, scattered, self.boxes)
        candidates = np.flatnonzero(reached & detector.in_acceptance(lengths, self.boxes))
        hits_by_muon = self._hits(state, candidates, lengths=lengths, t_mid=t_mid, face_energy_mev=face_energy_mev)
        if self.truth:
            # QUESTION(Q33): truth for every muon whose straight line crosses all three planes, and for
            # every muon that reaches the detector and whose scattered line crosses them.
            straight, _ = self.backend.bar_path_lengths(local_entry, local_travel, self.boxes)
            published = np.union1d(np.flatnonzero(detector.in_acceptance(straight, self.boxes)), candidates)
        else:
            published = np.fromiter(sorted(hits_by_muon), dtype=np.int64)
        messages: list[records.Message] = []
        truths: list[records.Message] = []
        for index in published:
            hits = hits_by_muon.get(int(index))
            if hits is not None:
                event_id = state.next_event_id
                state.next_event_id += 1
                state.events_since_housekeeping += 1
                header = records.Header(stamp_ns, records.muon_frame(state.capsule_id))
                messages.append(
                    records.Message(
                        records.topic(state.capsule_id, records.MUON_EVENTS),
                        records.MuonEvent(header, event_id, int(times[index]), hits),
                    )
                )
            else:
                event_id = state.next_truth_only_id
                state.next_truth_only_id += 1
            if not self.truth:
                continue
            truths.append(
                records.Message(
                    records.topic(state.capsule_id, records.MUON_TRUTH),
                    _truth(
                        stamp_ns,
                        event_id,
                        travel=travel[index],
                        energy_gev=float(sampled.energy_gev[index]),
                        entry=entry[index],
                        column=column,
                        row=int(index),
                        reached=bool(reached[index]),
                    ),
                )
            )
        return messages + truths

    def _propagate(
        self,
        state: _CapsuleState,
        scene: RayScene,
        *,
        entry: FloatArray,
        travel: FloatArray,
        kinetic_mev: FloatArray,
        rotation: FloatArray,
    ) -> tuple[transport.Column, FloatArray, npt.NDArray[np.bool_], FloatArray]:
        """Trace every muon through the scene, slow it down and scatter it at the tracker (sections 3.2-3.4).

        Every generated muon is scattered before the 3-plane test (section 2.4, T16): scattering
        carries muons out of the acceptance and others into it.

        Returns:
            ``(column, face_energy_mev, reached, scattered)``: the materials above each muon, its kinetic
            energy at the top face of the tracker (0 if it stopped), whether it has enough energy left to
            reach the bottom plane along its scattered direction, and that direction in the tracker frame.
        """
        upward = -travel
        segments = self.backend.segments(scene, entry + RAY_START_OFFSET_M * upward, upward)
        column = transport.build_column(segments, scene.solids)
        if np.any(column.opacity_kg_m2 > transport.OPACITY_LIMIT_KG_M2) and "opacity" not in state.warned:
            state.warned.add("opacity")
            LOGGER.warning(
                "capsule %r: path opacity above %g kg/m2 (section 3.6)", state.capsule_id, transport.OPACITY_LIMIT_KG_M2
            )
        at_face = transport.arrival(column, self.tables.energy_threshold, kinetic_mev)
        width = transport.scattering_width_rad(column, at_face)
        angles = state.transport_rng.standard_normal((len(travel), 2)) * width[:, np.newaxis]
        scattered = transport.rotate_directions(travel, angles[:, 0], angles[:, 1]) @ rotation
        alive = np.isfinite(at_face.kinetic_energy_mev)
        face_energy_mev = np.where(alive, at_face.kinetic_energy_mev, 0.0)
        threshold_mev = transport.detector_threshold_mev(self.tables.energy_threshold, scattered[:, 2])
        return column, face_energy_mev, alive & (face_energy_mev >= threshold_mev), scattered

    def _hits(
        self,
        state: _CapsuleState,
        rows: npt.NDArray[np.int64],
        *,
        lengths: FloatArray,
        t_mid: FloatArray,
        face_energy_mev: FloatArray,
    ) -> dict[int, tuple[records.MuonHit, ...]]:
        """Turn the scattered muons that reached the detector and cross all three planes into hits (section 5.1)."""
        if len(rows) == 0:
            return {}
        _, beta = muon.momentum_beta(face_energy_mev[rows])
        speed_m_s = np.maximum(np.asarray(beta), np.finfo(np.float64).tiny) * detector.SPEED_OF_LIGHT_M_S
        fired = self.backend.fire(
            lengths[rows], t_mid[rows], speed_m_s, self.boxes, model=self.hit_model, rng=state.detector_rng
        )
        result: dict[int, tuple[records.MuonHit, ...]] = {}
        for row, muon_hits in zip(rows, fired, strict=True):
            if muon_hits is None:
                continue
            channels, amplitudes, times_ps = muon_hits
            result[int(row)] = tuple(
                records.MuonHit(
                    channel_id=int(channel),
                    plane=int(self.boxes.plane[channel]),
                    layer=int(self.boxes.layer[channel]),
                    bar=int(self.boxes.bar[channel]),
                    amplitude_pe=float(amplitude),
                    time_offset_ps=int(time_ps),
                )
                for channel, amplitude, time_ps in zip(channels, amplitudes, times_ps, strict=True)
            )
        return result

    # --- neutrons -----------------------------------------------------------------------------------
    def _neutron_state(self, state: _CapsuleState, pose: Pose, scene: RayScene) -> neutron_field.NeutronState | None:
        """The neutron field at the module; reused while the pose and the scene stay the same (T09)."""
        if self.soil is None:
            return None
        cached = state.neutron_cache
        if cached is not None and cached[0] == pose and cached[1] is scene:
            return cached[2]
        result = self._evaluate_neutron_state(state, pose, scene)
        state.neutron_cache = (pose, scene, result)
        return result

    def _shielding(self, scene: RayScene) -> shielding.ShieldingRaster | None:
        """Shielding raster of the scene objects (section 4.8), rebuilt only when they move; pods excluded."""
        if self._shielding_cache is not None and self._shielding_cache[0] == self._motion:
            return self._shielding_cache[1]
        objects = [solid for solid in scene.solids if solid.path in self._object_paths]
        raster = shielding.shielding_raster(objects, ground_paths=frozenset(self.terrain_paths))
        self._shielding_cache = (self._motion, raster)
        return raster

    def _evaluate_neutron_state(self, state: _CapsuleState, pose: Pose, scene: RayScene) -> neutron_field.NeutronState:
        assert self.soil is not None  # noqa: S101 - checked by the caller
        module = pose.apply(np.array([translation_m(NEUTRON_DETECTOR_LINK, CAPSULE_FOOTPRINT)]))
        height = float(scene.first_hit_m(module, DOWNWARD[np.newaxis, :], self.terrain_paths)[0])
        if not math.isfinite(height):
            height = float(module[0, 2])
            self._warn_once(
                state, "terrain", "no terrain below the neutron module; height taken from map z = %.3f m", height
            )
        atmosphere = self.config.atmosphere
        result = neutron_field.evaluate(
            self.soil,
            module[0],
            height,
            n0_counts_per_hour=self.config.neutron.n0_counts_per_hour,
            reference_pressure_pa=self.config.site.reference_pressure_pa,
            pressure_pa=atmosphere.pressure_pa,
            humidity_g_m3=atmosphere.absolute_humidity_g_m3,
            intensity_scale=self.config.cosmic_ray.intensity_scale,
            shielding=self._shielding(scene),
        )
        if result.clamped_height:
            self._warn_once(
                state, "height", "neutron module height %.3f m outside 0.1-1.5 m; clamped (section 4.5)", height
            )
        if result.clamped_footprint_domain:
            self._warn_once(
                state, "footprint", "footprint parameters clamped to h 0-25 g/m3, theta 0.02-0.50 (section 4.3)"
            )
        if result.below_calibration_range:
            self._warn_once(
                state,
                "calibration",
                "water equivalent %.4f kg/kg below 0.02 (section 4.2)",
                result.water_equivalent_kg_kg,
            )
        return result

    @staticmethod
    def _warn_once(state: _CapsuleState, key: str, message: str, *args: object) -> None:
        if key not in state.warned:
            state.warned.add(key)
            LOGGER.warning("capsule %r: " + message, state.capsule_id, *args)

    def _neutrons(
        self,
        state: _CapsuleState,
        neutron_state: neutron_field.NeutronState | None,
        stamp_ns: int,
        exposure_from: int,
        exposure_to: int,
    ) -> list[records.Message]:
        if neutron_state is None or exposure_to <= exposure_from:
            return []
        response = self.tables.response
        duration_s = (exposure_to - exposure_from) / NS_PER_S
        neutrons = int(state.neutron_rng.poisson(neutron_state.expected_rate_hz * duration_s))
        gammas = int(state.neutron_rng.poisson(response.gamma_rate_hz * duration_s))
        total = neutrons + gammas
        if total == 0:
            return []
        times = state.neutron_rng.integers(exposure_from, exposure_to, size=total, endpoint=False)
        is_gamma = np.arange(total) >= neutrons
        order = np.argsort(times, kind="stable")
        rng = state.pulse_rng
        channel = (rng.random(total) >= response.neutron_channel0_probability).astype(np.int64)
        amplitude = _truncated_normal(
            rng, response.neutron_amplitude_mean_pe, response.neutron_amplitude_sigma_pe, total
        )
        psd = np.where(
            is_gamma,
            rng.normal(response.gamma_psd_mean, response.gamma_psd_sigma, total),
            rng.normal(response.neutron_psd_mean, response.neutron_psd_sigma, total),
        )
        messages = []
        for index in order:
            header = records.Header(stamp_ns, records.neutron_frame(state.capsule_id))
            pulse = records.NeutronPulse(
                header,
                state.next_pulse_id,
                int(times[index]),
                int(channel[index]),
                float(amplitude[index]),
                float(psd[index]),
            )
            state.next_pulse_id += 1
            messages.append(records.Message(records.topic(state.capsule_id, records.NEUTRON_PULSES), pulse))
        state.pulses_since_housekeeping += total
        return messages

    # --- housekeeping -------------------------------------------------------------------------------
    def _slow(
        self,
        state: _CapsuleState,
        neutron_state: neutron_field.NeutronState | None,
        stamp_ns: int,
        exposure_to: int,
    ) -> list[records.Message]:
        elapsed_s = (exposure_to - state.exposure_at_housekeeping_ns) / NS_PER_S
        muon_rate = state.events_since_housekeeping / elapsed_s if elapsed_s > 0.0 else 0.0
        neutron_rate = state.pulses_since_housekeeping / elapsed_s if elapsed_s > 0.0 else 0.0
        state.events_since_housekeeping = 0
        state.pulses_since_housekeeping = 0
        state.exposure_at_housekeeping_ns = exposure_to
        atmosphere = self.config.atmosphere
        housekeeping = records.DetectorHousekeeping(
            header=records.Header(stamp_ns, records.housekeeping_frame(state.capsule_id)),
            interface_version=records.INTERFACE_VERSION,
            capsule_id=state.capsule_id,
            temperature_c=atmosphere.temperature_c,
            pressure_pa=atmosphere.pressure_pa,
            relative_humidity=RELATIVE_HUMIDITY_UNKNOWN,
            absolute_humidity_g_m3=atmosphere.absolute_humidity_g_m3,
            sipm_bias_v=self.tables.response.sipm_bias_v,
            time_acceleration=float(self.config.simulation.time_acceleration),
            muon_rate_hz=muon_rate,
            neutron_rate_hz=neutron_rate,
        )
        messages = [records.Message(records.topic(state.capsule_id, records.HOUSEKEEPING), housekeeping)]
        if neutron_state is not None and self.truth:
            truth = records.NeutronTruth(
                header=records.Header(stamp_ns, records.TRUTH_FRAME),
                expected_rate_hz=neutron_state.expected_rate_hz,
                footprint_soil_moisture=neutron_state.footprint_soil_moisture_m3_m3,
                footprint_radius_m=neutron_state.footprint_radius_m,
            )
            messages.append(records.Message(records.topic(state.capsule_id, records.NEUTRON_TRUTH), truth))
        return messages


def _truth(
    stamp_ns: int,
    event_id: int,
    *,
    travel: FloatArray,
    energy_gev: float,
    entry: FloatArray,
    column: transport.Column,
    row: int,
    reached: bool,
) -> records.MuonTruth:
    """MuonTruth of one muon; materials and path lengths in the order of travel (top first)."""
    order = range(column.material.shape[1] - 1, -1, -1)
    materials = tuple(column.material_ids[column.material[row, k]] for k in order if column.length_m[row, k] > 0.0)
    lengths = tuple(float(column.length_m[row, k]) for k in order if column.length_m[row, k] > 0.0)
    return records.MuonTruth(
        header=records.Header(stamp_ns, records.TRUTH_FRAME),
        event_id=event_id,
        direction=(float(travel[0]), float(travel[1]), float(travel[2])),
        energy_gev=energy_gev,
        entry_point=(float(entry[0]), float(entry[1]), float(entry[2])),
        opacity_kg_m2=float(column.opacity_kg_m2[row]),
        reached_detector=reached,
        material_ids=materials,
        path_lengths_m=lengths,
    )


def _truncated_normal(rng: np.random.Generator, mean: float, sigma: float, count: int) -> FloatArray:
    """Gaussian truncated at 0 by redrawing negative values (section 5.2)."""
    values = rng.normal(mean, sigma, count)
    negative = np.flatnonzero(values < 0.0)
    while len(negative) > 0:
        values[negative] = rng.normal(mean, sigma, len(negative))
        negative = negative[values[negative] < 0.0]
    return values
