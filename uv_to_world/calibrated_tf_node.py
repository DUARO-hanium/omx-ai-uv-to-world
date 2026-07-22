import os

from geometry_msgs.msg import TransformStamped
import rclpy
from rclpy.node import Node
from tf2_ros.static_transform_broadcaster import StaticTransformBroadcaster
import yaml


class CalibratedTfPublisher(Node):
    def __init__(self):
        super().__init__('calibrated_camera_tf')
        self.declare_parameter(
            'calibration_file', '~/.ros/uv_to_world/eye_to_hand.yaml')
        path = os.path.expanduser(self.get_parameter('calibration_file').value)
        with open(path, encoding='utf-8') as stream:
            calibration = yaml.safe_load(stream)['calibration']
        if not calibration.get('quality_passed', False):
            raise RuntimeError('calibration quality did not pass; refusing to publish TF')
        message = TransformStamped()
        message.header.stamp = self.get_clock().now().to_msg()
        message.header.frame_id = calibration['parent_frame']
        message.child_frame_id = calibration['child_frame']
        translation = calibration['translation']
        quaternion = calibration['quaternion_xyzw']
        message.transform.translation.x = translation[0]
        message.transform.translation.y = translation[1]
        message.transform.translation.z = translation[2]
        message.transform.rotation.x = quaternion[0]
        message.transform.rotation.y = quaternion[1]
        message.transform.rotation.z = quaternion[2]
        message.transform.rotation.w = quaternion[3]
        self._broadcaster = StaticTransformBroadcaster(self)
        self._broadcaster.sendTransform(message)
        self.get_logger().info(
            f'Published calibrated TF {message.header.frame_id} -> '
            f'{message.child_frame_id} from {path}')


def main(args=None):
    rclpy.init(args=args)
    node = CalibratedTfPublisher()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
