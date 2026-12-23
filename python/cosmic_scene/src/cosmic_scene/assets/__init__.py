"""Generators of the v0 assets in ``assets/cosmic_v0/`` (pod and detector head).

The 0.1.0 capsule files and the 0.1.0 scripts stay in ``assets/cosmic_v0/`` for reference.
"""

from __future__ import annotations

from pathlib import Path

from cosmic_scene.assets import detector_head, pod


def write_all(out_dir: Path) -> pod.Pod:
    """Generate the detector head and the pod (which references the head) into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    detector_head.write(out_dir)
    return pod.write(out_dir)
