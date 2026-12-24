"""``cosmic-live``: run a demo and serve it to Foxglove (T13).

Example::

    uv run cosmic-live imaging          # then open Foxglove on ws://localhost:8765
    uv run cosmic-live field --speed 20 --mcap field.mcap

The run goes as fast as the emulator allows (``--speed 0``) or at most ``--speed`` simulated seconds per
wall-clock second. The maps depend on simulation time only, so the speed changes how fast they form, not
what they show. After the run the server stays up (Ctrl+C ends it) so the result can be inspected.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final

import foxglove

from cosmic_core.config import ConfigError
from cosmic_core.frames import MUON_DETECTOR_LINK, prefixed
from cosmic_emulator.backends import Backend, make_backend
from cosmic_emulator.tables import TableError
from cosmic_live import presets
from cosmic_live.publish import (
    MOISTURE_MAP_Z_M,
    Publisher,
    grid_message,
    pods_update,
    raster_grid,
    raw_image,
    structures_update,
    trail_update,
    transforms,
)
from cosmic_live.run import LiveRun

LOGGER: Final = logging.getLogger("cosmic_live")
EXIT_ERROR: Final = 1
DEFAULT_PORT: Final = 8765
#: Wall-clock periods: maps and images, and the static scene for clients that connect later.
DEFAULT_PUBLISH_PERIOD_S: Final = 0.5
STATIC_PERIOD_S: Final = 3.0
#: Longest wall-clock sleep while waiting for the pacing clock or Ctrl+C.
IDLE_SLEEP_S: Final = 0.05
NS_PER_S: Final = 1_000_000_000
STORY: Final = "story"


def find_root(start: Path) -> Path:
    """The repository root: ``$MUNRO_ROOT``, else the first directory upwards that holds ``scenes/``."""
    if "MUNRO_ROOT" in os.environ:
        return Path(os.environ["MUNRO_ROOT"])
    for folder in (start, *start.parents):
        if (folder / "scenes").is_dir() and (folder / "tables").is_dir():
            return folder
    return start


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser."""
    parser = argparse.ArgumentParser(prog="cosmic-live", description="Munro live mapping demo for Foxglove.")
    parser.add_argument(
        "demo",
        choices=[*sorted(presets.PRESETS), STORY],
        help="imaging (slab with a void), field (moisture) or story (browser demo: cosmic-live story --help)",
    )
    parser.add_argument("--root", type=Path, help="repository root with scenes/ and tables/ (default: found)")
    parser.add_argument("--speed", type=float, default=0.0, help="simulated s per wall-clock s; 0: as fast as possible")
    parser.add_argument("--duration-s", type=float, help="stop after this much simulation time")
    parser.add_argument("--time-acceleration", type=float, help="exposure s per simulated s (default: per demo)")
    parser.add_argument("--host", default="127.0.0.1", help="WebSocket host; 0.0.0.0 to serve other machines")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="WebSocket port")
    parser.add_argument("--no-server", action="store_true", help="do not start the WebSocket server")
    parser.add_argument("--mcap", type=Path, help="also record everything to this MCAP file")
    parser.add_argument("--exit", action="store_true", help="exit when the run ends instead of serving the result")
    parser.add_argument("--backend", default="warp", choices=["reference", "warp"], help="emulator backend (T09)")
    parser.add_argument("--publish-period-s", type=float, default=DEFAULT_PUBLISH_PERIOD_S, help=argparse.SUPPRESS)
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser


def _backend(name: str) -> Backend:
    if name == "warp":
        try:
            # Warp on the CPU with the host random streams: the same events as the reference, faster (T09).
            return make_backend("warp", device="cpu", rng="host")
        except ImportError:
            LOGGER.warning("NVIDIA Warp is not installed: using the reference backend")
    return make_backend("reference")


