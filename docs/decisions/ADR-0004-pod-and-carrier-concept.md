# ADR-0004: Detector capsule (pod) placed by a carrier robot

- Status: Accepted (2026-12-23, with the T01 pull request); amended before acceptance (see Amendments)
- Changes: spec section 4 (capsule as robot body with vehicle bay) and the 3D assets

## Context
The concept evolved: the detector capsule is a standalone pod that stands on the ground; a separate round carrier robot (differential drive, turns on the spot) with an arm on a front turret picks pods up, places them, and in neutron mode carries one pod on its deck. The carrier is provided by the robot team.

## Decision
- The pod keeps the 0.50 m diameter shell, the dome and the detector head; the vehicle bay is replaced by a 0.06 m base skirt with a flat foot. `capsule_footprint` is the ground contact point of the pod's axis. The deck underside is 0.06 m above the foot, so `detector_mount` is at 0.07 m and the pod is 0.825 m tall. The pod frames are `capsule_footprint`, `detector_mount`, `neutron_detector_link`, `muon_detector_link` and `imu_link`; `vehicle_mount`, `top_sensor_mount` and `front_sensor_mount` are dropped.
- New asset `assets/cosmic_v0/cosmic_pod_v0.usda` (generated), referencing the unchanged detector head. The old capsule asset stays for reference.
- Grip interface for the arm: a ring band at 0.42–0.48 m above the foot (exact geometry with the robot team).
- In neutron mode the neutron module height above ground is that of the pod on the carrier deck; the neutron kernel table is therefore indexed by detector height above ground (0.1–1.5 m) instead of one fixed height.
- The carrier robot model is not part of this repository; tests use scripted poses.

## Consequences
Spec section 4 is rewritten as "Pod geometry and carrier interface"; physics tables gain a height axis.

## Amendments (2026-12-23, before acceptance, T01)
- Deck height fixed at 0.06 m above the foot (QUESTIONS.md Q08); frame offsets follow in spec section 3.
- Height range of the neutron kernel widened from 0.2–1.5 m to 0.1–1.5 m, because a pod standing on the ground has its neutron module at 0.126 m.
- Frame list made explicit (see Decision).
