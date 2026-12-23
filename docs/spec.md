# Cosmic sensor robot – Simulation interface specification v0.1

Version 0.1 · 2026-11-23 · Master copy moved from the shared document to this repository on 2026-12-23.

This specification fixes steps 1–7 of Milestone 1, so the Isaac Sim team can build the detector asset, the scene and the ROS 2 integration while the physics team builds the emulator. Every decision below is binding for both teams; changes follow the versioning rule in section 2.

## Purpose and status

- **Audience:** Isaac Sim integration team, physics and emulator team, onboard software team, vehicle team.
- **Document version:** 0.1 (draft). **Interface version:** `cosmic_interface 0.1.0`.
- **Language:** this file is the master. A Hungarian translation exists in the original shared document and may lag behind; if they differ, this file wins.
- **Companion files:** `cosmic_capsule_v0.usda` (capsule with reserved vehicle bay; references the detector head), `cosmic_detector_head_v0.usda` (detector only), each with a `.glb` copy for viewing and a `.stl` copy with geometry only. They live in `assets/cosmic_v0/`. See the appendix.
- **Not covered here:** steps 8–15 of Milestone 1 (physics tables, emulator, test scenes, validation, hand-over), which build on this document.

## 1. Milestone 1 scope

Milestone 1 delivers a simulated robot whose detector publishes realistic raw muon and neutron data over ROS 2 in Isaac Sim, in exactly the format the real detector will use later. Architecture decision (option B): the emulator runs as a standalone ROS 2 node beside Isaac Sim. It reads the robot pose from /tf and the clock from /clock, loads the same USD scene file and publishes the detector topics; the Isaac Sim side writes no emulator code. Moving objects other than the robot are not simulated in v0; the emulator core keeps a pose per scene object, so they can be added later from /tf without changing the architecture.

**In scope**

- Muon absorption mode: the robot stands still under or inside a structure and counts muons by direction.
- Neutron counting over soil with a homogeneous or gridded moisture field, both while standing and while driving.
- One detector head (tracker + neutron module) on one robot.
- Time acceleration, fixed random seeds and simulation-only ground-truth topics.

**Out of scope (later milestones)**

- Scattering mode (needs an upper module), muon navigation, 3D reconstruction, next-best-view planning.
- Effect of the robot body on neutron counts, real hardware, calibration against measurements.

**Definition of done** (numeric tolerances are set in step 10 of Milestone 1)

1. The detector asset in an Isaac Sim scene publishes all four topic groups of section 5, and every message validates against the contract.
2. Under open sky the muon event rate matches the reference rate of step 8 within tolerance.
3. Under the reference concrete slab with a void, the transmission per direction bin shows the void within tolerance.
4. Changing the soil moisture raster changes the neutron count rate as the reference kernel predicts, within statistical tolerance.
5. Two runs with the same seed, scene and trajectory produce identical event streams.

## 2. Technical environment and coding conventions

Both teams work on Ubuntu 24.04 with Isaac Sim 6.2 and ROS 2 Jazzy; exact patch versions are pinned in the repository at kick-off.

| Component | Version | Note |
| --- | --- | --- |
| Operating system | Ubuntu 24.04 LTS | Same image for developers and CI |
| Isaac Sim | 6.2 | Latest documented release at the time of writing ([docs](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/ros2_tutorials/index.html)) |
| ROS 2 | Jazzy Jalisco | Officially tested and recommended with Isaac Sim, together with Humble |
| Python | Interpreter bundled with Isaac Sim | The standalone emulator library must run on it too |
| Geant4 | Latest 11.x release at kick-off | Pinned; used offline only |
| Recording | rosbag2 with MCAP storage | One bag per test run |
| Repository | One Git monorepo | Spec, tables, emulator, test scenes, viewer node |

**Coding conventions (binding for all code)**

- Everything in code is English: identifiers, comments, docstrings, log messages, configuration keys, commit messages and pull request text.
- Python follows PEP 8: `snake_case` functions and variables, `PascalCase` classes, `UPPER_SNAKE_CASE` constants, type hints everywhere, Google-style docstrings; formatted with `ruff format`, linted with `ruff check`.
- C++ (Geant4 side) follows the Google C++ Style Guide, formatted with `clang-format`; classes that extend Geant4 keep the Geant4 base names.
- ROS 2: package names `snake_case`, message types `PascalCase`, fields and topic names `snake_case`, all topics under the `/cosmic` namespace.
- Physical quantities carry their unit as a name suffix: `_m`, `_s`, `_ns`, `_rad`, `_deg`, `_pa`, `_kg_m3`, `_gev`, `_pe`. No unnamed numeric constants.
- The specification is bilingual; code and code documentation are English only.

