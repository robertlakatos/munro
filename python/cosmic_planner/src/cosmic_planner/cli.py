"""``cosmic-plan``: plan a muon imaging campaign for a scene (T08 deliverable 5).

Examples::

    cosmic-plan --scene scenes/slab_void/scene.usda --window-h 72 --out plan.yaml --svg plan.svg
    cosmic-plan animate --plan plan.yaml --out campaign.yaml --measure-s 20 --time-scale 0.05

``animate`` turns a plan into a pose scenario for ``cosmic_pose_scripts`` (``pose_player`` also reads
plans directly with its ``plan`` parameter).
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

import yaml

from cosmic_core.config import ConfigError, load_config
from cosmic_planner import campaign as animation
from cosmic_planner.coverage import CoverageError, FloorMap, plan_coverage, read_floor_map, site_from_scene
from cosmic_planner.plan_io import PlanFileError, plan_document, read_plan, write_plan
from cosmic_planner.route import CARRIER_SPEED_M_S, PICK_TIME_S, PLACE_TIME_S, CarrierModel
from cosmic_planner.schedule import PlanError, choose_capsules, plan_campaign, window_fits
from cosmic_planner.svg import plan_svg, write_svg
from cosmic_scene.usd import load_scene

S_PER_H: Final = 3600
EXIT_ERROR: Final = 1
#: Planning defaults (QUESTIONS.md Q39): survey choices, not physics; override them per campaign.
DEFAULT_MEASURE_H: Final = 24.0
DEFAULT_MOVE_S: Final = 600
DEFAULT_FOLD: Final = 2
DEFAULT_SPACING_M: Final = 0.5
DEFAULT_CELL_M: Final = 0.25
DEFAULT_CLEARANCE_M: Final = 0.10
DEFAULT_MEASURE_S: Final = 20.0
DEFAULT_TIME_SCALE: Final = 0.05
#: Default depot: this far west (-X) of the westernmost position.
DEPOT_OFFSET_M: Final = 1.0


def _pair(text: str) -> tuple[float, float]:
    try:
        x, y = (float(part) for part in text.split(","))
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"expected X,Y in metres, got {text!r}") from error
    return x, y


def plan_parser() -> argparse.ArgumentParser:
    """Arguments of the planning command."""
    parser = argparse.ArgumentParser(prog="cosmic-plan", description="Plan where k pods go and in which order.")
    parser.add_argument("--scene", type=Path, required=True, help="USD scene with the structure to image")
    parser.add_argument("--window-h", type=float, required=True, help="time window of the campaign in hours")
    parser.add_argument("--out", type=Path, required=True, help="plan YAML")
    parser.add_argument("--svg", type=Path, help="also write a plot of the plan")
    parser.add_argument("--measure-h", type=float, default=DEFAULT_MEASURE_H, help="measurement time per position")
    parser.add_argument("--move-s", type=int, default=DEFAULT_MOVE_S, help="assumed move time per position (formula)")
    parser.add_argument("--fold", type=int, default=DEFAULT_FOLD, help="positions that must see each target cell")
    parser.add_argument(
        "--theta-max-deg", type=float, help="half-angle of the field of view (default: environment file)"
    )
    parser.add_argument("--spacing-m", type=float, default=DEFAULT_SPACING_M, help="candidate grid spacing")
    parser.add_argument("--cell-m", type=float, default=DEFAULT_CELL_M, help="target cell size")
    parser.add_argument("--clearance-m", type=float, default=DEFAULT_CLEARANCE_M, help="pod clearance to obstacles")
    parser.add_argument("--floor-z-m", type=float, default=0.0, help="floor height in map")
    parser.add_argument("--floor-map", type=Path, help="occupancy grid .npz (free, origin_m, resolution_m)")
    parser.add_argument("--capsules", type=int, help="fix the number of pods instead of the window formula")
    parser.add_argument("--depot", type=_pair, help="carrier depot X,Y (default: corner of the candidate area)")
    parser.add_argument("--speed-m-s", type=float, default=CARRIER_SPEED_M_S, help="carrier speed")
    parser.add_argument("--pick-s", type=float, default=PICK_TIME_S, help="time to pick up a pod")
    parser.add_argument("--place-s", type=float, default=PLACE_TIME_S, help="time to place a pod")
    parser.add_argument("--no-improve", action="store_true", help="keep the round-robin plan")
    return parser


def animate_parser() -> argparse.ArgumentParser:
    """Arguments of ``cosmic-plan animate``."""
    parser = argparse.ArgumentParser(prog="cosmic-plan animate", description="Turn a plan into a pose scenario.")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="scenario YAML for cosmic_pose_scripts")
    parser.add_argument("--measure-s", type=float, default=DEFAULT_MEASURE_S, help="simulated measurement per round")
    parser.add_argument("--time-scale", type=float, default=DEFAULT_TIME_SCALE, help="simulated s per carrier s")
    return parser


def run_plan(args: argparse.Namespace) -> int:
    """Plan a campaign; return the exit code."""
    scene = load_scene(args.scene)
    theta_deg = args.theta_max_deg
    if theta_deg is None:
        if scene.environment_config_resolved is None:
            raise PlanError("the scene names no environment file: pass --theta-max-deg")
        theta_deg = load_config(scene.environment_config_resolved).cosmic_ray.muon_theta_max_deg
    floor_map: FloorMap | None = read_floor_map(args.floor_map) if args.floor_map else None
    site = site_from_scene(scene, floor_z_m=args.floor_z_m)
    coverage = plan_coverage(
        site,
        theta_max_rad=math.radians(theta_deg),
        fold=args.fold,
        spacing_m=args.spacing_m,
        cell_m=args.cell_m,
        clearance_m=args.clearance_m,
        floor_map=floor_map,
    )
    measure_s = round(args.measure_h * S_PER_H)
    window_s = round(args.window_h * S_PER_H)
    n = len(coverage.positions_m)
    k = choose_capsules(n, t_pos_s=measure_s, t_move_s=args.move_s, t_window_s=window_s, fixed=args.capsules)
    carrier = CarrierModel(args.speed_m_s, args.pick_s, args.place_s)
    depot = args.depot or (
        float(coverage.positions_m[:, 0].min()) - DEPOT_OFFSET_M,
        float(coverage.positions_m[:, 1].min()),
    )
    result = plan_campaign(
        coverage.positions_m, k, depot_m=depot, carrier=carrier, row_m=args.spacing_m, improve=not args.no_improve
    )
    fits = window_fits(result, t_pos_s=measure_s, t_window_s=window_s)
    parameters = {
        "window_s": window_s,
        "measure_s": measure_s,
        "move_s": args.move_s,
        "fold": args.fold,
        "theta_max_deg": theta_deg,
        "view_radius_m": round(coverage.radius_m, 6),
        "structure_height_m": round(coverage.structure_height_m, 6),
        "spacing_m": args.spacing_m,
        "cell_m": args.cell_m,
        "clearance_m": args.clearance_m,
        "candidates": coverage.candidates,
        "capsules_fixed": args.capsules is not None,
    }
    document = plan_document(
        result,
        scene=str(args.scene),
        floor_z_m=args.floor_z_m,
        carrier=carrier,
        parameters=parameters,
        window_s=window_s,
        measure_s=measure_s,
        fits_window=fits,
    )
    write_plan(args.out, document)
    if args.svg:
        write_svg(args.svg, plan_svg(site, coverage, result, title=f"{args.scene}: {n} positions, k = {k}"))
    print(
        f"cosmic-plan: {n} positions, k = {k} pods, {result.rounds} rounds, {result.strategy} plan, "
        f"carrier {result.distance_m:.1f} m, fits the window: {fits}"
    )
    return 0


def run_animate(args: argparse.Namespace) -> int:
    """Write the pose scenario of a plan; return the exit code."""
    document = animation.scenario_document(read_plan(args.plan), measure_s=args.measure_s, time_scale=args.time_scale)
    args.out.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of ``cosmic-plan``."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        if arguments[:1] == ["animate"]:
            return run_animate(animate_parser().parse_args(arguments[1:]))
        return run_plan(plan_parser().parse_args(arguments))
    except (CoverageError, PlanError, PlanFileError, ConfigError, ValueError, OSError) as error:
        print(f"cosmic-plan: {error}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