class Output:
    """Publishes a run's state."""

    def __init__(self, run: LiveRun, publisher: Publisher) -> None:
        """Keep the run and the channels."""
        self.run = run
        self.publisher = publisher
        self.wall_start = time.monotonic()

    def static(self) -> None:
        """The scene's structures and, for the field demo, the truth raster."""
        time_ns = self.run.time_ns
        self.publisher.structures.log(structures_update(self.run.demo.inputs.scene), log_time=time_ns)
        raster = self.run.demo.inputs.raster
        if raster is not None and self.run.moisture is not None:
            self.publisher.truth_moisture.log(raster_grid(raster, time_ns), log_time=time_ns)

    def poses(self) -> None:
        """Pod and carrier transforms and shapes."""
        run, time_ns = self.run, self.run.time_ns
        poses = {c: (p.translation_m, p.rotation_xyzw) for c, p in run.poses.items()}
        carrier = None
        heading = None
        if run.carrier_xy_m is not None:
            carrier = (run.carrier_xy_m[0], run.carrier_xy_m[1], presets.FIELD_DECK_HEIGHT_M)
            carried = [c for c, p in run.poses.items() if p.translation_m[2] > presets.FIELD_DECK_HEIGHT_M / 2.0]
            heading = run.heading_rad(carried[0]) if carried else 0.0
        self.publisher.tf.log(transforms(poses, carrier, time_ns), log_time=time_ns)
        self.publisher.pods.log(pods_update(run.capsule_ids, heading, time_ns), log_time=time_ns)

    def maps(self) -> None:
        """Maps, heat maps, summaries, rates and the status line."""
        run, time_ns, publisher = self.run, self.run.time_ns, self.publisher
        density = run.density_map()
        if density is not None and run.demo.density_grid is not None and run.demo.structure is not None:
            values, weight = density
            grid = grid_message(
                run.demo.density_grid,
                {"excess": values, "weight": weight},
                z_m=run.demo.structure.height_m,
                time_ns=time_ns,
            )
            publisher.muon_map.log(grid, log_time=time_ns)
        if run.moisture is not None and run.demo.moisture_grid is not None:
            fields = {"theta_m3_m3": run.moisture.moisture_m3_m3(), "confidence": run.moisture.confidence()}
            grid = grid_message(run.demo.moisture_grid, fields, z_m=MOISTURE_MAP_Z_M, time_ns=time_ns)
            publisher.moisture_map.log(grid, log_time=time_ns)
            publisher.trail.log(trail_update(run.trails(), time_ns), log_time=time_ns)
        for capsule_id, frame in run.frames().items():
            image = raw_image(frame.image, time_ns, prefixed(MUON_DETECTOR_LINK, capsule_id))
            publisher.images[capsule_id].log(image, log_time=time_ns)
            Publisher.log_json(publisher.summaries[capsule_id], {"capsule_id": capsule_id, **frame.summary}, time_ns)
            rates = run.rates.get(capsule_id)
            if rates is not None:
                latest = {
                    "time_s": rates.time_s,
                    "muon_rate_hz": rates.muon_rate_hz,
                    "neutron_rate_hz": rates.neutron_rate_hz,
                }
                Publisher.log_json(publisher.rates[capsule_id], latest, time_ns)
        Publisher.log_json(publisher.status, self.status(), time_ns)

    def status(self) -> dict[str, Any]:
        """Progress numbers of the run."""
        run = self.run
        wall_s = time.monotonic() - self.wall_start
        return {
            "demo": run.demo.name,
            "simulation_time_s": round(run.time_s(), 3),
            "duration_s": run.demo.duration_ns / NS_PER_S,
            "wall_time_s": round(wall_s, 1),
            "speed": round(run.time_s() / wall_s, 2) if wall_s > 0.0 else None,
            "muon_events": run.events,
            "measurement_positions": run.density.positions if run.density is not None else None,
            "moisture_observations": run.moisture.observations if run.moisture is not None else None,
            "finished": run.finished,
        }


def play(
    run: LiveRun,
    output: Output,
    *,
    speed: float,
    end_ns: int,
    publish_period_s: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Step the run to its end (or ``end_ns``), paced by ``speed``, publishing as it goes."""
    output.static()
    start = clock()
    last_maps = last_static = start
    while not run.finished and run.time_ns <= end_ns:
        now = clock()
        if speed > 0.0 and run.time_s() > speed * (now - start):
            sleep(min(IDLE_SLEEP_S, run.time_s() / speed - (now - start)))
            continue
        run.step()
        output.poses()
        if now - last_maps >= publish_period_s:
            output.maps()
            last_maps = now
        if now - last_static >= STATIC_PERIOD_S:
            output.static()
            last_static = now
    output.poses()
    output.maps()


def main(argv: Sequence[str] | None = None) -> int:
    """Run a demo; return the exit code. ``story`` hands over to :mod:`cosmic_live.story.server` (T14)."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == [STORY]:
        from cosmic_live.story import server as story_server  # noqa: PLC0415 - only the story needs it

        return story_server.main(arguments[1:])
    args = build_parser().parse_args(arguments)
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(name)s: %(message)s")
    root = args.root or find_root(Path.cwd())
    try:
        build = presets.PRESETS[args.demo]
        demo = (
            build(root) if args.time_acceleration is None else _with_acceleration(build, root, args.time_acceleration)
        )
        run = LiveRun(demo, _backend(args.backend))
    except (ConfigError, TableError, ValueError, OSError) as error:
        print(f"cosmic-live: {error}", file=sys.stderr)
        return EXIT_ERROR
    server = None if args.no_server else foxglove.start_server(host=args.host, port=args.port, name="munro")
    recording = foxglove.open_mcap(args.mcap, allow_overwrite=True) if args.mcap else None
    output = Output(run, Publisher(run.capsule_ids))
    if server is not None:
        print(f"cosmic-live: {args.demo} demo on ws://{args.host}:{args.port} (Foxglove: Open connection)")
    end_ns = round(args.duration_s * NS_PER_S) if args.duration_s is not None else demo.duration_ns
    try:
        play(run, output, speed=args.speed, end_ns=end_ns, publish_period_s=args.publish_period_s)
        print(f"cosmic-live: finished: {output.status()}")
        if server is not None and not args.exit:
            print("cosmic-live: serving the result; Ctrl+C to stop")
            while True:
                time.sleep(STATIC_PERIOD_S)
                output.static()
                output.poses()
                output.maps()
    except KeyboardInterrupt:
        pass
    finally:
        if recording is not None:
            recording.close()
        if server is not None:
            server.stop()
    return 0


def _with_acceleration(build: Callable[..., presets.Demo], root: Path, time_acceleration: float) -> presets.Demo:
    return build(root, time_acceleration=time_acceleration)


if __name__ == "__main__":
    sys.exit(main())
