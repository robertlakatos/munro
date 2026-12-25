#!/usr/bin/env python3
"""Repository hygiene checks run by CI (task T00).

Checks:
    formal  No ``sorry``, ``admit`` or ``axiom`` in Lean sources under ``formal/``.
    links   Every relative Markdown link points to an existing file or directory,
            and every ``#anchor`` matches a heading in the target Markdown file.
    layout  Required files exist, top-level entries follow CLAUDE.md section 4,
            and ADR and task-card file names follow their patterns.

Usage:
    python3 tools/check_repo.py [formal|links|layout|all]

Only the Python standard library is used, so the check runs before any
workspace is installed. Later tasks extend the lists below.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import urllib.parse
from collections.abc import Callable, Iterable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# --- layout -----------------------------------------------------------------

# Paths that must exist now. Later tasks add their own deliverables here.
REQUIRED_PATHS: tuple[str, ...] = (
    "CLAUDE.md",
    "README.md",
    "QUESTIONS.md",
    "LICENSE",
    ".gitignore",
    ".gitattributes",
    ".github/pull_request_template.md",
    ".github/ISSUE_TEMPLATE/task.md",
    ".github/workflows/ci.yml",
    ".github/workflows/nightly.yml",
    "docs/spec.md",
    "docs/STATUS.md",
    "docs/decisions",
    "docs/tasks",
    "assets/cosmic_v0",
    "ros2/cosmic_sensor_msgs/package.xml",
    "ros2/cosmic_sensor_msgs/CMakeLists.txt",
    "ros2/cosmic_sensor_msgs/msg",
    "tools/check_repo.py",
    "tools/check_spec_consistency.py",
    "tools/mutation_score.py",
    "formal/lakefile.toml",
    "formal/lean-toolchain",
    "formal/README.md",
    "formal/Physics.lean",
    "docs/physics_models.md",
    "tests/vectors",
    "python/pyproject.toml",
    "python/uv.lock",
    "python/cosmic_core/pyproject.toml",
    "python/cosmic_scene/pyproject.toml",
    "python/cosmic_emulator/pyproject.toml",
    "python/cosmic_planner/pyproject.toml",
    "python/cosmic_analysis/pyproject.toml",
    "tools/build_tables.py",
    "assets/cosmic_v0/cosmic_pod_v0.usda",
    "scenes/README.md",
    "ros2/cosmic_emulator_node/package.xml",
    "ros2/cosmic_pose_scripts/package.xml",
    "ros2/cosmic_bringup/package.xml",
    "Dockerfile",
    "compose.yaml",
    "physics/reference/README.md",
    "physics/validation/validation_checks.py",
    "tests/golden",
    "tools/make_golden.py",
    "tools/validation_report.py",
    "docs/validation/report.md",
    "ros2/cosmic_viewer/package.xml",
    "ros2/cosmic_viewer/layouts/munro_demo.json",
    "docs/guides/viewer.md",
    "docs/guides/isaac_sim_quickstart.md",
    "python/cosmic_live/pyproject.toml",
    "python/cosmic_live/layouts/live_imaging.json",
    "python/cosmic_live/layouts/live_field.json",
    "docs/guides/live_demo.md",
    "docs/guides/story_demo.md",
    "scenes/bridge_garage_park/scene.usda",
    "assets/munro_carrier_v0/munro_carrier_v0.glb",
    "python/cosmic_live/src/cosmic_live/web/index.html",
    "python/cosmic_live/src/cosmic_live/web/vendor/three/LICENSE",
)

# Top-level entries allowed by the target layout (CLAUDE.md section 4) plus
# the starter-kit files and repository metadata.
ALLOWED_TOP_LEVEL: frozenset[str] = frozenset(
    {
        # Target layout
        "CLAUDE.md",
        "QUESTIONS.md",
        "README.md",
        "docs",
        "assets",
        "python",
        "ros2",
        "formal",
        "isaac",
        "physics",
        "scenes",
        "tests",
        "tools",
        ".github",
        # Repository metadata and starter kit
        "LICENSE",
        ".gitignore",
        ".gitattributes",
        "KICKOFF_PROMPT.md",
        "START_HERE_HU.md",
        # Docker build of the emulator without Isaac Sim (T07 task card); helpers live in tools/docker/.
        "Dockerfile",
        "compose.yaml",
        ".dockerignore",
    }
)

ADR_NAME = re.compile(r"^ADR-\d{4}-[a-z0-9][a-z0-9-]*\.md$")
TASK_CARD_NAME = re.compile(r"^T(\d{2})-[a-z0-9][a-z0-9.-]*\.md$")
TASK_COUNT = 13  # T00..T12 for Milestone 1

# --- formal -----------------------------------------------------------------

FORBIDDEN_LEAN = re.compile(r"\b(sorry|admit)\b|^[ \t]*(?:private[ \t]+|protected[ \t]+)?axiom\s", re.MULTILINE)
LEAN_BLOCK_COMMENT = re.compile(r"/-.*?-/", re.DOTALL)
LEAN_LINE_COMMENT = re.compile(r"--[^\n]*")
EXCLUDED_DIRS: frozenset[str] = frozenset({".lake", "lake-packages", "build"})

# --- links ------------------------------------------------------------------

FENCE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE = re.compile(r"`[^`]*`")
INLINE_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
REFERENCE_DEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
EXTERNAL_SCHEMES = ("http://", "https://", "mailto:", "ftp://")


def tracked_files() -> list[Path]:
    """Return files tracked by git or untracked but not ignored, relative to the root."""
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    )
    names = [n for n in result.stdout.decode("utf-8").split("\0") if n]
    return sorted({Path(n) for n in names if (REPO_ROOT / n).exists()})


def check_formal(files: Iterable[Path]) -> list[str]:
    """Report forbidden Lean keywords outside comments in ``formal/``."""
    errors: list[str] = []
    lean_files = [
        f
        for f in files
        if f.parts[:1] == ("formal",) and f.suffix == ".lean" and not EXCLUDED_DIRS.intersection(f.parts)
    ]
    for rel in lean_files:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        # Blank out comments but keep their newlines so line numbers stay correct.
        without_blocks = LEAN_BLOCK_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
        code = LEAN_LINE_COMMENT.sub("", without_blocks)
        for match in FORBIDDEN_LEAN.finditer(code):
            line_no = code.count("\n", 0, match.start()) + 1
            errors.append(f"{rel}:{line_no}: forbidden '{match.group(0).strip()}'")
    if not lean_files:
        print("formal: no Lean sources yet (passes trivially)")
    return errors


def github_slug(heading: str) -> str:
    """Return the anchor GitHub generates for a Markdown heading."""
    text = INLINE_CODE.sub(lambda m: m.group(0).strip("`"), heading)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # keep link text only
    text = re.sub(r"[*_~]", "", text)
    text = re.sub(r"[^\w\- ]", "", text.lower())
    return text.replace(" ", "-")


def markdown_lines(text: str) -> Iterable[tuple[int, str]]:
    """Yield (line number, line) outside fenced code blocks, inline code removed."""
    in_fence = False
    for line_no, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            yield line_no, INLINE_CODE.sub("", line)


def anchors_of(path: Path, cache: dict[Path, set[str]]) -> set[str]:
    """Return all heading anchors of a Markdown file, with GitHub's duplicate suffixes."""
    if path not in cache:
        anchors: set[str] = set()
        counts: dict[str, int] = {}
        for _, line in markdown_lines(path.read_text(encoding="utf-8")):
            match = HEADING.match(line)
            if match:
                slug = github_slug(match.group(1))
                seen = counts.get(slug, 0)
                anchors.add(slug if seen == 0 else f"{slug}-{seen}")
                counts[slug] = seen + 1
        cache[path] = anchors
    return cache[path]