**Versioning rule:** the interface (messages, USD schema, configuration format) uses semantic versioning. A breaking change raises the major version and needs approval from both teams; additions raise the minor version.

## 3. Units, coordinate frames, time and random seeds

All interfaces use SI units, a right-handed Z-up frame tree following ROS REP 103/105, simulation time in nanoseconds and one global random seed.

**Units**

- SI everywhere: metres, kilograms, seconds, pascals, kelvin for physics; radians for angles in data.
- Allowed exceptions, always with a unit suffix: energy in GeV (`_gev`), signal amplitude in photoelectrons (`_pe`), angles in degrees in configuration files only (`_deg`), temperature in °C in housekeeping (`_c`).
- USD stage metadata: `metersPerUnit = 1`, `kilogramsPerUnit = 1`, `upAxis = "Z"`.

**Coordinate frames**

Axes: X forward, Y left, Z up. The world frame is ENU (X east, Y north, Z up). The capsule asset is the robot body: its root `capsule_footprint` is the ground point under the capsule axis, and it holds every frame below. The vehicle team owns `base_footprint`, `base_link` and the drive, and provides one transform, `base_link → vehicle_mount`; when the robot stands level, `base_footprint` coincides with `capsule_footprint`. In v0 all frames are axis-aligned, so only translations are given.

| Frame | Parent | Translation to parent (m) | Origin |
| --- | --- | --- | --- |
| `capsule_footprint` | world | from localisation | Ground point under the capsule axis |
| `vehicle_mount` | `capsule_footprint` | (0, 0, 0.215) | Centre of the underside of the deck; the vehicle's top face attaches here |
| `detector_mount` | `vehicle_mount` | (0, 0, 0.010) | Centre of the top face of the deck = bottom of the detector mounting plate |
| `neutron_detector_link` | `detector_mount` | (0, 0, 0.056) | Centre of the neutron sensor stack (0.281 m above ground) |
| `muon_detector_link` | `detector_mount` | (0, 0, 0.140) | Centre of the bottom face of plane 0 support plate (0.365 m above ground) |
| `imu_link` | `muon_detector_link` | (−0.14, −0.14, −0.005) | IMU chip, rigidly fixed to the tracker frame |
| `top_sensor_mount` | `capsule_footprint` | (0, 0, 0.98) | Dome apex; base of the top sensor zone (e.g. LiDAR) |
| `front_sensor_mount` | `capsule_footprint` | (0.17, 0, 0.80) | Centre of the front sensor zone inside the dome (e.g. camera) |

**Direction convention**

- A muon direction is the unit vector of travel, pointing downward for sky muons.
- Zenith angle θ is measured between the arrival direction (the opposite of travel) and +Z; azimuth φ from +X toward +Y of the frame it is expressed in.
- The sky is generated in the world frame; hits are reported in `muon_detector_link`. Detector tilt comes from `imu_link`.

**Time**

- All nodes run with `use_sim_time = true`; `header.stamp` is the simulation time of the step that produced the message.
- Time acceleration factor `time_acceleration` (≥ 1) is set in the environment file. Each event also carries `exposure_time_ns`: the physical exposure clock, which runs `time_acceleration` times faster than simulation time.
- Internal time values are `int64` nanoseconds.

**Random seeds**

- One global `rng_seed` (`uint64`) in the environment file. Each component derives its own stream from (`rng_seed`, component name, robot id).
- Same seed, scene, trajectory and software version must give an identical event stream. Tests run the GPU emulator in deterministic mode.

## 4. Capsule, detector assembly and vehicle interface v0

The robot body is a 0.50 m diameter, 0.98 m tall capsule. Inside it, a deck at 0.215 m carries the detector assembly; below the deck a cylindrical vehicle bay is left empty for the drive. Any vehicle that fits the bay and bolts to the underside of the deck can carry the capsule, so the design depends on size only, not on vehicle type.

**Plane size:** the planes are 0.325 m square (13 bars of 25 mm) so the assembly fits the 0.50 m capsule; a 0.35 m plane would have a 0.495 m diagonal.

