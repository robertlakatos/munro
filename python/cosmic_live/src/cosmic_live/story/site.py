"""The story demo site and its mission (T14): what the robot knows and what it plans, before anything is measured.

**What the robot knows.** The site survey and the drawings: the outer box of every structure and obstacle
with its nominal material (:class:`~cosmic_analysis.layers.DesignBox`). The scene file also holds the
truth, the defects: cavities inside the deck and roof meshes and filler prims under ``/World/defects``.
:func:`design_boxes` keeps only the outer boxes of the non-defect prims, so neither the planner nor the
mappers ever see a defect (CLAUDE.md section 5 rule 8). Only :mod:`cosmic_live.story.gold` reads the truth,
for the gold reference shown next to the reconstruction.

**What it plans.** With ``pods`` pods (T15: 1 … the number in the environment file, default
:data:`PODS`):

1. Coverage with ``cosmic_planner`` on the design site (QUESTIONS.md Q56).
2. With two pods or more, the imaging campaign for ``pods - 1`` imaging pods and the mission
   (:func:`cosmic_planner.mission.plan_mission`): survey loop, the imaging rounds, and the park survey with
   the last pod, the neutron pod, while the imaging pods measure.
3. With one pod, the deck mission (:func:`cosmic_planner.mission.plan_deck_mission`): the pod never leaves
   the deck; the carrier drives it to every imaging position it fits at, then to the park stops. It maps
   muons and neutrons at once (QUESTIONS.md Q59).
4. The emulator scenario: the mission's pod motion with simulated time = real time / time acceleration.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cosmic_analysis.layers import DesignBox, Layer
from cosmic_analysis.mapping import GridSpec, SoilCalibration, StructureSurvey
from cosmic_emulator.loader import Inputs, load_inputs
from cosmic_emulator.scenario import Scenario, scenario_from_document
from cosmic_planner import mission as missions
from cosmic_planner.coverage import Site, plan_coverage, site_from_scene
from cosmic_planner.navigation import Navigator
from cosmic_planner.plan_io import PlanFile, capsule_id
from cosmic_planner.route import CarrierModel, Route
from cosmic_planner.schedule import plan_campaign
from cosmic_scene.usd import Scene

STORY_SCENE: Final = "scenes/bridge_garage_park/scene.usda"
#: Path segment of the truth prims that fill defects (cosmic_scene.scenes.site_solids).
DEFECTS_SEGMENT: Final = "/defects/"
TERRAIN_SUFFIX: Final = "/terrain"
#: Exposure seconds per simulated second: a 10 h position takes 36 simulated seconds.
TIME_ACCELERATION: Final = 1000.0
#: Emulator step: short enough that a 10 h position spans many steps.
STEP_S: Final = 0.25
SECONDS_PER_HOUR: Final = 3600.0

# --- Imaging campaign (cosmic-plan parameters) --------------------------------------------------------
#: Pods of the default mission: four imaging pods and the neutron pod.
PODS: Final = 5
MEASURE_H: Final = 10.0
THETA_MAX_DEG: Final = 40.0
COVERAGE_FOLD: Final = 2
CANDIDATE_SPACING_M: Final = 1.5
TARGET_CELL_M: Final = 1.0
POD_CLEARANCE_M: Final = 0.10
DEPOT_M: Final = (-6.0, -14.0)

# --- Park survey ----------------------------------------------------------------------------------------
PARK_HALF_WIDTH_M: Final = 87.5
PARK_STOP_SPACING_M: Final = 25.0
PARK_STOP_H: Final = 2.0
#: Corners of the survey loop: the structures' footprint widened by this margin.
SURVEY_MARGIN_M: Final = 4.0

# --- Maps -----------------------------------------------------------------------------------------------
DENSITY_CELL_M: Final = 0.25
DENSITY_MARGIN_M: Final = 3.0
MOISTURE_CELL_M: Final = 10.0
MOISTURE_HALF_WIDTH_M: Final = 100.0
#: The imaged structures, in drawing order: (prim name, label).
LAYER_PRIMS: Final = (("bridge_deck", "Bridge deck"), ("garage_roof", "Garage roof"))


@dataclass(frozen=True)
class StoryPlan:
    """Everything the recorder needs: inputs, design, layers, mission and scenario."""

    root: Path
    inputs: Inputs
    design: tuple[DesignBox, ...]
    layers: tuple[Layer, ...]
    site: Site
    plan: PlanFile
    mission: missions.Mission
    scenario: Scenario
    density_grid: GridSpec
    moisture_grid: GridSpec
    soil: SoilCalibration
    time_acceleration: float
    step_ns: int
    #: Imaging positions left out because the carrier does not fit there (one-pod mission only).
    skipped_m: tuple[tuple[float, float], ...] = ()

    @property
    def pods(self) -> int:
        """Number of pods in the mission."""
        return len(self.inputs.config.capsule_ids)

    @property
    def duration_ns(self) -> int:
        """Simulated length of the mission (the scenario built from it always has one)."""
        if self.scenario.duration_ns is None:
            raise ValueError("the story scenario has no duration")
        return self.scenario.duration_ns


def design_scene(scene: Scene) -> Scene:
    """The scene without the defect fillers (the cavities stay inside the meshes; use :func:`design_boxes`)."""
    return dataclasses.replace(scene, geometry=tuple(p for p in scene.geometry if DEFECTS_SEGMENT not in p.path))


def design_boxes(scene: Scene) -> tuple[DesignBox, ...]:
    """Outer boxes of every structure and obstacle with its material id: the as-designed site.

    Raises:
        ValueError: if a prim has no material id.
    """
    boxes = []
    for prim in design_scene(scene).geometry:
        if prim.path.endswith(TERRAIN_SUFFIX) or len(prim.vertices_m) == 0:
            continue
        if prim.material_id is None:
            raise ValueError(f"{prim.path}: no cosmic:materialId")
        low, high = prim.vertices_m.min(axis=0), prim.vertices_m.max(axis=0)
        boxes.append(
            DesignBox(
                prim.path,
                (float(low[0]), float(low[1]), float(low[2])),
                (float(high[0]), float(high[1]), float(high[2])),
                prim.material_id,
            )
        )
    return tuple(boxes)


def layers_of(boxes: tuple[DesignBox, ...]) -> tuple[Layer, ...]:
    """The imaged structures as layers (:data:`LAYER_PRIMS`).

    Raises:
        ValueError: if a layer prim is missing.
    """
    layers = []
    for name, _label in LAYER_PRIMS:
        box = next((b for b in boxes if b.path.endswith("/" + name)), None)
        if box is None:
            raise ValueError(f"the design has no structure {name!r}")
        layers.append(Layer(name, StructureSurvey(box.low_m, box.high_m)))
    return tuple(layers)


def survey_loop(site: Site) -> tuple[tuple[float, float], ...]:
    """Closed loop around the structures' footprint, starting at its south-west corner."""
    low_x = min(b.low_m[0] for b in site.structures) - SURVEY_MARGIN_M
    low_y = min(b.low_m[1] for b in site.structures) - SURVEY_MARGIN_M
    high_x = max(b.high_m[0] for b in site.structures) + SURVEY_MARGIN_M
    high_y = max(b.high_m[1] for b in site.structures) + SURVEY_MARGIN_M
    return ((low_x, low_y), (high_x, low_y), (high_x, high_y), (low_x, high_y), (low_x, low_y))


