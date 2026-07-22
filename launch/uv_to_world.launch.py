import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    config = os.path.join(
        get_package_share_directory('uv_to_world'), 'config', 'uv_to_world.yaml')
    return LaunchDescription([
        Node(package='uv_to_world', executable='uv_to_world_node',
             name='uv_to_world', output='screen', parameters=[config]),
    ])
