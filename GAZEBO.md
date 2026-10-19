# GAZEBO.md

Running the `gazebo` branch: the same pipeline as [HARDCODE.md](HARDCODE.md), but the Panda arm is
**physics-simulated in Gazebo Harmonic** instead of using `mock_components`. Gravity, inertia, joint
dynamics and tracking lag are real (simulated), so this is a much closer rehearsal for real hardware.

## What changed vs. `hardcode`

```
hardcode:  servo_node -> panda_arm_controller -> mock_components (instantly "reaches" any command)
gazebo:    servo_node -> panda_arm_controller -> gz_ros2_control -> Gazebo physics
```

Everything upstream (fake glove, Central Engine, bridge node, Servo) and downstream (rosbridge,
web visualizer) is unchanged. New files, all in `mime_ros2_ws/src/mime_moveit_bridge/`:

| File | Purpose |
|---|---|
| `urdf/panda_gazebo.urdf.xacro` | Panda description with `gz_ros2_control/GazeboSimSystem` hardware + the Gazebo plugin. Arg `add_world_link` picks a `world`-rooted variant (Gazebo + robot_state_publisher) or a `panda_link0`-rooted one (MoveIt, because `panda.srdf` already has a world virtual joint). |
| `config/gz_ros2_controllers.yaml` | Controllers loaded by Gazebo's built-in controller manager (arm trajectory controller + joint state broadcaster). |
| `launch/mime_gazebo.launch.py` | Starts Gazebo, spawns the Panda, bridges `/clock`, spawns controllers, then Servo + bridge + rosbridge. All nodes use sim time. |

`launch/mime_servo.launch.py` (the mock-hardware version) still works on this branch.

## 0. One-time setup

Everything from HARDCODE.md step 0, plus Gazebo and its ROS 2 integration:
```bash
sudo apt update
sudo apt install -y ros-jazzy-ros-gz ros-jazzy-gz-ros2-control

cd mime_ros2_ws
source /opt/ros/jazzy/setup.bash
colcon build --packages-select mime_moveit_bridge
```

## Running

Same four terminals and order as HARDCODE.md. Only step 2 changes:

```bash
# 1. Central Engine, from central_engine/
bazel run //engine:server

# 2. Gazebo + MoveIt Servo pipeline, from mime_ros2_ws/
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch mime_moveit_bridge mime_gazebo.launch.py            # with Gazebo GUI
ros2 launch mime_moveit_bridge mime_gazebo.launch.py gui:=false # headless (faster on WSL2)

# 3. Fake glove, from central_engine/tools/
source .venv/bin/activate && python3 fake_glove.py

# 4. Visualizer, from visualizer/
npm run dev    # http://localhost:5173
```

Wait in step 2 for the controllers to load (`Configured and activated panda_arm_controller`) and for
`Servo initialized successfully` before starting the glove.

## Checks

```bash
ros2 control list_controllers              # both controllers 'active'
ros2 topic hz /clock                       # sim clock is ticking
ros2 topic echo /joint_states --once       # joint angles from Gazebo
ros2 topic echo /servo_node/status --once  # code: 0 = healthy
```

## Troubleshooting

- **Gazebo GUI is slow / black window on WSL2** - run with `gui:=false`. The browser visualizer still
  shows the arm since it only reads `/joint_states`.
- **Arm sags or lags behind commands** - expected to some degree (that's the point of physics).
  gz_ros2_control turns position commands into velocity commands with a proportional gain
  (`position_proportional_gain`, default 0.1); raise it if tracking is too soft.
- **Servo halts with a stale-command / latency warning** - a node is not on sim time. Every node in
  `mime_gazebo.launch.py` sets `use_sim_time: true`; anything you add must too.
- **Clean restart** - as in HARDCODE.md, plus kill Gazebo:
  `pkill -9 -f "gz sim|ros_gz_bridge|parameter_bridge"`.
