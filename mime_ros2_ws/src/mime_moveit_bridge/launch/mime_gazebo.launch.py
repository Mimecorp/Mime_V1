"""MoveIt Servo pipeline on a physics-simulated Panda in Gazebo Harmonic (gazebo branch).

Same data flow as mime_servo.launch.py, but the mock_components hardware is replaced by
gz_ros2_control: Gazebo hosts /controller_manager, simulates gravity/inertia/joint dynamics,
and publishes /clock. Every node runs on sim time.

Launch args:
  gui:=false   run Gazebo headless (server only) - useful on WSL2 if the GUI is slow;
               the browser visualizer still works since it only reads /joint_states.
  world:=...   Gazebo world SDF (default: empty.sdf)
"""
import os

import xacro
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    RegisterEventHandler,
)
from launch.conditions import IfCondition, UnlessCondition
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_param_builder import ParameterBuilder
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder


def generate_launch_description():
    pkg_share = get_package_share_directory("mime_moveit_bridge")
    urdf_xacro = os.path.join(pkg_share, "urdf", "panda_gazebo.urdf.xacro")
    use_sim_time = {"use_sim_time": True}

    gui = LaunchConfiguration("gui")
    world = LaunchConfiguration("world")

    # Gazebo + robot_state_publisher get the 'world'-rooted URDF (keeps the base fixed in
    # Gazebo and publishes world->panda_link0 TF, replacing the static_transform_publisher).
    gazebo_robot_description = {
        "robot_description": xacro.process_file(
            urdf_xacro, mappings={"add_world_link": "true"}
        ).toxml()
    }

    # MoveIt/Servo get the panda_link0-rooted URDF, since panda.srdf's virtual joint
    # already attaches panda_link0 to world.
    moveit_config = (
        MoveItConfigsBuilder("moveit_resources_panda")
        .robot_description(file_path=urdf_xacro, mappings={"add_world_link": "false"})
        .joint_limits(file_path="config/hard_joint_limits.yaml")
        .to_moveit_configs()
    )

    servo_params = {
        "moveit_servo": ParameterBuilder("mime_moveit_bridge")
        .yaml("config/servo_params.yaml")
        .to_dict()
    }
    acceleration_filter_update_period = {"update_period": 0.01}
    planning_group_name = {"planning_group_name": "panda_arm"}

    gz_sim_launch = PathJoinSubstitution(
        [get_package_share_directory("ros_gz_sim"), "launch", "gz_sim.launch.py"]
    )
    gazebo_gui = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(gz_sim_launch),
        launch_arguments={"gz_args": ["-r ", world], "on_exit_shutdown": "true"}.items(),
        condition=IfCondition(gui),
    )
    gazebo_headless = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(gz_sim_launch),
        launch_arguments={"gz_args": ["-r -s ", world], "on_exit_shutdown": "true"}.items(),
        condition=UnlessCondition(gui),
    )

    clock_bridge = Node(
        package="ros_gz_bridge",
        executable="parameter_bridge",
        name="clock_bridge",
        arguments=["/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock"],
        output="screen",
    )

    robot_state_publisher = Node(
        package="robot_state_publisher",
        executable="robot_state_publisher",
        name="robot_state_publisher",
        output="both",
        parameters=[gazebo_robot_description, use_sim_time],
    )

    spawn_robot = Node(
        package="ros_gz_sim",
        executable="create",
        name="spawn_panda",
        arguments=["-topic", "robot_description", "-name", "panda"],
        output="screen",
    )

    joint_state_broadcaster_spawner = Node(
        package="controller_manager",
        executable="spawner",
        arguments=[
            "joint_state_broadcaster",
            "--controller-manager-timeout",
            "300",
            "--controller-manager",
            "/controller_manager",
        ],
    )

    panda_arm_controller_spawner = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["panda_arm_controller", "-c", "/controller_manager"],
    )

    # /controller_manager only exists once the robot (and its gz_ros2_control plugin)
    # is in the world, so spawn controllers after `create` has finished.
    spawn_controllers_after_robot = RegisterEventHandler(
        OnProcessExit(
            target_action=spawn_robot,
            on_exit=[joint_state_broadcaster_spawner, panda_arm_controller_spawner],
        )
    )

    servo_node = Node(
        package="moveit_servo",
        executable="servo_node",
        name="servo_node",
        parameters=[
            servo_params,
            acceleration_filter_update_period,
            planning_group_name,
            moveit_config.robot_description,
            moveit_config.robot_description_semantic,
            moveit_config.robot_description_kinematics,
            moveit_config.joint_limits,
            use_sim_time,
        ],
        output="screen",
    )

    moveit_bridge_node = Node(
        package="mime_moveit_bridge",
        executable="moveit_bridge_node",
        name="moveit_bridge_node",
        output="screen",
        parameters=[{
            "target_pose_topic": "/servo_node/pose_target_cmds",
            "base_frame": "panda_link0",
            "target_scale": 1.0,
            "target_offset_x": 0.0,
            "target_offset_y": 0.0,
            "target_offset_z": 0.0,
        }, use_sim_time],
    )

    rosbridge_node = Node(
        package="rosbridge_server",
        executable="rosbridge_websocket",
        name="rosbridge_websocket",
        output="screen",
    )

    return LaunchDescription([
        DeclareLaunchArgument("gui", default_value="true",
                              description="Start the Gazebo GUI (false = headless server)"),
        DeclareLaunchArgument("world", default_value="empty.sdf",
                              description="Gazebo world SDF file"),
        gazebo_gui,
        gazebo_headless,
        clock_bridge,
        robot_state_publisher,
        spawn_robot,
        spawn_controllers_after_robot,
        servo_node,
        moveit_bridge_node,
        rosbridge_node,
    ])
