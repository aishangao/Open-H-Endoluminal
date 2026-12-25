"""Consume an existing /joy publisher. Never start the UR5 serial bridge."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("gui", default_value="false", choices=["false", "true"]),
        DeclareLaunchArgument("hardware", default_value="false", choices=["false", "true"]),
        DeclareLaunchArgument("loaded", default_value="true", choices=["false", "true"]),
        DeclareLaunchArgument("serial_port", default_value=""),
        Node(package="openh_control", executable="control_node", name="openh_control",
             output="screen", parameters=[{
                 "gui": ParameterValue(LaunchConfiguration("gui"), value_type=bool),
                 "hardware": ParameterValue(LaunchConfiguration("hardware"), value_type=bool),
                 "loaded": ParameterValue(LaunchConfiguration("loaded"), value_type=bool),
                 "serial_port": ParameterValue(LaunchConfiguration("serial_port"), value_type=str),
             }]),
    ])