**Capsule and vehicle interface (requirements on the vehicle)**

| Item | Requirement |
| --- | --- |
| Vehicle bay | Cylinder Ø 0.46 m, height 0.215 m from the ground to the deck underside; all vehicle parts stay inside it |
| Attachment | Vehicle top face bolted to the deck underside at `vehicle_mount`; proposed pattern 4 × M6 on a 0.20 m square (to be confirmed) |
| Deck height | Deck underside 0.215 m above level ground with the vehicle standing; tolerance ± 5 mm |
| Payload | ≈ 31.4 kg (capsule shell, deck and detector), plus the vehicle's own sensors |
| Shell clearance | Shell bottom edge 0.03 m above ground; wheels or tracks must stay inside the shell outline |
| Levelling | Deck horizontal when the robot stands level; static tilt below ≈ 5 mrad, or measured by `imu_link` and corrected |
| Top sensor zone | Cylinder Ø 0.10 × 0.08 m on the dome apex (`top_sensor_mount`), e.g. for the LiDAR |
| Front sensor zone | Box 0.06 × 0.10 × 0.06 m inside the dome (`front_sensor_mount`), e.g. for a camera behind a window |
| Hydrogen-rich parts in the bay | Battery and thick plastic parts change the neutron count rate; report their position and mass |
| Power and data | 12 V DC, ≈ 5 W for the detector; Ethernet link to the vehicle computer (details in a later version) |

**Detector assembly (inside the capsule)**

| Item | Value |
| --- | --- |
| Envelope | Cylinder Ø 0.484 m, height 0.483 m above `detector_mount` |
| Mass | ≈ 19.2 kg; centre of mass ≈ 0.17 m above `detector_mount`, on the axis |
| Structure | Round 6 mm aluminium mounting plate, four Ø 8 mm posts, neutron module at the bottom, tracker above |
| View upward | Only the polycarbonate dome and the small top sensor above the tracker; no other equipment |

**Height of the neutron module:** with the module centre 0.281 m above ground, the neutron footprint stays in the usual range of cosmic-ray neutron sensors, which are often mounted much higher. An earlier draft asked for the lowest possible height; that is not needed. The height only has to be known and constant, because the kernel of step 8 is computed for it.

**Muon tracker** (all z values in `muon_detector_link`)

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
| Open-sky rate, 3-plane coincidence | ≈ 3–6 Hz (estimate; fixed in step 8) |

The global channel number is:

```latex
\mathrm{channel\_id} = 26\,p + 13\,\ell + b, \qquad p \in \{0,1,2\},\ \ell \in \{0,1\},\ b \in \{0,\dots,12\}
```

The centre of bar b in its measured axis is at −0.1625 + 0.025 · (b + 0.5) m.

**Neutron module** (in `neutron_detector_link`)

| Item | Value |
| --- | --- |
| Moderator | HDPE box, 0.30 × 0.30 × 0.10 m outer, 25 mm walls |
| Sensor layers | 2 × ⁶LiF:ZnS(Ag) sandwich, 0.25 × 0.25 m, 2.3 mm thick |
| Layer positions | Channel 0 at z = −0.010 m, channel 1 at z = +0.010 m |
| Readout | One 6 × 6 mm SiPM per layer via WLS fibre bundle |
| Incoming-intensity correction | From the muon tracker rate (no separate muon paddles) |

The IMU is fixed to the tracker frame, because a tilt error adds directly to the muon angle error and must stay below about 5 mrad.

## 5. Data contract: ROS 2 messages and topics

The emulator and, later, the real detector publish the same messages from one package, `cosmic_sensor_msgs` 0.1.0; onboard software never reads the `/cosmic/sim/truth/*` topics.

**Topics**

