"""``cosmic-live story``: record the story mission once, then serve the browser player (T14).

Example::

    uv run cosmic-live story            # records on first use (tens of minutes), then opens the player
    uv run cosmic-live story --rebuild  # record again
    uv run cosmic-live story --pods 1   # one pod that never leaves the deck (T15)

The recording goes to ``$XDG_CACHE_HOME/munro/story/<key>`` (default ``~/.cache``); the key hashes the
scene files, the tables, the settings and the recorder version, so a changed input records again. The
server binds to 127.0.0.1 and serves only three things: the player (``web/``), the recording (``/data/``)
and the two 3D models of the robot and the pod (``/assets/``).
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import mimetypes
import os
import sys
import time
import webbrowser
from collections.abc import Sequence
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Final

from cosmic_core.config import ConfigError
from cosmic_emulator.tables import TableError
from cosmic_live.story import record as recorder
from cosmic_live.story.pods import BACKENDS
from cosmic_live.story.site import MEASURE_H, PARK_STOP_H, PODS, TIME_ACCELERATION, build_plan

LOGGER: Final = logging.getLogger("cosmic_live.story")
EXIT_ERROR: Final = 1
DEFAULT_PORT: Final = 8080
WEB_DIR: Final = Path(__file__).resolve().parent.parent / "web"
#: The only files served from the repository's assets directory.
ASSETS: Final = frozenset({recorder.CARRIER_MODEL, recorder.POD_MODEL})
DATA_FILES: Final = frozenset({"site.json", "story.json", "maps.bin", "events.bin"})
PROGRESS_STEP: Final = 0.02


def cache_dir() -> Path:
    """``$XDG_CACHE_HOME/munro/story`` (default ``~/.cache/munro/story``)."""
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "munro" / "story"


class Handler(SimpleHTTPRequestHandler):
    """Serves the player, the recording and the two models; nothing else."""

    def __init__(self, *args: Any, root: Path, data: Path, **kwargs: Any) -> None:
        """Remember the repository root and the recording directory."""
        self.repo_root = root
        self.data_dir = data
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def translate_path(self, path: str) -> str:
        """Map a URL path to a file: ``/data/*``, ``/assets/*`` (allow-list) or the player."""
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith("/data/"):
            name = clean.removeprefix("/data/")
            return str(self.data_dir / name) if name in DATA_FILES else ""
        if clean.startswith("/assets/"):
            relative = clean.removeprefix("/")
            return str(self.repo_root / relative) if relative in ASSETS else ""
        return super().translate_path(path)

    def send_head(self) -> Any:
        """Refuse anything outside the served files."""
        target = self.translate_path(self.path)
        if not target:
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        return super().send_head()

    def end_headers(self) -> None:
        """No caching, so a new recording shows at once."""
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - signature of the base class
        """Log requests at debug level only."""
        LOGGER.debug(format, *args)


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser of ``cosmic-live story``."""
    parser = argparse.ArgumentParser(prog="cosmic-live story", description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, help="repository root with scenes/ and tables/ (default: found)")
    parser.add_argument("--rebuild", action="store_true", help="record again even if a recording exists")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP host; 0.0.0.0 to serve other machines")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="HTTP port")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--record-only", action="store_true", help="record, then exit without serving")
    parser.add_argument("--backend", default="warp", choices=BACKENDS, help="emulator backend (T09)")
    parser.add_argument(
        "--workers", type=int, default=0, help="processes for the recording, one pod each (default: one per pod)"
    )
    parser.add_argument(
        "--pods",
        type=int,
        default=PODS,
        help="pods in the mission: 1 rides on the deck everywhere; N > 1 is N - 1 imaging pods and a neutron pod",
    )
    parser.add_argument("--measure-h", type=float, default=MEASURE_H, help="exposure per imaging position, hours")
    parser.add_argument("--park-stop-h", type=float, default=PARK_STOP_H, help="exposure per park stop, hours")
    parser.add_argument("--time-acceleration", type=float, default=TIME_ACCELERATION, help="exposure s per sim s")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser


def _backend(name: str) -> str:
    if name == "warp" and importlib.util.find_spec("warp") is None:
        LOGGER.warning("Warp is not installed: using the reference backend")
        return "reference"
    return name


def _progress(start_wall: float) -> recorder.Progress:
    state = {"shown": -1.0}

    def show(fraction: float) -> None:
        if fraction - state["shown"] < PROGRESS_STEP and fraction < 1.0:
            return
        state["shown"] = fraction
        elapsed = time.monotonic() - start_wall
        if fraction <= 0.0:
            print("cosmic-live story: recording started", flush=True)
            return
        remaining = elapsed / fraction * (1.0 - fraction)
        print(f"cosmic-live story: recording {fraction:5.1%}, about {remaining / 60:.0f} min left", flush=True)

    return show


def main(argv: Sequence[str] | None = None) -> int:
    """Record if needed, then serve the player; return the exit code."""
    from cosmic_live.cli import find_root  # noqa: PLC0415 - the Foxglove CLI imports this module lazily too

    args = build_parser().parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(name)s: %(message)s")
    root = (args.root or find_root(Path.cwd())).resolve()
    backend = _backend(args.backend)
    settings = {
        "pods": args.pods,
        "measure_h": args.measure_h,
        "park_stop_h": args.park_stop_h,
        "acceleration": args.time_acceleration,
        "backend": backend,
    }
    try:
        data = cache_dir() / recorder.cache_key(root, settings)
        if args.rebuild or not recorder.finished(data):
            print("cosmic-live story: planning the mission", flush=True)
            plan = build_plan(
                root,
                time_acceleration=args.time_acceleration,
                measure_h=args.measure_h,
                park_stop_h=args.park_stop_h,
                pods=args.pods,
            )
            if plan.skipped_m:
                print(
                    f"cosmic-live story: {len(plan.skipped_m)} imaging positions left out, the carrier does not fit",
                    flush=True,
                )
            days = plan.mission.duration_s / 86400.0
            pods = len(plan.inputs.config.capsule_ids)
            workers = args.workers if args.workers > 0 else recorder.default_workers(pods)
            print(
                f"cosmic-live story: recording {plan.mission.duration_s / 3600:.0f} h of mission ({days:.1f} days) "
                f"with the emulator, {pods} pods in {workers} processes, into {data}",
                flush=True,
            )
            recorder.record(plan, data, _progress(time.monotonic()), backend=backend, workers=workers)
    except (ConfigError, TableError, ValueError, OSError) as error:
        print(f"cosmic-live story: {error}", file=sys.stderr)
        return EXIT_ERROR
    if args.record_only:
        print(f"cosmic-live story: recording ready in {data}")
        return 0
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("model/gltf-binary", ".glb")
    server = ThreadingHTTPServer((args.host, args.port), partial(Handler, root=root, data=data))
    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}/"  # noqa: S104
    print(f"cosmic-live story: open {url} (Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