def check_links(files: Iterable[Path]) -> list[str]:
    """Report relative Markdown links whose target or anchor does not exist."""
    errors: list[str] = []
    cache: dict[Path, set[str]] = {}
    for rel in (f for f in files if f.suffix == ".md"):
        source = REPO_ROOT / rel
        for line_no, line in markdown_lines(source.read_text(encoding="utf-8")):
            targets = [m.group(1) for m in INLINE_LINK.finditer(line)]
            ref = REFERENCE_DEF.match(line)
            if ref:
                targets.append(ref.group(1))
            for target in targets:
                if target.startswith(EXTERNAL_SCHEMES):
                    continue
                path_part, _, anchor = urllib.parse.unquote(target).partition("#")
                if path_part.startswith("/"):
                    resolved = REPO_ROOT / path_part.lstrip("/")
                elif path_part:
                    resolved = source.parent / path_part
                else:
                    resolved = source
                resolved = resolved.resolve()
                if not resolved.exists():
                    errors.append(f"{rel}:{line_no}: broken link '{target}'")
                elif REPO_ROOT not in resolved.parents and resolved != REPO_ROOT:
                    errors.append(f"{rel}:{line_no}: link leaves the repository '{target}'")
                elif anchor and resolved.suffix == ".md" and anchor not in anchors_of(resolved, cache):
                    errors.append(f"{rel}:{line_no}: missing anchor '#{anchor}' in '{target}'")
    return errors


def check_layout(files: Iterable[Path]) -> list[str]:
    """Report missing required paths, unexpected top-level entries and bad names."""
    file_list = list(files)
    errors = [f"missing required path: {p}" for p in REQUIRED_PATHS if not (REPO_ROOT / p).exists()]
    for top in sorted({f.parts[0] for f in file_list}):
        if top not in ALLOWED_TOP_LEVEL:
            errors.append(f"unexpected top-level entry: {top} (see CLAUDE.md section 4)")
    for adr in (f for f in file_list if f.parent == Path("docs/decisions")):
        if not ADR_NAME.match(adr.name):
            errors.append(f"bad ADR file name: {adr}")
    task_numbers: set[int] = set()
    for card in (f for f in file_list if f.parent == Path("docs/tasks")):
        match = TASK_CARD_NAME.match(card.name)
        if not match:
            errors.append(f"bad task card file name: {card}")
        else:
            task_numbers.add(int(match.group(1)))
    missing_tasks = sorted(set(range(TASK_COUNT)) - task_numbers)
    errors.extend(f"missing task card: T{n:02d}" for n in missing_tasks)
    return errors


CHECKS: dict[str, Callable[[Iterable[Path]], list[str]]] = {
    "formal": check_formal,
    "links": check_links,
    "layout": check_layout,
}


def main(argv: list[str] | None = None) -> int:
    """Run the selected checks and return a process exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("check", nargs="?", default="all", choices=[*CHECKS, "all"])
    args = parser.parse_args(argv)
    selected = list(CHECKS) if args.check == "all" else [args.check]
    files = tracked_files()
    failed = False
    for name in selected:
        errors = CHECKS[name](files)
        for error in errors:
            print(f"::error::{name}: {error}")
        print(f"{name}: {'FAIL' if errors else 'ok'} ({len(errors)} problem(s))")
        failed = failed or bool(errors)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
