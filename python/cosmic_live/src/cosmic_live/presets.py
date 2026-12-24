"""The two demos of T13: imaging under a slab with a planned campaign, and a field drive.

Each preset fixes the scene, the time acceleration, the scripted poses and the map grids. Every value
that is not taken from the scene or the planner is a demo setting, chosen so that the maps form within
minutes on a laptop CPU (``docs/guides/live_demo.md``); none of them is physics.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cosmic_analysis.mapping import GridSpec, SoilCalibration, StructureSurvey
from cosmic_emulator.loader import Inputs, load_inputs
from cosmic_emulator.poses import Pose, Trajectory
from cosmic_emulator.scenario import CapsuleScript, Scenario, scenario_from_document, yaw_pose
from cosmic_planner import campaign
from cosmic_planner.cli import main as plan_main
from cosmic_planner.coverage import site_from_scene
from cosmic_planner.plan_io import read_plan

NS_PER_S: Final = 1_000_000_000
IMAGING: Final = "imaging"
FIELD: Final = "field"

# --- imaging under scenes/slab_void ------------------------------------------------------------------
IMAGING_SCENE: Final = "scenes/slab_void/scene.usda"
#: Exposure seconds per simulated second: 40 s of simulation give 40 000 s of exposure per position.
IMAGING_TIME_ACCELERATION: Final = 1000.0
IMAGING_STEP_S: Final = 0.5
IMAGING_MEASURE_S: Final = 40.0
#: Carrier seconds per simulated second in the animation: moves play 20 times faster than measured.
IMAGING_TIME_SCALE: Final = 0.05
# QUESTION(Q54): demo plan parameters, scaled campaign times and the in-memory time acceleration.
#: cosmic-plan settings: two pods, a field of view narrower than the flux model's 80° (a telescope sees
#: little through the slab at grazing angles), two-fold coverage.
IMAGING_PLAN_ARGS: Final = (
    "--window-h", "10", "--measure-h", "1", "--capsules", "2", "--theta-max-deg", "40", "--fold", "2",
    "--spacing-m", "0.5",
)  # fmt: skip
IMAGING_MAP_MARGIN_M: Final = 2.5
IMAGING_MAP_CELL_M: Final = 0.1

# --- field drive over scenes/soil_patchy -------------------------------------------------------------
FIELD_SCENE: Final = "scenes/soil_patchy/scene.usda"
FIELD_TIME_ACCELERATION: Final = 300.0
FIELD_STEP_S: Final = 1.0
FIELD_SPEED_M_S: Final = 4.0
FIELD_LANE_SPACING_M: Final = 50.0
FIELD_HALF_WIDTH_M: Final = 175.0
#: Deck height of the carrier, as in cosmic_pose_scripts/scenarios/field_drive.yaml (spec appendix).
FIELD_DECK_HEIGHT_M: Final = 0.40
#: Time to turn on the spot at the end of a lane, as in field_drive.yaml.
FIELD_TURN_S: Final = 6.0
FIELD_MAP_HALF_WIDTH_M: Final = 200.0
#: Map cells of about the track length that collects enough counts for a stable inversion (Q53).
FIELD_MAP_CELL_M: Final = 20.0


@dataclass(frozen=True)
class Demo:
    """Everything a live run needs."""

    name: str
    inputs: Inputs
    scenario: Scenario
    step_ns: int
    duration_ns: int
    density_grid: GridSpec | None
    structure: StructureSurvey | None
    moisture_grid: GridSpec | None
    soil: SoilCalibration | None


def _with_acceleration(inputs: Inputs, time_acceleration: float) -> Inputs:
    config = inputs.config
    simulation = dataclasses.replace(config.simulation, time_acceleration=time_acceleration)
    return dataclasses.replace(inputs, config=dataclasses.replace(config, simulation=simulation))


def _only(inputs: Inputs, capsule_ids: tuple[str, ...]) -> Inputs:
    capsules = tuple(c for c in inputs.config.capsules if c.capsule_id in capsule_ids)
    return dataclasses.replace(inputs, config=dataclasses.replace(inputs.config, capsules=capsules))


def structure_survey(inputs: Inputs) -> StructureSurvey:
    """Outer box of the one overhead structure, as the planner's site survey sees it (never the interior).

    Raises:
        ValueError: if the scene has not exactly one overhead structure.
    """
    structures = site_from_scene(inputs.scene).structures
    if len(structures) != 1:
        raise ValueError(f"{inputs.scene.path}: the imaging demo needs one overhead structure, found {len(structures)}")
    return StructureSurvey(structures[0].low_m, structures[0].high_m)


def imaging(root: Path, *, time_acceleration: float = IMAGING_TIME_ACCELERATION) -> Demo:
    """Two pods image the slab with the void, placed by a cosmic-plan campaign (T08)."""
    scene = root / IMAGING_SCENE
    with tempfile.TemporaryDirectory() as folder:
        plan_path = Path(folder) / "plan.yaml"
        if plan_main(["--scene", str(scene), *IMAGING_PLAN_ARGS, "--out", str(plan_path)]) != 0:
            raise ValueError(f"cosmic-plan failed for {scene}")
        plan = read_plan(plan_path)
    document = campaign.scenario_document(plan, measure_s=IMAGING_MEASURE_S, time_scale=IMAGING_TIME_SCALE)
    scenario = scenario_from_document(document)
    inputs = _only(_with_acceleration(load_inputs(scene, tables_root=root), time_acceleration), plan.capsules)
    survey = structure_survey(inputs)
    xs = [x for x, _ in plan.positions_m] + [plan.depot_m[0]]
    ys = [y for _, y in plan.positions_m] + [plan.depot_m[1]]
    grid = GridSpec.around(
        (min(xs) - IMAGING_MAP_MARGIN_M, max(xs) + IMAGING_MAP_MARGIN_M),
        (min(ys) - IMAGING_MAP_MARGIN_M, max(ys) + IMAGING_MAP_MARGIN_M),
        IMAGING_MAP_CELL_M,
    )
    return Demo(
        name=IMAGING,
        inputs=inputs,
        scenario=scenario,
        step_ns=round(IMAGING_STEP_S * NS_PER_S),
        duration_ns=scenario.duration_ns or 0,
        density_grid=grid,
        structure=survey,
        moisture_grid=None,
        soil=None,
    )


def lawn_mower(half_width_m: float, lane_spacing_m: float, speed_m_s: float, deck_height_m: float) -> Trajectory:
    """Back-and-forth lanes along X over the square ±half_width; the carrier turns on the spot at corners."""
    lanes = math.floor(2.0 * half_width_m / lane_spacing_m + 1e-9) + 1
    corners: list[tuple[float, float]] = []
    for lane in range(lanes):
        y = -half_width_m + lane * lane_spacing_m
        start, end = (-half_width_m, half_width_m) if lane % 2 == 0 else (half_width_m, -half_width_m)
        corners += [(start, y), (end, y)]
    times_ns: list[int] = []
    poses: list[Pose] = []
    time_s = 0.0
    for a, b in itertools.pairwise(corners):
        heading_deg = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        if poses:
            time_s += FIELD_TURN_S
        times_ns.append(round(time_s * NS_PER_S))
        poses.append(yaw_pose((a[0], a[1], deck_height_m), heading_deg))
        time_s += math.dist(a, b) / speed_m_s
        times_ns.append(round(time_s * NS_PER_S))
        poses.append(yaw_pose((b[0], b[1], deck_height_m), heading_deg))
    return Trajectory(tuple(times_ns), tuple(poses))


def field(root: Path, *, time_acceleration: float = FIELD_TIME_ACCELERATION) -> Demo:
    """One pod on the carrier deck drives lanes over the patchy field."""
    scene = root / FIELD_SCENE
    inputs = _with_acceleration(load_inputs(scene, tables_root=root), time_acceleration)
    capsule_id = inputs.config.capsule_ids[0]
    inputs = _only(inputs, (capsule_id,))
    trajectory = lawn_mower(FIELD_HALF_WIDTH_M, FIELD_LANE_SPACING_M, FIELD_SPEED_M_S, FIELD_DECK_HEIGHT_M)
    scenario = Scenario(
        clock_period_ns=round(FIELD_STEP_S * NS_PER_S),
        duration_ns=trajectory.times_ns[-1],
        capsules={capsule_id: CapsuleScript(static=False, trajectory=trajectory)},
    )
    terrain = inputs.scene.terrains[0]
    if terrain.bulk_density_kg_m3 is None or terrain.lattice_water_kg_kg is None:
        raise ValueError(f"{scene}: the terrain needs a bulk density and lattice water (spec section 6)")
    config = inputs.config
    soil = SoilCalibration(
        n0_counts_per_hour=config.neutron.n0_counts_per_hour,
        reference_pressure_pa=config.site.reference_pressure_pa,
        bulk_density_kg_m3=terrain.bulk_density_kg_m3,
        lattice_water_kg_kg=terrain.lattice_water_kg_kg,
        intensity_scale=config.cosmic_ray.intensity_scale,
    )
    half = FIELD_MAP_HALF_WIDTH_M
    return Demo(
        name=FIELD,
        inputs=inputs,
        scenario=scenario,
        step_ns=round(FIELD_STEP_S * NS_PER_S),
        duration_ns=trajectory.times_ns[-1],
        density_grid=None,
        structure=None,
        moisture_grid=GridSpec.around((-half, half), (-half, half), FIELD_MAP_CELL_M),
        soil=soil,
    )


PRESETS: Final[dict[str, Callable[..., Demo]]] = {IMAGING: imaging, FIELD: field}
