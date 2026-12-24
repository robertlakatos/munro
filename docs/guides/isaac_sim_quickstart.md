# Isaac Sim quick-start

This guide connects an Isaac Sim scene to the Munro detector emulator. There are two paths:

| Path | What runs where | Status |
| --- | --- | --- |
| **(b) External node** | Isaac Sim publishes `/clock` and `/tf`; `cosmic_emulator_node` (and the viewer) run beside it as ordinary ROS 2 nodes and load the same USD scene read-only | Available. It is the reference path (ADR-0001), tested end to end without Isaac Sim |
| (a) Extension | The same emulator core runs inside Isaac Sim (Warp backend, UI panel) | Comes with T11 (QUESTIONS.md Q48) |

Isaac Sim itself was not available to this project's CI. The Isaac Sim steps below follow the Isaac Sim documentation (ROS 2 clock and transform tree tutorials) but have not been run here. The emulator side is the same as in `run-without-isaac-sim.md`. Please report any step that differs in your Isaac Sim version.

## What the emulator needs from Isaac Sim

Only two things (spec sections 3 and 7, ADR-0003):

1. **`/clock`**: simulation time. The emulator steps on simulation time, so a paused simulation produces no events and a faster one produces them faster.
2. **`/tf` with `map → <p>capsule_footprint` for every pod**. `<p>` is the capsule id with a slash, e.g. `c01/capsule_footprint`. The transform is static while the pod is deployed and changes while it is carried. The stage's world frame is published as `map`. The pod asset (`assets/cosmic_v0/cosmic_pod_v0.usda`) has its root prim at the `capsule_footprint` origin, so the pose of the placed pod prim is exactly this transform.

The emulator publishes the fixed frames inside each pod itself (`/tf_static`, QUESTIONS.md Q38). It loads the structures and their `cosmic:*` materials from the USD scene, and adds each pod's own geometry (shell, dome, deck) at the pod's pose from `/tf`. The scene it loads must therefore hold the same structures as the stage Isaac Sim shows, **but not the pods**: a pod prim in that file would be taken for a fixed structure at its authored position. How pods are recognised in a stage is still open (QUESTIONS.md Q09, decided with T11).

## Path (b): external node

### 1. Prepare the scene

- Stage in metres (`metersPerUnit = 1`), Z up: the Isaac Sim default. The `scenes/*/scene.usda` files already are.
- Every structure that should absorb muons carries a `cosmic:material` (spec section 6; `cosmic-scene check scene.usda` validates this).
- Keep the structures and the pods in separate layers. For example, `site.usda` holds the structures (this is the file the emulator loads), and `stage.usda` sublayers `site.usda` and references the pod asset once per pod (`/World/Pods/c01`, …). Open `stage.usda` in Isaac Sim.
- Name the environment file on the stage (`cosmic:environmentConfig`) or pass it with `environment_file:=`. It lists the capsule ids (spec section 8).

### 2. Enable the ROS 2 bridge

Isaac Sim 6.x ships the `isaacsim.ros2.bridge` extension for ROS 2 Jazzy. Enable it (*Window → Extensions*), and start Isaac Sim from a shell in which ROS 2 Jazzy is sourced, or set up its internal ROS 2 libraries as the Isaac Sim ROS installation guide describes. Isaac Sim and the emulator must use the same `ROS_DOMAIN_ID` and RMW implementation.

### 3. Publish `/clock`

*Tools → Robotics → ROS 2 OmniGraphs → Clock* creates the graph. By hand:

- `omni.graph.action.OnPlaybackTick` → execIn of `isaacsim.ros2.bridge.ROS2PublishClock`;
- `isaacsim.core.nodes.IsaacReadSimulationTime` → timeStamp of `ROS2PublishClock`;
- `isaacsim.ros2.bridge.ROS2Context` → context of `ROS2PublishClock`.

### 4. Publish the pod poses on `/tf`

Add an **Isaac Compute Transform Tree** node (`isaacsim.core.nodes.IsaacComputeTransformTree`) and a **ROS 2 Publish Transform Tree** node (`isaacsim.ros2.bridge.ROS2PublishTransformTree`, default *Computed* mode). Drive them from the same On Playback Tick, simulation time and ROS 2 context.

On the Compute node:
- `targetPrims`: the pod prims, e.g. `/World/Pods/c01`, `/World/Pods/c02`;
- `parentPrim`: empty (world);
- `parentFrameName`: `map`;
- `childFrameNames`: `c01/capsule_footprint`, `c02/capsule_footprint`, in the order of `targetPrims`.

Wire its outputs (execOut, parentFrames, childFrames, translations, orientations) to the matching inputs of the Publish node.

*Tools → Robotics → ROS 2 OmniGraphs → TF Publisher* creates a similar graph. Check its frame names, because the emulator needs exactly `map` and `<p>/capsule_footprint`.

Check from a ROS 2 shell, while the simulation plays:

```bash
ros2 topic hz /clock
ros2 run tf2_ros tf2_echo map c01/capsule_footprint
```

### 5. Start the emulator and the viewer

On the same machine or network, with the workspace built as in `run-without-isaac-sim.md`:

```bash
source /opt/ros/jazzy/setup.bash && source install/setup.bash
export MUNRO_ROOT=/path/to/munro
SCENE=/path/to/site.usda               # the structures of the stage, without the pods
ros2 run cosmic_emulator_node cosmic_emulator_node --ros-args -p use_sim_time:=true \
    -p scene:=$SCENE -p tables_root:=$MUNRO_ROOT
ros2 run cosmic_viewer cosmic_viewer --ros-args -p use_sim_time:=true -p capsule_ids:=c01,c02 \
    -p scene:=$SCENE -p tables_root:=$MUNRO_ROOT
ros2 launch foxglove_bridge foxglove_bridge_launch.xml port:=8765 use_sim_time:=true
```

Every external node needs `use_sim_time:=true`. Then press *Play* in Isaac Sim and connect Foxglove (`viewer.md`).

The emulator waits for the transform of every pod in its environment file. If only some pods are in the scene, pass `-p capsule_ids:=c01`. If the simulation is reset (time jumps back), the emulator starts again from scratch.

### 6. Check

```bash
ros2 topic hz /c01/cosmic/muon/events          # a few hundred per second at time_acceleration 100
ros2 topic echo --once /c01/cosmic/housekeeping
```

With Docker instead of a local ROS 2, run the image on the host network so it sees the Isaac Sim topics:

```bash
docker run --rm --network host -v /path/to/scenes:/scenes munro-emulator:dev \
    ros2 run cosmic_emulator_node cosmic_emulator_node --ros-args -p use_sim_time:=true \
    -p scene:=/scenes/scene.usda -p tables_root:=/munro
```

## Smoke test (T12 acceptance)

1. A stage that sublayers `scenes/slab_void/scene.usda` and places the pod asset at `c01` (0, 0) and `c02` (1, 0); the clock and TF graphs as above. The emulator and the viewer load `scenes/slab_void/scene.usda` itself.
2. The emulator, the viewer and `foxglove_bridge` as in step 5.
3. Play for one minute; take a screenshot of Isaac Sim beside Foxglove with the layout `ros2/cosmic_viewer/layouts/munro_demo.json`.
4. The summaries should show an overall transmission of about 0.9, as in the Docker demo.