def story_inputs(root: Path, *, time_acceleration: float, pods: int) -> Inputs:
    """The story site's inputs with the mission's time acceleration and its first ``pods`` pods.

    Raises:
        ValueError: if the environment file lists fewer pods.
    """
    inputs = load_inputs(root / STORY_SCENE, tables_root=root)
    config = inputs.config
    if len(config.capsule_ids) < pods:
        raise ValueError(f"the site's environment file lists {len(config.capsule_ids)} pods, {pods} needed")
    simulation = dataclasses.replace(config.simulation, time_acceleration=time_acceleration)
    return dataclasses.replace(
        inputs, config=dataclasses.replace(config, simulation=simulation, capsules=config.capsules[:pods])
    )


def build_plan(
    root: Path,
    *,
    time_acceleration: float = TIME_ACCELERATION,
    measure_h: float = MEASURE_H,
    park_stop_h: float = PARK_STOP_H,
    park_spacing_m: float = PARK_STOP_SPACING_M,
    pods: int = PODS,
) -> StoryPlan:
    """Plan the story mission on the design site (module docstring).

    Raises:
        ValueError: if ``pods`` is below one or above the pods of the environment file.
    """
    if pods < 1:
        raise ValueError("the story needs at least one pod")
    inputs = story_inputs(root, time_acceleration=time_acceleration, pods=pods)
    config = inputs.config
    design = design_boxes(inputs.scene)
    layers = layers_of(design)
    site = site_from_scene(design_scene(inputs.scene))
    coverage = plan_coverage(
        site,
        theta_max_rad=math.radians(THETA_MAX_DEG),
        fold=COVERAGE_FOLD,
        spacing_m=CANDIDATE_SPACING_M,
        cell_m=TARGET_CELL_M,
        clearance_m=POD_CLEARANCE_M,
    )
    carrier = CarrierModel()
    half = MOISTURE_HALF_WIDTH_M
    navigator = Navigator.from_obstacles(
        site.obstacles,
        (-half, -half),
        (half, half),
        inflation_m=missions.CARRIER_RADIUS_M + missions.NAVIGATION_CLEARANCE_M,
    )
    stops = missions.reachable(
        missions.serpentine_stops(
            (-PARK_HALF_WIDTH_M, -PARK_HALF_WIDTH_M), (PARK_HALF_WIDTH_M, PARK_HALF_WIDTH_M), park_spacing_m, DEPOT_M
        ),
        navigator,
    )
    settings = missions.MissionSettings(
        measure_s=measure_h * SECONDS_PER_HOUR,
        park_stops_m=stops,
        park_stop_s=park_stop_h * SECONDS_PER_HOUR,
        survey_loop_m=survey_loop(site),
        neutron_capsule=config.capsules[pods - 1].capsule_id,
    )
    positions = tuple((float(x), float(y)) for x, y in coverage.positions_m)
    skipped: tuple[tuple[float, float], ...] = ()
    if pods == 1:
        positions, skipped = missions.deck_stands(positions, navigator)
        plan = PlanFile((), positions, site.floor_z_m, DEPOT_M, (), carrier, (), Route((), 0.0, 0.0, DEPOT_M))
        mission = missions.plan_deck_mission(positions, DEPOT_M, carrier, settings, navigator)
    else:
        imaging_pods = pods - 1
        campaign = plan_campaign(
            coverage.positions_m, imaging_pods, depot_m=DEPOT_M, carrier=carrier, row_m=CANDIDATE_SPACING_M
        )
        plan = PlanFile(
            tuple(capsule_id(index) for index in range(imaging_pods)),
            tuple((float(x), float(y)) for x, y in campaign.positions_m),
            site.floor_z_m,
            campaign.depot_m,
            campaign.assignments,
            carrier,
            campaign.routes,
            campaign.recovery,
        )
        mission = missions.plan_mission(plan, settings, navigator)
    scenario = scenario_from_document(mission.scenario_document(time_acceleration))
    low_x = min(layer.survey.low_m[0] for layer in layers) - DENSITY_MARGIN_M
    low_y = min(layer.survey.low_m[1] for layer in layers) - DENSITY_MARGIN_M
    high_x = max(layer.survey.high_m[0] for layer in layers) + DENSITY_MARGIN_M
    high_y = max(layer.survey.high_m[1] for layer in layers) + DENSITY_MARGIN_M
    terrain = inputs.scene.terrains[0]
    if terrain.bulk_density_kg_m3 is None or terrain.lattice_water_kg_kg is None:
        raise ValueError("the story terrain needs a bulk density and lattice water (spec section 6)")
    soil = SoilCalibration(
        n0_counts_per_hour=config.neutron.n0_counts_per_hour,
        reference_pressure_pa=config.site.reference_pressure_pa,
        bulk_density_kg_m3=terrain.bulk_density_kg_m3,
        lattice_water_kg_kg=terrain.lattice_water_kg_kg,
        intensity_scale=config.cosmic_ray.intensity_scale,
    )
    return StoryPlan(
        root,
        inputs,
        design,
        layers,
        site,
        plan,
        mission,
        scenario,
        GridSpec.around((low_x, high_x), (low_y, high_y), DENSITY_CELL_M),
        GridSpec.around((-half, half), (-half, half), MOISTURE_CELL_M),
        soil,
        time_acceleration,
        round(STEP_S * 1_000_000_000),
        skipped,
    )
