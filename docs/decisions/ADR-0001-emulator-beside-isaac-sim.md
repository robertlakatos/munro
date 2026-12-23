# ADR-0001: Emulator as a standalone ROS 2 node beside Isaac Sim (option B)

- Status: Accepted (2026-11-24); extended by ADR-0005 (an Isaac Sim extension is added as a second wrapper)
- Supersedes: –

## Context
The detector must produce realistic muon and neutron data inside an Isaac Sim scene. Two options were considered:
(A) an Isaac Sim extension that runs the emulator inside the simulator, and (B) a standalone ROS 2 node next to it.

## Decision
Option B. The emulator node subscribes to `/tf` and `/clock` (published by the Isaac Sim ROS 2 bridge), loads the same USD scene file read-only, and publishes the detector topics.

## Consequences
- Development and all tests run without Isaac Sim and without a GPU; a scripted `/tf` source replaces the simulator in tests.
- The Isaac Sim team only enables the ROS 2 bridge (`/tf`, `/clock`) and launches the node.
- Objects other than the robot and the capsules are static in v0. The emulator core keeps a pose per scene object, so moving objects can later be driven from `/tf` without changing the architecture.
- The same physics core can later be wrapped as an Isaac Sim extension (option A) without rewriting it.
- Estimated effect of people near a muon detector: well below 1 % of the signal; to be confirmed by the "person" and "crowd" golden scenes (T04, T10).
