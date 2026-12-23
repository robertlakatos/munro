# T12 – Viewer, Isaac Sim quick-start and release 1.0

**Goal:** a package the Isaac Sim team can use without asking questions.
**Depends on:** T07–T11  **Labels:** `docs`, `ros2`

## Deliverables
1. `cosmic_viewer`: Foxglove layout (rates per capsule, 2D transmission histogram per capsule, neutron rate vs. time and position) plus a small rclpy node that publishes the histograms as images.
2. `docs/guides/isaac_sim_quickstart.md`: two ways to run – (a) the Munro Isaac Sim extension (T11), (b) the external ROS 2 node with the ROS 2 bridge (`/tf`, `/clock`); loading the scene and pods, what the viewer must show, troubleshooting. Written for Isaac Sim 6.2 / ROS 2 Jazzy.
3. Final validation report from T10 (`docs/validation/report.md`), regenerated for the release.
4. Spec 1.0: replace estimated numbers (rates, N0, tolerances, ≈ material values) with the validated model values from T10; changelog.
5. Release: tag `v1.0.0`, GitHub release with the Docker image tag, the packaged Isaac Sim extension, sample bags, assets and the validation report.

## Acceptance criteria
- [ ] A fresh clone + `docker compose up demo` produces data visible in the viewer.
- [ ] If Isaac Sim is available locally, run the smoke test and attach a screenshot; otherwise the user forwards the quick-start to the Isaac Sim team and records the result.
