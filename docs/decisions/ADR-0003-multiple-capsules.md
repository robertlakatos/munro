# ADR-0003: Several detector capsules – namespaces and frame prefixes (interface 0.2.0)

- Status: Accepted (2026-12-23, with the T01 pull request)
- Changes: spec sections 3 and 5; interface version 0.1.0 → 0.2.0 (additive, backward compatible)

## Context
In muon imaging mode one carrier robot places k capsules at once. Interface 0.1.0 assumes a single detector.

## Decision
- Each capsule has a `capsule_id` matching `^(c[0-9]{2})?$` (`c01`, `c02`, …); the empty id is allowed only for a single capsule (QUESTIONS.md Q04).
- **Topics:** the 0.1.0 topics move under the capsule namespace: `/<capsule_id>/cosmic/muon/events`, `/<capsule_id>/cosmic/neutron/pulses`, `/<capsule_id>/cosmic/housekeeping`, `/<capsule_id>/cosmic/imu`, `/<capsule_id>/cosmic/sim/truth/muon`, `/<capsule_id>/cosmic/sim/truth/neutron`.
- **Frames:** every capsule frame gets the prefix `<capsule_id>/`: `c01/capsule_footprint`, `c01/detector_mount`, `c01/muon_detector_link`, `c01/neutron_detector_link`, `c01/imu_link`. These are all frames of a pod (ADR-0004). `header.frame_id` uses the prefixed name. The root frame is `map` (ENU), replacing `world` of 0.1.0 (QUESTIONS.md Q05).
- **Who publishes the capsule pose:** the carrier/deployment system publishes `map → <capsule_id>/capsule_footprint` on `/tf` (static while deployed, dynamic while carried). In tests `cosmic_pose_scripts` does this.
- **Backward compatibility:** an empty `capsule_id` gives exactly the 0.1.0 topic and frame names, which is why 0.2.0 is a minor version (QUESTIONS.md Q06). The added message field changes the `DetectorHousekeeping` type hash; 0.1.0 recordings are read with the 0.1.0 package.
- **Messages:** unchanged; `DetectorHousekeeping` gains a `string capsule_id` field (minor version bump of `cosmic_sensor_msgs` to 0.2.0).

## Consequences
One emulator node serves all capsules listed in its configuration; each capsule has its own RNG stream (derived with its `capsule_id`).