| Topic | Message type | Publisher | Typical rate | QoS |
| --- | --- | --- | --- | --- |
| `/cosmic/muon/events` | `cosmic_sensor_msgs/MuonEvent` | Detector (sim or real) | 3–6 Hz × time acceleration | Reliable, keep last 1000 |
| `/cosmic/neutron/pulses` | `cosmic_sensor_msgs/NeutronPulse` | Detector | ≈ 0.3 Hz × time acceleration | Reliable, keep last 1000 |
| `/cosmic/housekeeping` | `cosmic_sensor_msgs/DetectorHousekeeping` | Detector | 1 Hz | Reliable, keep last 10 |
| `/cosmic/imu` | `sensor_msgs/Imu` | IMU on tracker | 100 Hz | Best effort, keep last 10 |
| `/cosmic/sim/truth/muon` | `cosmic_sensor_msgs/MuonTruth` | Emulator only | Same as events | Reliable, keep last 1000 |
| `/cosmic/sim/truth/neutron` | `cosmic_sensor_msgs/NeutronTruth` | Emulator only | 1 Hz | Reliable, keep last 10 |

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
std_msgs/Header header   # frame_id: muon_detector_link, stamp: simulation time
uint64 event_id          # unique per detector run
int64 exposure_time_ns   # physical exposure clock (see section 3)
MuonHit[] hits           # all fired bars in the coincidence window

# NeutronPulse.msg - one pulse from a neutron sensor layer
std_msgs/Header header   # frame_id: neutron_detector_link
uint64 pulse_id
int64 exposure_time_ns
uint8 channel_id         # 0 = lower layer, 1 = upper layer
float32 amplitude_pe
float32 psd_value        # pulse-shape value; neutron/gamma separation is done downstream

# DetectorHousekeeping.msg
std_msgs/Header header
string interface_version          # e.g. "0.1.0"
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
geometry_msgs/Vector3 direction    # unit vector of travel, world frame
float32 energy_gev                 # at the top of the scene
geometry_msgs/Point entry_point    # where the track crosses the top tracker plane, world frame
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

Every prim that muons or neutrons can cross carries five custom attributes in the `cosmic:` namespace; the emulator reads only these, never the visual material.

**Attributes on geometry prims**

| Attribute | USD type | Unit | Meaning |
| --- | --- | --- | --- |
| `cosmic:materialId` | token | – | Key into the material library below |
| `cosmic:density_kg_m3` | float | kg/m³ | Density; overrides the library value when set |
| `cosmic:radiationLength_m` | float | m | Radiation length X₀ at this density |
| `cosmic:zOverA` | float | – | Mean Z/A |
| `cosmic:hydrogenMassFraction` | float | – | Hydrogen mass fraction (neutron relevance) |

**Rules**

1. Attributes on a prim apply to all its descendants unless a descendant sets its own.
2. Only `cosmic:materialId` is mandatory; missing numeric attributes are taken from the library.
3. Geometry without any `cosmic:materialId` is an error: the scene validator lists it, and the emulator treats it as air while logging a warning.
4. Meshes should be closed (watertight) so that ray entry and exit points pair up. An open single-surface shell (for example the dome) must carry `cosmic:shellThickness_m` (float, m); the emulator then uses that thickness for every crossing. Prims with the guide purpose are reserved volumes (marked with cosmic:reservedFor); physics and the emulator ignore them, and they need no material.

**Material library v0** (density, radiation length and Z/A after the Particle Data Group tables; values marked ≈ are estimates refined in step 8)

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

In v0 soil moisture is a property of the terrain, not of separate prims; buildings and roads near the robot are ordinary geometry prims with their own `cosmic:materialId`.

## 7. Environment (sky) configuration

Each scene loads one YAML file, `cosmic_environment.yaml`, referenced from the stage root prim by the attribute `cosmic:environmentConfig` (asset); the default site is Hungary at 47.5° N, 150 m altitude.

```yaml
# cosmic_environment.yaml - interface version 0.1.0
interface_version: "0.1.0"

site:
  latitude_deg: 47.5
  longitude_deg: 19.0
  altitude_m: 150.0
  reference_pressure_pa: 101325.0

atmosphere:
  pressure_pa: 101325.0          # current value; may be a time series file instead
  temperature_c: 15.0
  absolute_humidity_g_m3: 8.0

cosmic_ray:
  intensity_scale: 1.0           # 1.0 = quiet sun; < 1.0 simulates e.g. a Forbush decrease
  muon_generator: "ecomug_sea_level"
  muon_theta_max_deg: 80.0
  muon_energy_min_gev: 0.1
  muon_energy_max_gev: 1000.0

neutron:
  kernel_table: "tables/neutron_kernel_v0.h5"
  n0_counts_per_hour: 1000.0     # dry-soil reference rate of this detector, fixed in step 8

muon_detector:
  response_table: "tables/muon_response_v0.h5"
  energy_threshold_table: "tables/muon_emin_v0.h5"

simulation:
  time_acceleration: 100.0
  rng_seed: 20261123
  deterministic: true
```

