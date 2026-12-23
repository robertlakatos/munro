# cosmic_sensor_msgs

ROS 2 message definitions for the cosmic sensor detector pod (muon tracker and neutron module).
The emulator (simulation) and the real detector publish exactly these messages.
Interface version: `cosmic_interface 0.3.0` (see [docs/spec.md](../../docs/spec.md), section 5). Target: ROS 2 Jazzy on Ubuntu 24.04.

## Build

```bash
mkdir -p ~/cosmic_ws/src
cp -r cosmic_sensor_msgs ~/cosmic_ws/src/
cd ~/cosmic_ws
source /opt/ros/jazzy/setup.bash
colcon build --packages-select cosmic_sensor_msgs
source install/setup.bash
ros2 interface show cosmic_sensor_msgs/msg/MuonEvent
```

## Messages

| Message | Purpose |
| --- | --- |
| `MuonHit` | One fired bar: channel, plane, layer, bar, amplitude, time offset |
| `MuonEvent` | One tracker coincidence with all its hits |
| `NeutronPulse` | One neutron-module pulse with its pulse-shape value |
| `DetectorHousekeeping` | Capsule id, temperature, pressure, humidity, bias, rates, time acceleration |
| `MuonTruth` | Simulation only: true direction, energy, path through the scene |
| `NeutronTruth` | Simulation only: expected rate, footprint moisture and radius |

## Topics and QoS

Every pod publishes one set of topics under its namespace `/<capsule_id>/cosmic/` (ADR-0003). In the table, `<p>` is `<capsule_id>/`, for example `c01/`; with an empty `capsule_id` (single pod) the names are exactly those of 0.1.0, for example `/cosmic/muon/events`.

| Topic | Type | Rate | QoS |
| --- | --- | --- | --- |
| `/<p>cosmic/muon/events` | `MuonEvent` | 3–6 Hz × time acceleration | reliable, keep last 1000 |
| `/<p>cosmic/neutron/pulses` | `NeutronPulse` | ≈ 0.3 Hz × time acceleration | reliable, keep last 1000 |
| `/<p>cosmic/housekeeping` | `DetectorHousekeeping` | 1 Hz | reliable, keep last 10 |
| `/<p>cosmic/imu` | `sensor_msgs/Imu` | 100 Hz | best effort, keep last 10 |
| `/<p>cosmic/sim/truth/muon` | `MuonTruth` | as events | reliable, keep last 1000 |
| `/<p>cosmic/sim/truth/neutron` | `NeutronTruth` | 1 Hz | reliable, keep last 10 |

Onboard software must never subscribe to `*/cosmic/sim/truth/*`.

## Conventions

- SI units; non-SI quantities carry a unit suffix (`_pe`, `_gev`, `_c`, `_g_m3`).
- Frames carry the pod prefix: `<p>muon_detector_link`, `<p>neutron_detector_link`, `<p>detector_mount`, `<p>imu_link`; the root frame is `map` (ENU). See the specification, section 3.
- Channel numbering: `channel_id = 26 * plane + 13 * layer + bar`.

## Changes in 0.3.0

- `INTERFACE_VERSION = "0.3.0"`; no field changes (the interface change is in the environment file, ADR-0006).

## Changes in 0.2.0

- `DetectorHousekeeping`: new field `string capsule_id` after `interface_version`; `INTERFACE_VERSION = "0.2.0"`.
- Topics and frame ids are namespaced per pod; `MuonTruth` uses the `map` frame instead of `world`.
- Adding a field changes the message type hash: read 0.1.0 recordings with the 0.1.0 package.

## Open points

- `maintainer` and `license` in `package.xml` are placeholders until the user decides (QUESTIONS.md, Q01).
