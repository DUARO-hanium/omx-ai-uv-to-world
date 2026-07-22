from math import sqrt


def normalize(vector):
    length = sqrt(sum(value * value for value in vector))
    if length < 1.0e-12:
        raise ValueError('cannot normalize a zero vector')
    return tuple(value / length for value in vector)


def rotate_by_quaternion(vector, quaternion):
    """Rotate a 3-vector by an (x, y, z, w) quaternion."""
    x, y, z, w = quaternion
    norm = sqrt(x * x + y * y + z * z + w * w)
    if norm < 1.0e-12:
        raise ValueError('invalid zero quaternion')
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    vx, vy, vz = vector
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def ray_plane_intersection(origin, direction, normal, offset):
    """Intersect origin+t*direction with normal dot point + offset = 0."""
    normal = normalize(normal)
    denominator = sum(a * b for a, b in zip(normal, direction))
    if abs(denominator) < 1.0e-9:
        raise ValueError('camera ray is parallel to the configured plane')
    distance = -(sum(a * b for a, b in zip(normal, origin)) + offset)
    distance /= denominator
    if distance < 0.0:
        raise ValueError('plane intersection lies behind the camera')
    return tuple(o + distance * d for o, d in zip(origin, direction))
