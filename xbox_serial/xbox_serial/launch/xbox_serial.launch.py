from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import EnvironmentVariable, LaunchConfiguration, PythonExpression
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


# SDL's built-in mapping treats this device's right stick as two triggers.
SHANWAN_MAPPING = (
    '03000000632500002605000010010000,SHANWAN HX Twin USB Gamepad,'
    'a:b0,b:b1,x:b3,y:b4,back:b10,guide:b12,start:b11,'
    'leftstick:b13,rightstick:b14,leftshoulder:b6,rightshoulder:b7,'
    'dpup:h0.1,dpdown:h0.4,dpleft:h0.8,dpright:h0.2,'
    'leftx:a0,lefty:a1,rightx:a2,righty:a3,lefttrigger:a5,righttrigger:a4,'
    'platform:Linux,'
)


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('serial_port', default_value='/dev/ttyUSB0'),
        DeclareLaunchArgument('device_id', default_value='0'),
        DeclareLaunchArgument('frame_footer', default_value='33'),
        DeclareLaunchArgument('panel', default_value='true'),
        DeclareLaunchArgument('joy_driver', default_value='game_controller_node',
                              choices=['game_controller_node', 'joy_node']),
        DeclareLaunchArgument('axis_indices', default_value='[0, 1, 2, 3]'),
        DeclareLaunchArgument('button_indices', default_value='[0, 1, 2, 3]'),
        Node(
            package='joy',
            executable=LaunchConfiguration('joy_driver'),
            additional_env={'SDL_GAMECONTROLLERCONFIG': [
                EnvironmentVariable('SDL_GAMECONTROLLERCONFIG', default_value=''),
                '\n', SHANWAN_MAPPING,
            ]},
            output='screen',
            parameters=[{
                'device_id': ParameterValue(LaunchConfiguration('device_id'), value_type=int),
                'autorepeat_rate': 20.0,
                'deadzone': 0.05,
            }],
        ),
        Node(
            package='xbox_serial',
            executable='run',
            output='screen',
            parameters=[{
                'serial_port': ParameterValue(LaunchConfiguration('serial_port'), value_type=str),
                'axis_indices': LaunchConfiguration('axis_indices'),
                'button_indices': LaunchConfiguration('button_indices'),
                'frame_footer': ParameterValue(LaunchConfiguration('frame_footer'), value_type=int),
            }],
        ),
        Node(
            package='xbox_serial',
            executable='joy_panel',
            condition=IfCondition(LaunchConfiguration('panel')),
            output='screen',
            parameters=[{
                'layout': PythonExpression([
                    "'standard' if '", LaunchConfiguration('joy_driver'),
                    "' == 'game_controller_node' else 'raw'",
                ]),
            }],
        ),
    ])