| Key | Unit | Allowed range | Who sets it |
| --- | --- | --- | --- |
| `site.latitude_deg` | degree | −90 to 90 | Scene author |
| `site.altitude_m` | m | −500 to 5000 | Scene author |
| `atmosphere.pressure_pa` | Pa | 50 000 to 110 000 | Scene author or time series |
| `cosmic_ray.intensity_scale` | – | 0.5 to 1.5 | Test author |
| `cosmic_ray.muon_theta_max_deg` | degree | 0 to 89 | Physics team |
| `neutron.n0_counts_per_hour` | counts/h | > 0 | Physics team |
| `simulation.time_acceleration` | – | 1 to 10 000 | Test author |
| `simulation.rng_seed` | – | uint64 | Test author |

Table files are versioned with the physics team's release; the Isaac Sim side treats them as opaque inputs passed to the emulator.

## Appendix: 3D asset files, integration, viewer and open items

The capsule USD is the robot body and references the detector head USD; together they carry the frames of section 3, the geometry of section 4 and the material attributes of section 6. Isaac Sim opens them natively; GLB and STL are flattened copies for viewing.

**Files** (keep all in one folder, because the capsule references the detector head by relative path)

| File | Format | Contains | Use |
| --- | --- | --- | --- |
| `cosmic_capsule_v0.usda` | USD, text | Shell, deck, all capsule frames, reserved volumes (guide purpose) for the vehicle bay and sensor zones, reference to the detector head, empty `vehicle` placeholder | Master robot body; the vehicle is referenced into it |
| `cosmic_capsule_v0.glb` | glTF 2.0, binary | Capsule and detector flattened, reserved volumes shown semi-transparent (vehicle bay orange, sensor zones green); root rotated to glTF Y-up | Quick viewing and sharing |
| `cosmic_capsule_v0.stl` | STL | Solid parts of capsule and detector merged, values in metres; no reserved volumes | Only for tools that read nothing else |
| `cosmic_detector_head_v0.usda` / `.glb` / `.stl` | as above | Detector assembly only, root `detector_mount` | Used by the capsule; also usable alone |
| `build_capsule.py`, `build_detector_head.py` | Python | Scripts that generate all files | Regenerate after a geometry change |

**Integration of a vehicle:** the vehicle asset's root must be the centre of its top mounting face (Z up, X forward), with all its geometry inside the vehicle bay. It is then referenced into the placeholder without any offset:

```text
over "capsule_footprint"
{
    over "vehicle_mount"
    {
        over "vehicle" (
            prepend references = @./my_vehicle.usda@    # vehicle team's asset
        )
        {
        }
    }
}
```

In ROS 2 the vehicle team publishes the static transform `base_link → vehicle_mount`; the capsule frames follow from the asset.

**Why not STL as the main format:** STL has no units, no hierarchy, no colours and no custom data, so frames, reserved volumes and material attributes would be lost. USD keeps all of them and is Isaac Sim's own scene format.

**Recommended viewers**

1. Quick look, no installation: drag `cosmic_capsule_v0.glb` into an online glTF viewer, for example [glTF Viewer](https://gltf-viewer.donmccurdy.com/).
2. Desktop, measuring and USD: Blender (free). Import with File → Import → Universal Scene Description for the `.usda` (keep both USD files in one folder), or glTF 2.0 for the `.glb`; dimensions show in the side panel (N key).
3. Final check: open `cosmic_capsule_v0.usda` in Isaac Sim; reserved volumes have the guide purpose and show only when guides are made visible.

**Open items for later versions**

- [ ] Vehicle choice; confirmation of the bolt pattern and the deck height tolerance (vehicle team).
- [ ] Camera window in the dome and LiDAR mount detail; the small muon shadow of the LiDAR above the tracker is accepted in v0.
- [ ] Mounting brackets between the posts and the tracker plates, and post stiffness (Ø 8 mm posts are a placeholder).
- [ ] Levelling of the tracker on uneven ground (keep tilt below ≈ 5 mrad or correct for it).
- [ ] Values marked ≈ in the material library (refined in step 8).
- [ ] Effect of the vehicle and capsule on neutron counts (Milestone 2).
- [ ] Upper module for scattering mode and the second robot for muon navigation (later milestones).
- [ ] Numeric tolerances of the definition of done (step 10).
