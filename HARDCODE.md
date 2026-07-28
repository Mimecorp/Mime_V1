# HARDCODE.md

Running the `hardcode` branch pipeline: MoveIt Servo doing real IK against a Panda arm
(`mock_components`/`FakeSystem`, no real robot), driven by a hardcoded looping "fake glove"
instead of the ESP32 hardware, rendered live in the web visualizer. No physical hardware
required anywhere in this path.

## What you're running

```
fake_glove.py (hardcoded loop)
      | gRPC StreamTelemetry
      v
Central Engine (server.cpp) -- EKF fusion --
      | gRPC SubscribeFusedState
      v
moveit_bridge_node.cpp (ROS 2) -- FusedState -> PoseStamped --
      | /servo_node/pose_target_cmds
      v
servo_node (MoveIt Servo) -- Jacobian IK --
      | /panda_arm_controller/joint_trajectory
      v
ros2_control (panda_arm_controller + joint_state_broadcaster, mock hardware)
      | /joint_states
      v
rosbridge_websocket (ws://localhost:9090)
      | rosbridge JSON protocol
      v
visualizer (React / Three.js) -- renders the real Panda URDF, joint by joint
```

Four things need to be running at once, in this order. Each gets its own terminal.

## 0. One-time setup

```bash
# ROS 2 side
cd mime_ros2_ws
source /opt/ros/jazzy/setup.bash
colcon build --packages-select mime_moveit_bridge

# fake glove
cd central_engine/tools
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# visualizer
cd visualizer
npm install
```

If `ros2`/`ros2 launch`/`colcon` commands hang indefinitely, your machine's DDS discovery
is likely misconfigured for this network. Fix:
```bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_LOCALHOST_ONLY=1
```
Add these to your `~/.bashrc` if it happens every time.

## 1. Central Engine (gRPC server + EKF)

From `central_engine/`:
```bash
bazel run //engine:server
```
Wait for:
```
Mime Central Engine Server listening on 0.0.0.0:50051
```
First run compiles gRPC/Protobuf/Eigen from scratch and can take several minutes. After
that, leave this terminal running — the server runs forever, you don't restart it between
sessions unless you changed C++ code in `central_engine/`.

## 2. MoveIt Servo pipeline (Panda + Servo + bridge + rosbridge)

From `mime_ros2_ws/`:
```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 launch mime_moveit_bridge mime_servo.launch.py
```

Wait until you see (order may vary slightly):
```
[servo_node]: Servo initialized successfully
[moveit_bridge_node]: Servo switch_command_type(POSE) success=1
[rosbridge_websocket]: Rosbridge WebSocket server started on port 9090
```

**If you see `Address already in use` for rosbridge on port 9090**, a previous instance of
this same launch is still running somewhere. Find and kill it:
```bash
ps aux | grep -i "rosbridge\|servo_node\|moveit_bridge_node\|ros2_control_node" | grep -v grep
kill <pid> ...          # or, to kill everything from this pipeline at once:
pkill -9 -f "ros2_control_node|spawner|servo_node|moveit_bridge_node|rosbridge_websocket|robot_state_publisher|static_transform_publisher"
```
Then relaunch.

`Joint position limit reached on joints: ...` warnings are harmless — the arm just hit a
physical joint limit and is clamping there, not an error.

## 3. Fake glove (hardcoded loop, replaces the ESP32 hardware)

From `central_engine/tools/`:
```bash
source .venv/bin/activate
python3 fake_glove.py
```
This streams a hardcoded circular hand motion straight into the Central Engine's
`StreamTelemetry` RPC — no glove, no relay, no camera needed. You should see the
Central Engine's terminal print moving `Fused Position` values, and the Panda's
`/joint_states` should start changing continuously (not frozen at one pose).

## 4. Visualizer

From `visualizer/`:
```bash
npm run dev
```
Open `http://localhost:5173`. You should see the real Panda arm (not a box) tracing the
loop, driven live by MoveIt Servo.

## Order matters

1 before 2 (the bridge node connects to the gRPC server on startup and will keep retrying
if it's not up yet). 2 before 4 (rosbridge needs to be listening before the browser tries
to connect). 3 can start any time after 1 and 2 are both up.

## Clean restart

If things get into a stuck/weird state (frozen joints, services not responding), kill
everything from step 2/3 and restart clean:
```bash
pkill -9 -f "ros2_control_node|spawner|servo_node|moveit_bridge_node|rosbridge_websocket|robot_state_publisher|static_transform_publisher|fake_glove.py"
rm -f /dev/shm/fastrtps_* /dev/shm/sem.fastrtps_*
ros2 daemon stop && ros2 daemon start
```
Then relaunch step 2 and step 3. You do not need to kill or restart the Central Engine
(step 1) for this — it's independent of the ROS 2 side.

## Known non-issues

- `Joint position limit reached` — informational, not an error.
- Address-already-in-use on port 9090 — a leftover instance of this same pipeline; kill it
  (see step 2) rather than debugging further.
- If the arm freezes at one pose and never resumes moving, check
  `ros2 topic echo /servo_node/status --once` — `code: 0` means healthy; other codes mean
  Servo is deliberately halting (near a singularity or, if you re-enable
  `check_collisions` in `servo_params.yaml`, a self-collision).
