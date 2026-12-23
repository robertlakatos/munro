# Cosmic sensor robot – Simulation interface specification v0.3

Version 0.3 · 2026-12-23 · Master copy in this repository (moved from the shared document on 2026-12-23). Changes from 0.1 are listed in the [changelog](#changelog) at the end.

This specification fixes the interfaces of Milestone 1, so the Isaac Sim team can build the pod asset, the scene and the ROS 2 integration while the physics team builds the emulator. Every decision below is binding for all teams; changes follow the versioning rule in section 2. Architecture decisions that led to this version: ADR-0001 to ADR-0006 in `docs/decisions/`.

## Purpose and status

- **Audience:** Isaac Sim integration team, physics and emulator team, onboard software team, robot (carrier) team.
- **Document version:** 0.3 (draft). **Interface version:** `cosmic_interface 0.3.0`.
- **Language:** this file is the master. A Hungarian translation of version 0.1 exists in the original shared document and lags behind; if they differ, this file wins.
- **Companion files** in `assets/cosmic_v0/` (see the appendix): `cosmic_pod_v0.usda` (the pod; generated in T04), `cosmic_detector_head_v0.usda` (detector only, referenced by the pod), each with a `.glb` copy for viewing and a `.stl` copy with geometry only. The 0.1.0 asset `cosmic_capsule_v0.usda` (capsule with vehicle bay) is kept for reference only.
- **Not covered here:** the physics models (`docs/physics_models.md`, T05), the emulator (T06), test scenes (T04), validation and tolerances (T10) and the release (T12), which build on this document.

## 1. Milestone 1 scope

Milestone 1 delivers a simulated system whose detector pods publish realistic raw muon and neutron data over ROS 2 in Isaac Sim, in exactly the format the real detector will use later. The system consists of detector pods and a carrier robot that places them (ADR-0004); the carrier is provided by the robot team and is not part of this repository.

Architecture (ADR-0001, ADR-0005): one physics core with two wrappers. The reference path is a standalone ROS 2 node beside Isaac Sim: it reads the pod poses from /tf and the clock from /clock, loads the same USD scene file and publishes the detector topics; it is fully testable without Isaac Sim. The second wrapper is an Isaac Sim extension that runs the same core inside the simulator (T11). The physics is our own: source generators, muon transport and the neutron response model are implemented from the cited literature (ADR-0005). Moving objects other than the pods and the carrier are not simulated in v0; the emulator core keeps a pose per scene object, so they can be added later from /tf without changing the architecture.

**In scope**

- Muon imaging mode: the carrier places k pods under or inside a structure; each pod stands still and counts muons by direction. Several pods are served at once (ADR-0003).
- Neutron field mode: one pod on the carrier deck counts neutrons over soil with a homogeneous or gridded moisture field, both while standing and while driving.
- One detector head (tracker + neutron module) per pod.
- Time acceleration, fixed random seeds and simulation-only ground-truth topics.

**Out of scope (later milestones)**

- Scattering mode (needs an upper module), muon navigation, 3D reconstruction, next-best-view planning.
- Effect of the carrier and pod bodies on neutron counts, real hardware, calibration against measurements.

**Definition of done** (numeric tolerances are proposed in T10 and approved by the user)

1. A pod in an Isaac Sim scene publishes all four topic groups of section 5, and every message validates against the contract.
2. Under open sky the muon event rate matches the rate predicted by the muon source model (T05), validated against reference data (T10), within tolerance.
3. Under the reference concrete slab with a void, the transmission per direction bin shows the void within tolerance.
4. Changing the soil moisture raster changes the neutron count rate as the neutron response model (T05) predicts, within statistical tolerance.
5. Two runs with the same seed, scene and trajectory produce identical event streams, for every pod.

## 2. Technical environment and coding conventions

All teams work on Ubuntu 24.04 with Isaac Sim 6.2 and ROS 2 Jazzy; exact patch versions are pinned in the repository.

| Component | Version | Note |
| --- | --- | --- |
| Operating system | Ubuntu 24.04 LTS | Same image for developers and CI |
| Isaac Sim | 6.2 | Latest documented release at the time of writing ([docs](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/ros2_tutorials/index.html)); needed only for the final smoke test and the extension (T11) |
| ROS 2 | Jazzy Jalisco | Officially tested and recommended with Isaac Sim, together with Humble |
| Python | 3.12 (system Python of Jazzy) | The shared core must also run on the interpreter bundled with Isaac Sim 6.2 (checked in T11; QUESTIONS.md Q07) |
| Lean 4 with Mathlib | Pinned in `formal/lake-manifest.json` | Executable specification of the discrete core and proofs of the physics models (ADR-0002, ADR-0005) |
| NVIDIA Warp | Pinned in the uv workspace | Fast backend; must also run on CPU (T09) |
| Recording | rosbag2 with MCAP storage | One bag per test run |
| Repository | One Git monorepo | Spec, physics models and tables, emulator, planner, test scenes, viewer |

PROPOSAL and OpenMC may be used offline for cross-checks only (T10); product code never imports them (ADR-0005).

**Coding conventions (binding for all code)**

- Everything in code is English: identifiers, comments, docstrings, log messages, configuration keys, commit messages and pull request text.
- Python follows PEP 8: `snake_case` functions and variables, `PascalCase` classes, `UPPER_SNAKE_CASE` constants, type hints everywhere, Google-style docstrings; formatted with `ruff format`, linted with `ruff check`, type-checked with `mypy --strict`.
- Lean follows the Mathlib naming conventions (`lowerCamelCase` definitions and theorems, `UpperCamelCase` types).
- ROS 2: package names `snake_case`, message types `PascalCase`, fields and topic names `snake_case`; all detector topics of a pod live under the namespace `/<capsule_id>/cosmic` (section 5).
- Physical quantities carry their unit as a name suffix, for example `_m`, `_s`, `_ns`, `_ps`, `_rad`, `_deg`, `_pa`, `_kg_m3`, `_kg_m2`, `_g_m3`, `_gev`, `_pe`, `_c`, `_v`, `_hz`. No unnamed numeric constants.
- The specification is bilingual; code and code documentation are English only.

**Versioning rule:** the interface (messages, topic and frame names, USD schema, configuration format) uses semantic versioning. A breaking change raises the major version and needs approval from all teams; additions raise the minor version. A change is additive when every 0.x.0 consumer keeps working with the defaults of the new version; for 0.2.0 this holds because an empty `capsule_id` reproduces the 0.1.0 names exactly (section 3). A field added to a message changes its type hash, so recordings must be read with the message package version they were recorded with. Until the 1.0.0 release (T12) the interface is a draft: a change that narrows what is accepted may be released as a minor version when no existing file or recording is affected; the changelog marks it as breaking, and the user approves it.

## 3. Units, coordinate frames, time and random seeds

All interfaces use SI units, a right-handed Z-up frame tree following ROS REP 103/105, simulation time in nanoseconds and one global random seed.

**Units**

- SI everywhere: metres, kilograms, seconds, pascals, kelvin for physics; radians for angles in data.
- Allowed exceptions, always with a unit suffix: energy in GeV (`_gev`), signal amplitude in photoelectrons (`_pe`), angles in degrees in configuration files only (`_deg`), temperature in °C in housekeeping and configuration (`_c`), absolute humidity in g/m³ (`_g_m3`), neutron reference rate in counts per hour (`_counts_per_hour`).
- USD stage metadata: `metersPerUnit = 1`, `kilogramsPerUnit = 1`, `upAxis = "Z"`.

**Capsule identifiers**

- Every pod (capsule) has a `capsule_id` matching `^(c[0-9]{2})?$`: `c01`, `c02`, … `c99`, or the empty string (ADR-0003).
- With a non-empty id, the pod's topics live under `/<capsule_id>/cosmic/` and its frames carry the prefix `<capsule_id>/`. In the tables below `<p>` stands for that prefix, for example `c01/`.
- The empty id is allowed only when exactly one pod is configured; it gives exactly the 0.1.0 names (no prefix, topics under `/cosmic/`).

**Coordinate frames**

Axes: X forward, Y left, Z up. The root frame is `map`, an ENU frame (X east, Y north, Z up) fixed to the site; in Isaac Sim the stage's world frame is published as `map`. Each pod is a rigid body whose root `<p>capsule_footprint` is the contact point of the pod's axis with the surface it stands on (the ground, or the carrier deck in neutron field mode). The carrier or deployment system publishes `map → <p>capsule_footprint` on /tf: static while the pod is deployed, dynamic while it is carried (ADR-0003). In tests `cosmic_pose_scripts` does this. All other pod frames follow from the asset. In v0 all pod frames are axis-aligned, so only translations are given.

| Frame | Parent | Translation to parent (m) | Origin |
| --- | --- | --- | --- |
| `<p>capsule_footprint` | `map` | from the carrier / deployment system | Contact point of the pod axis with the surface below the foot |
| `<p>detector_mount` | `<p>capsule_footprint` | (0, 0, 0.070) | Centre of the top face of the deck = bottom of the detector mounting plate (deck underside 0.060 m above the foot, deck 0.010 m thick) |
| `<p>neutron_detector_link` | `<p>detector_mount` | (0, 0, 0.056) | Centre of the neutron sensor stack (0.126 m above the foot) |
| `<p>muon_detector_link` | `<p>detector_mount` | (0, 0, 0.140) | Centre of the bottom face of plane 0 support plate (0.210 m above the foot) |
| `<p>imu_link` | `<p>muon_detector_link` | (−0.14, −0.14, −0.005) | IMU chip, rigidly fixed to the tracker frame |

The pod carries no other frames. The 0.1.0 frames `vehicle_mount`, `top_sensor_mount` and `front_sensor_mount` belonged to the capsule-as-robot concept and are dropped (ADR-0004); the carrier's own frames (for example `base_footprint`, `base_link`, its sensors and arm) are owned by the robot team and are not part of this interface.

**Direction convention**

- A muon direction is the unit vector of travel, pointing downward for sky muons.
- Zenith angle θ is measured between the arrival direction (the opposite of travel) and +Z; azimuth φ from +X toward +Y of the frame it is expressed in.
- The sky is generated in the `map` frame; hits are reported in `<p>muon_detector_link`. Detector tilt comes from `<p>imu_link`.

**Time**

- All nodes run with `use_sim_time = true`; `header.stamp` is the simulation time of the step that produced the message.
- Time acceleration factor `time_acceleration` (≥ 1) is set in the environment file. Each event also carries `exposure_time_ns`: the physical exposure clock, which runs `time_acceleration` times faster than simulation time.
- Internal time values are `int64` nanoseconds.

**Random seeds**

- One global `rng_seed` (`uint32`, 0 to 4 294 967 295) in the environment file (ADR-0006). Each component derives its own stream from (`rng_seed`, component, `capsule_id`), so every pod has independent streams.
- **Stream key:** `rng_seed`; the component index, taken from a fixed, append-only registry of emulator components in the Python core (T03), below 2^16; and the capsule index, 0 for the empty `capsule_id` and NN for `cNN`. The key is packed into 64 bits as `rng_seed · 2^32 + component · 2^16 + capsule`.
- **Stream seed:** the first SplitMix64 output for that packed state, `mix64(packed + 0x9e3779b97f4a7c15 mod 2^64)` (Steele, Lea and Flood 2014; constants of the reference implementation `splitmix64.c`). The packing is injective and `mix64` is invertible, so different keys always give different stream seeds; both are proven in Lean (`formal/`, T02), and the Python core reproduces the Lean test vectors in `tests/vectors/` exactly.
- Same seed, scene, trajectory and software version must give an identical event stream. Tests run the fast backend in deterministic mode.

## 4. Pod geometry and carrier interface v0

A pod is a standalone detector capsule that stands on the ground on a flat foot. A separate round carrier robot (differential drive, turns on the spot) with an arm on a front turret picks pods up and places them; in neutron field mode it carries one pod on its deck (ADR-0004). The pod is the 0.1.0 capsule with its vehicle bay replaced by a 0.06 m base skirt: shell, dome and detector head are unchanged, and everything above the deck is 0.155 m lower than in 0.1.0.

**Plane size:** the planes are 0.325 m square (13 bars of 25 mm) so the assembly fits the 0.50 m pod; a 0.35 m plane would have a 0.495 m diagonal.

**Pod geometry** (heights above the foot, i.e. in `<p>capsule_footprint`)

| Item | Value |
| --- | --- |
| Shell | Polycarbonate cylinder, outer Ø 0.50 m, 4 mm wall, from the skirt up to 0.575 m, closed by a hemispherical dome |
| Dome apex | 0.825 m (total pod height) |
| Base skirt and foot | 0.060 m high skirt within the 0.50 m shell outline, ending in a flat foot; exact foot geometry is set in T04 with the robot team |
| Deck | Aluminium, Ø 0.488 m, 0.010 m thick; underside at 0.060 m, top face (`<p>detector_mount`) at 0.070 m |
| Grip band for the carrier's arm | Ring band on the shell at 0.42–0.48 m above the foot; exact geometry with the robot team |
| Mass | ≈ 34.0 kg, computed from the generated pod asset (T04: 14.8 kg pod parts, 19.2 kg detector); the 0.1.0 capsule was ≈ 31.4 kg |
| Levelling | Deck horizontal when the pod stands level; static tilt below ≈ 5 mrad, or measured by `<p>imu_link` and corrected |

**Carrier interface (requirements on the carrier)**

| Item | Requirement |
| --- | --- |
| Pose publication | Publish `map → <p>capsule_footprint` for every pod it handles: static while the pod is deployed, dynamic while it is carried |
| Gripping | Grip the pod only at the grip band; nothing may enter the space above the tracker (view upward) |
| Carrier deck (neutron field mode) | Flat, horizontal support for the whole foot. The neutron module then sits 0.126 m above the deck; deck height above ground plus 0.126 m must lie inside the height range of the neutron model, 0.1–1.5 m |
| Hydrogen-rich parts near the pod | Battery and thick plastic parts change the neutron count rate; report their position and mass relative to the carrier deck |
| Power and data | The detector needs 12 V DC, ≈ 5 W. Supply and data link of a deployed pod (battery, radio) are open items (see the appendix) |

**Detector assembly (inside the pod; unchanged from 0.1.0)**

| Item | Value |
| --- | --- |
| Envelope | Cylinder Ø 0.484 m, height 0.483 m above `<p>detector_mount` (top at 0.553 m above the foot, below the dome start at 0.575 m) |
| Mass | ≈ 19.2 kg; centre of mass ≈ 0.17 m above `<p>detector_mount`, on the axis |
| Structure | Round 6 mm aluminium mounting plate, four Ø 8 mm posts, neutron module at the bottom, tracker above |
| View upward | Only the polycarbonate dome above the tracker; no other equipment |

**Height of the neutron module:** the module centre is 0.126 m above the foot. A pod standing on the ground in muon imaging mode therefore measures neutrons at 0.126 m; a pod on the carrier deck in neutron field mode at the deck height plus 0.126 m. The neutron response model and its table are indexed by the height of `<p>neutron_detector_link` above the ground, over 0.1–1.5 m (ADR-0004); the emulator takes the height from the pose.

**Muon tracker** (all z values in `<p>muon_detector_link`)

| Item | Value |
| --- | --- |
| Planes | 3, index p = 0, 1, 2 from bottom to top |
| Plane pitch | 0.15 m (plane p support plate bottom at z = 0.15 · p) |
| Layer stack per plane | 3 mm aluminium support plate, then layer 0, then layer 1 |
| Layer 0 | Measures X; bars run along Y; SiPM at the +Y end |
| Layer 1 | Measures Y; bars run along X; SiPM at the +X end |
| Bar | 0.325 × 0.025 × 0.010 m polystyrene scintillator, 1 mm WLS fibre |
| Bars per layer | 13, bar index b = 0–12 increasing along the measured axis |
| Channels | 3 planes × 2 layers × 13 bars = 78 |
| Angular resolution | ≈ 34 mrad (7.2 mm per plane over a 0.30 m lever arm) |
| Open-sky rate, 3-plane coincidence | ≈ 3–6 Hz (estimate; computed from the muon source model in T05 and validated in T10) |

The global channel number is:

```latex
\mathrm{channel\_id} = 26\,p + 13\,\ell + b, \qquad p \in \{0,1,2\},\ \ell \in \{0,1\},\ b \in \{0,\dots,12\}
```

The centre of bar b in its measured axis is at −0.1625 + 0.025 · (b + 0.5) m.

**Neutron module** (in `<p>neutron_detector_link`)

| Item | Value |
| --- | --- |
| Moderator | HDPE box, 0.30 × 0.30 × 0.10 m outer, 25 mm walls |
| Sensor layers | 2 × ⁶LiF:ZnS(Ag) sandwich, 0.25 × 0.25 m, 2.3 mm thick |
| Layer positions | Channel 0 at z = −0.010 m, channel 1 at z = +0.010 m |
| Readout | One 6 × 6 mm SiPM per layer via WLS fibre bundle |
| Incoming-intensity correction | From the muon tracker rate (no separate muon paddles) |

The IMU is fixed to the tracker frame, because a tilt error adds directly to the muon angle error and must stay below about 5 mrad.

## 5. Data contract: ROS 2 messages and topics

The emulator and, later, the real detector publish the same messages from one package, `cosmic_sensor_msgs` 0.3.0; onboard software never reads the `*/cosmic/sim/truth/*` topics.

**Topics** (one set per pod; `<p>` is `<capsule_id>/`, or empty for the single-pod case)

| Topic | Message type | Publisher | Typical rate | QoS |
| --- | --- | --- | --- | --- |
| `/<p>cosmic/muon/events` | `cosmic_sensor_msgs/MuonEvent` | Detector (sim or real) | 3–6 Hz × time acceleration | Reliable, keep last 1000 |
| `/<p>cosmic/neutron/pulses` | `cosmic_sensor_msgs/NeutronPulse` | Detector | ≈ 0.3 Hz × time acceleration | Reliable, keep last 1000 |
| `/<p>cosmic/housekeeping` | `cosmic_sensor_msgs/DetectorHousekeeping` | Detector | 1 Hz | Reliable, keep last 10 |
| `/<p>cosmic/imu` | `sensor_msgs/Imu` | IMU on tracker | 100 Hz | Best effort, keep last 10 |
| `/<p>cosmic/sim/truth/muon` | `cosmic_sensor_msgs/MuonTruth` | Emulator only | Same as events | Reliable, keep last 1000 |
| `/<p>cosmic/sim/truth/neutron` | `cosmic_sensor_msgs/NeutronTruth` | Emulator only | 1 Hz | Reliable, keep last 10 |

Example for pod `c01`: `/c01/cosmic/muon/events`, frame `c01/muon_detector_link`. With an empty `capsule_id`: `/cosmic/muon/events`, frame `muon_detector_link`.

**Frame ids:** `header.frame_id` uses the prefixed frame name: `<p>muon_detector_link` for `MuonEvent`, `<p>neutron_detector_link` for `NeutronPulse`, `<p>detector_mount` for `DetectorHousekeeping`, `<p>imu_link` for `Imu`, `map` for `MuonTruth` and `NeutronTruth`.

Recording: rosbag2 with MCAP storage, one bag per run, including `/tf`, `/tf_static` and `/clock`.

**Message definitions**

```text
# MuonHit.msg - one fired bar
uint16 channel_id        # 26*plane + 13*layer + bar
uint8 plane              # 0..2, bottom to top
uint8 layer              # 0 = measures X, 1 = measures Y
uint8 bar                # 0..12 along the measured axis
float32 amplitude_pe     # signal amplitude in photoelectrons
int32 time_offset_ps     # hit time relative to the event time

# MuonEvent.msg - one coincidence in the tracker
std_msgs/Header header   # frame_id: <p>muon_detector_link, stamp: simulation time
uint64 event_id          # unique per detector run
int64 exposure_time_ns   # physical exposure clock (see section 3)
MuonHit[] hits           # all fired bars in the coincidence window

# NeutronPulse.msg - one pulse from a neutron sensor layer
std_msgs/Header header   # frame_id: <p>neutron_detector_link
uint64 pulse_id
int64 exposure_time_ns
uint8 channel_id         # 0 = lower layer, 1 = upper layer
float32 amplitude_pe
float32 psd_value        # pulse-shape value; neutron/gamma separation is done downstream

# DetectorHousekeeping.msg
std_msgs/Header header
string interface_version          # e.g. "0.3.0"
string capsule_id                 # "c01".."c99", or "" for the single-pod case (new in 0.2.0)
float32 temperature_c
float32 pressure_pa
float32 relative_humidity         # 0..1
float32 absolute_humidity_g_m3
float32 sipm_bias_v
float32 time_acceleration         # 1.0 on real hardware
float32 muon_rate_hz              # raw coincidence rate over the last second
float32 neutron_rate_hz           # raw pulse rate over the last second

# MuonTruth.msg - simulation only
std_msgs/Header header
uint64 event_id                    # matches MuonEvent.event_id
geometry_msgs/Vector3 direction    # unit vector of travel, map frame
float32 energy_gev                 # at the top of the scene
geometry_msgs/Point entry_point    # where the track crosses the top tracker plane, map frame
float32 opacity_kg_m2              # sum of density x path length above the detector
bool reached_detector              # false if absorbed in the scene
string[] material_ids              # materials crossed, in order
float32[] path_lengths_m           # path length in each material

# NeutronTruth.msg - simulation only
std_msgs/Header header
float32 expected_rate_hz           # before Poisson sampling
float32 footprint_soil_moisture    # footprint-weighted volumetric water content, m3/m3
float32 footprint_radius_m         # radius holding 86 % of the signal
```

The real detector fills the same fields; `time_acceleration` is then 1.0 and `exposure_time_ns` equals wall-clock time.

## 6. USD material schema and material library

Every prim that muons or neutrons can cross carries five core custom attributes in the `cosmic:` namespace; the emulator reads only `cosmic:*` attributes, never the visual material.

**Attributes on geometry prims**

| Attribute | USD type | Unit | Meaning |
| --- | --- | --- | --- |
| `cosmic:materialId` | token | – | Key into the material library below |
| `cosmic:density_kg_m3` | float | kg/m³ | Density; overrides the library value when set |
| `cosmic:radiationLength_m` | float | m | Radiation length X₀ at this density |
| `cosmic:zOverA` | float | – | Mean Z/A |
| `cosmic:hydrogenMassFraction` | float | – | Hydrogen mass fraction (neutron relevance) |

Two further attributes are used in special cases (rule 4): `cosmic:shellThickness_m` (float, m) on open shells and `cosmic:reservedFor` (token) on reserved volumes.

**Rules**

1. Attributes on a prim apply to all its descendants unless a descendant sets its own.
2. Only `cosmic:materialId` is mandatory; missing numeric attributes are taken from the library.
3. Geometry without any `cosmic:materialId` is an error: the scene validator lists it, and the emulator treats it as air while logging a warning.
4. Meshes should be closed (watertight) so that ray entry and exit points pair up. An open single-surface shell (for example the dome) must carry `cosmic:shellThickness_m`; the emulator then uses that thickness for every crossing. Prims with the guide purpose are reserved volumes (marked with `cosmic:reservedFor`); physics and the emulator ignore them, and they need no material.

**Material library v0** (density, radiation length and Z/A after the Particle Data Group tables; values marked ≈ are estimates, refined with the physics models in T05 and the reference data in T10)

| materialId | Density (kg/m³) | X₀ (m) | Z/A | H mass fraction |
| --- | --- | --- | --- | --- |
| `air` | 1.205 | 303.9 | 0.4992 | 0 |
| `water` | 1000 | 0.3608 | 0.5551 | 0.1119 |
| `concrete` | 2300 | 0.1155 | 0.5027 | 0.0100 |
| `standard_rock` | 2650 | 0.1002 | 0.5000 | 0 |
| `soil_dry` | ≈ 1400 (bulk) | ≈ 0.19 | ≈ 0.50 | ≈ 0.002 |
| `steel` | 7874 | 0.01757 | 0.4656 | 0 |
| `aluminium` | 2699 | 0.08897 | 0.4818 | 0 |
| `lead` | 11350 | 0.005612 | 0.3958 | 0 |
| `polystyrene_scintillator` | 1060 | 0.4131 | 0.5377 | 0.0774 |
| `hdpe` | 950 | 0.4713 | 0.5703 | 0.1437 |
| `polycarbonate` | 1200 | 0.3455 | 0.5270 | 0.0555 |
| `lif_zns_scintillator` | ≈ 2600 | ≈ 0.10 | ≈ 0.48 | 0 |
| `lifepo4_battery` | ≈ 2000 | ≈ 0.12 | ≈ 0.49 | ≈ 0.01 |
| `fr4_pcb` | ≈ 1850 | ≈ 0.175 | ≈ 0.52 | ≈ 0.03 |
| `rubber` | ≈ 1100 | ≈ 0.40 | ≈ 0.55 | ≈ 0.10 |

**Terrain attributes for the neutron emulator** (on the terrain prim)

| Attribute | USD type | Unit | Meaning |
| --- | --- | --- | --- |
| `cosmic:soilMoistureMap` | asset | – | Single-band raster of volumetric water content (m³/m³), aligned to the terrain |
| `cosmic:soilMoistureMapResolution_m` | float | m | Raster cell size |
| `cosmic:soilMoistureDefault` | float | m³/m³ | Value outside the raster |
| `cosmic:soilBulkDensity_kg_m3` | float | kg/m³ | Dry bulk density of the soil |
| `cosmic:latticeWater_kg_kg` | float | kg/kg | Bound water in minerals |

In v0 soil moisture is a property of the terrain, not of separate prims; buildings and roads near a pod are ordinary geometry prims with their own `cosmic:materialId`.

## 7. Environment (sky) configuration

Each scene loads one YAML file, `cosmic_environment.yaml`, referenced from the stage root prim by the attribute `cosmic:environmentConfig` (asset); the default site is Hungary at 47.5° N, 150 m altitude.

```yaml
# cosmic_environment.yaml - interface version 0.3.0
interface_version: "0.3.0"

site:
  latitude_deg: 47.5
  longitude_deg: 19.0
  altitude_m: 150.0
  reference_pressure_pa: 101325.0

atmosphere:
  pressure_pa: 101325.0          # current value; may be a time series file instead
  temperature_c: 15.0
  absolute_humidity_g_m3: 8.0

capsules:                        # pods served by this emulator instance (new in 0.2.0)
  - capsule_id: "c01"
  - capsule_id: "c02"

cosmic_ray:
  intensity_scale: 1.0           # 1.0 = quiet sun; < 1.0 simulates e.g. a Forbush decrease
  muon_generator: "ecomug_sea_level"   # model name; the allowed names are defined in docs/physics_models.md (T05)
  muon_theta_max_deg: 80.0
  muon_energy_min_gev: 0.1
  muon_energy_max_gev: 1000.0

neutron:
  kernel_table: "tables/neutron_kernel_v0.h5"   # own model (T05); indexed by detector height above ground, 0.1-1.5 m
  n0_counts_per_hour: 1000.0     # dry-soil reference rate of this detector; placeholder, needs_measurement

muon_detector:
  response_table: "tables/muon_response_v0.h5"
  energy_threshold_table: "tables/muon_emin_v0.h5"

simulation:
  time_acceleration: 100.0
  rng_seed: 20261123             # uint32 (ADR-0006)
  deterministic: true
```

**Capsules list:** each entry names one pod by its `capsule_id`; an empty list is an error. If `capsules` is missing, one pod with an empty `capsule_id` is assumed, which is the 0.1.0 behaviour. The pods' poses are not part of this file; they come from /tf (section 3).

**Neutron model indexed by height:** the neutron response depends on the height of `<p>neutron_detector_link` above the ground, which the emulator computes from each pod's pose and the terrain. The kernel table therefore has a height axis covering 0.1–1.5 m (ADR-0004); its other axes and the behaviour outside the height range are defined with the model in T05 and T06.

**Tables:** all table files are built by our own code from the models in `docs/physics_models.md` (T05, T06) and stored as versioned HDF5 with provenance metadata (`own_model`, `reference_data`, `cross_check`, `measured`); the Isaac Sim side treats them as opaque inputs passed to the emulator.

Ranges are inclusive unless written as `> 0`; values are compared as IEEE 754 doubles, so NaN is outside every range. The rules are specified and tested in Lean (`formal/MunroFormal/Config.lean`, T02).

| Key | Unit | Allowed range | Who sets it |
| --- | --- | --- | --- |
| `site.latitude_deg` | degree | −90 to 90 | Scene author |
| `site.altitude_m` | m | −500 to 5000 | Scene author |
| `atmosphere.pressure_pa` | Pa | 50 000 to 110 000 | Scene author or time series |
| `capsules` | – | at least one entry | Test author |
| `capsules[].capsule_id` | – | `^(c[0-9]{2})?$`; unique; the empty id only as the single entry | Test author |
| `cosmic_ray.intensity_scale` | – | 0.5 to 1.5 | Test author |
| `cosmic_ray.muon_theta_max_deg` | degree | 0 to 89 | Physics team |
| `neutron.n0_counts_per_hour` | counts/h | > 0 | Physics team |
| `simulation.time_acceleration` | – | 1 to 10 000 | Test author |
| `simulation.rng_seed` | – | uint32: 0 to 4 294 967 295 | Test author |

## Appendix: 3D asset files, integration, viewer and open items

The pod USD references the detector head USD; together they carry the frames of section 3, the geometry of section 4 and the material attributes of section 6. Isaac Sim opens them natively; GLB and STL are flattened copies for viewing.

**Files** (keep all in one folder, because the pod references the detector head by relative path)

| File | Format | Contains | Use |
| --- | --- | --- | --- |
| `cosmic_pod_v0.usda` | USD, text | Shell, dome, base skirt and foot, grip band, deck, all pod frames, reference to the detector head | Master pod asset; generated in T04 |
| `cosmic_pod_v0.glb` | glTF 2.0, binary | Pod and detector flattened; root rotated to glTF Y-up | Quick viewing and sharing |
| `cosmic_pod_v0.stl` | STL | Solid parts of pod and detector merged, values in metres | Only for tools that read nothing else |
| `cosmic_detector_head_v0.usda` / `.glb` / `.stl` | as above | Detector assembly only, root `detector_mount` | Used by the pod; also usable alone |
| `cosmic_capsule_v0.usda` / `.glb` / `.stl` | as above | 0.1.0 capsule with vehicle bay and sensor zones | Reference only; not used by the emulator |
| `build_capsule.py`, `build_detector_head.py` | Python | Scripts that generate the 0.1.0 files | Kept for reference; ported in T04 to `python/cosmic_scene/assets/` (`cosmic-scene build-assets`), which also generates the pod and regenerates the detector head byte for byte |

**Frame prefixes in USD:** the asset carries unprefixed frame names (`capsule_footprint`, `detector_mount`, …). When a pod is placed in a scene, its `capsule_id` gives the prefix that the emulator and the ROS 2 side use for its frames and topics.

**Pods and the carrier:** the carrier robot model is not part of this repository. In tests the pod poses come from scripted trajectories (`cosmic_pose_scripts`); in Isaac Sim the carrier or a deployment script publishes them on /tf (section 3).

**Why not STL as the main format:** STL has no units, no hierarchy, no colours and no custom data, so frames, reserved volumes and material attributes would be lost. USD keeps all of them and is Isaac Sim's own scene format.

**Recommended viewers**

1. Quick look, no installation: drag the `.glb` file into an online glTF viewer, for example [glTF Viewer](https://gltf-viewer.donmccurdy.com/).
2. Desktop, measuring and USD: Blender (free). Import with File → Import → Universal Scene Description for the `.usda` (keep the USD files in one folder), or glTF 2.0 for the `.glb`; dimensions show in the side panel (N key).
3. Final check: open the pod `.usda` in Isaac Sim; reserved volumes, if any, have the guide purpose and show only when guides are made visible.

**Open items for later versions**

- [ ] Carrier robot: grip band geometry, foot geometry and carrier deck height (robot team). T04 uses placeholders: a 10 mm aluminium skirt ring whose bottom face is the foot, and a 6 mm aluminium grip band outside the shell (QUESTIONS.md Q15).
- [ ] Power supply and data link of a deployed pod (battery, radio) (robot team).
- [ ] How pods are identified in a USD stage (for the Isaac Sim extension; QUESTIONS.md Q09).
- [ ] Mounting brackets between the posts and the tracker plates, and post stiffness (Ø 8 mm posts are a placeholder).
- [ ] Levelling of the tracker on uneven ground (keep tilt below ≈ 5 mrad or correct for it).
- [ ] Values marked ≈ in the material library (T05, T10).
- [ ] Effect of the carrier and pod bodies on neutron counts (Milestone 2).
- [ ] Upper module for scattering mode and a second robot for muon navigation (later milestones).
- [ ] Numeric tolerances of the definition of done (T10, approved by the user).

## Changelog

### 0.3 (interface 0.3.0) – 2026-12-23

Decision: ADR-0006 (QUESTIONS.md Q03). Under the versioning rule of section 2 this narrows the accepted environment files, which is a breaking change for files with `rng_seed ≥ 2^32` or an empty `capsules` list; no such file exists, so it is released as 0.3.0 under the draft rule of section 2 (QUESTIONS.md Q11).

- `simulation.rng_seed` is a `uint32` (0 to 4 294 967 295) instead of a `uint64`, so the seed derivation is provably collision-free.
- Seed derivation specified in section 3: stream key (`rng_seed`, component index, capsule index), 64-bit packing, SplitMix64 stream seed.
- The `capsules` list must have at least one entry.
- Range rules stated as inclusive and compared as IEEE 754 doubles.
- `cosmic_sensor_msgs` 0.3.0: only `INTERFACE_VERSION` changes; no message field changes.
- Editorial (T04, no interface change): pod mass computed from the generated asset; asset scripts ported to `cosmic_scene`; placeholder foot and grip band geometry noted in the appendix.

### 0.2 (interface 0.2.0) – 2026-12-23

Additive under the versioning rule of section 2: an empty `capsule_id` reproduces every 0.1.0 topic and frame name. Decisions: ADR-0003, ADR-0004, ADR-0005; open points resolved in QUESTIONS.md Q04, Q05, Q06 and Q08.

- **Several pods (ADR-0003):**
  - new `capsule_id` (`^(c[0-9]{2})?$`), section 3;
  - topics moved under `/<capsule_id>/cosmic/` (section 5); the single-pod case keeps `/cosmic/`;
  - every pod frame carries the prefix `<capsule_id>/`, and `header.frame_id` uses the prefixed name;
  - `DetectorHousekeeping` gains `string capsule_id` (after `interface_version`); `cosmic_sensor_msgs` 0.2.0, `INTERFACE_VERSION = "0.2.0"`; the message type hash changes, so old recordings need the 0.1.0 package;
  - random streams are derived from (`rng_seed`, component name, `capsule_id`) instead of the robot id;
  - environment file: new `capsules:` list; default is one pod with an empty id.
- **Frames:**
  - root frame renamed from `world` to `map` (ENU, REP 105); `MuonTruth` vectors and points are now in `map`;
  - the carrier or deployment system publishes `map → <p>capsule_footprint`.
- **Pod concept (ADR-0004):**
  - section 4 rewritten as "Pod geometry and carrier interface": the vehicle bay is replaced by a 0.06 m base skirt and flat foot, the deck underside is at 0.060 m and everything above it is 0.155 m lower;
  - new frame offsets: `detector_mount` (0, 0, 0.070) directly under `capsule_footprint`, `neutron_detector_link` at 0.126 m and `muon_detector_link` at 0.210 m above the foot; pod height 0.825 m;
  - frames `vehicle_mount`, `top_sensor_mount` and `front_sensor_mount` removed;
  - vehicle-bay requirements replaced by the carrier interface (pose publication, grip band at 0.42–0.48 m, carrier deck, hydrogen-rich parts, power and data);
  - the neutron model is indexed by detector height above ground, 0.1–1.5 m (ADR-0004 range widened from 0.2 m so a pod on the ground, at 0.126 m, is covered);
  - new pod asset `cosmic_pod_v0.usda/.glb/.stl` (generated in T04); the 0.1.0 capsule files are kept for reference.
- **Own physics, no Geant4 (ADR-0005):**
  - Geant4 and its C++ conventions removed from section 2; Lean 4 with Mathlib and NVIDIA Warp added; Python is 3.12, with the Isaac Sim interpreter as an additional target (Q07);
  - references to "steps 8–15" replaced by the tasks that now deliver them (T04–T12): rates, N0 and ≈ material values come from our own models (T05) and reference validation (T10); tolerances are proposed in T10 and approved by the user;
  - environment file comments: `muon_generator` names come from `docs/physics_models.md`, `n0_counts_per_hour` is flagged `needs_measurement`, and tables carry provenance metadata;
  - architecture: the Isaac Sim extension is added as a second wrapper around the same core (section 1).
- **Clarifications (no interface change):**
  - unit-suffix list completed with the suffixes already in use (`_ps`, `_kg_m2`, `_g_m3`, `_v`, `_hz`, `_counts_per_hour`);
  - section 6 now says "five core attributes" and names `cosmic:shellThickness_m` and `cosmic:reservedFor` explicitly;
  - `header.frame_id` for every topic listed in section 5;
  - capsule-id rule added to the configuration range table;
  - audience: "vehicle team" became "robot (carrier) team".

### 0.1 (interface 0.1.0) – 2026-11-23

First version: one detector on one robot, capsule with vehicle bay.
