import rclpy
from geometry_msgs.msg import PointStamped
from image_geometry import PinholeCameraModel
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo
from tf2_ros import Buffer, TransformException, TransformListener

from .geometry import ray_plane_intersection, rotate_by_quaternion


class UvToWorldNode(Node):
    def __init__(self):
        super().__init__('uv_to_world')
        self.declare_parameter('target_frame', 'base_link')
        self.declare_parameter('camera_info_topic', '/camera/camera_info')
        self.declare_parameter('uv_topic', '/uv_point')
        self.declare_parameter('output_topic', '/world_point')
        self.declare_parameter('plane_normal', [0.0, 0.0, 1.0])
        self.declare_parameter('plane_offset', 0.0)

        self._model = PinholeCameraModel()
        self._camera_frame = None
        self._image_width = 0
        self._image_height = 0
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self)
        qos = rclpy.qos.qos_profile_sensor_data
        self.create_subscription(
            CameraInfo,
            self.get_parameter('camera_info_topic').value,
            self._on_camera_info,
            qos,
        )
        self.create_subscription(
            PointStamped,
            self.get_parameter('uv_topic').value,
            self._on_uv,
            10,
        )
        self._publisher = self.create_publisher(
            PointStamped, self.get_parameter('output_topic').value, 10)
        self.get_logger().info('Waiting for calibrated CameraInfo and UV points')

    def _on_camera_info(self, message):
        if message.k[0] == 0.0:
            self.get_logger().error(
                'CameraInfo is uncalibrated (K[0] is zero)',
                throttle_duration_sec=5.0,
            )
            return
        self._model.fromCameraInfo(message)
        self._camera_frame = message.header.frame_id
        self._image_width = message.width
        self._image_height = message.height

    def _on_uv(self, message):
        if self._camera_frame is None:
            self.get_logger().warning('No CameraInfo received yet', throttle_duration_sec=2.0)
            return
        u, v = message.point.x, message.point.y
        if not (0.0 <= u < self._image_width and 0.0 <= v < self._image_height):
            self.get_logger().warning(
                f'UV ({u:.1f}, {v:.1f}) is outside '
                f'{self._image_width}x{self._image_height}')
            return
        camera_frame = message.header.frame_id or self._camera_frame
        stamp = Time.from_msg(message.header.stamp)
        if stamp.nanoseconds == 0:
            stamp = Time()
        target_frame = self.get_parameter('target_frame').value
        try:
            transform = self._tf_buffer.lookup_transform(target_frame, camera_frame, stamp)
            ray_camera = self._model.projectPixelTo3dRay((u, v))
            q = transform.transform.rotation
            ray_world = rotate_by_quaternion(ray_camera, (q.x, q.y, q.z, q.w))
            t = transform.transform.translation
            origin = (t.x, t.y, t.z)
            point = ray_plane_intersection(
                origin,
                ray_world,
                self.get_parameter('plane_normal').value,
                self.get_parameter('plane_offset').value,
            )
        except (TransformException, ValueError) as error:
            self.get_logger().warning(str(error), throttle_duration_sec=1.0)
            return

        output = PointStamped()
        output.header.stamp = message.header.stamp
        output.header.frame_id = target_frame
        output.point.x, output.point.y, output.point.z = point
        self._publisher.publish(output)


def main(args=None):
    rclpy.init(args=args)
    node = UvToWorldNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
