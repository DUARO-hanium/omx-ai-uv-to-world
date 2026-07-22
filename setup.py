from glob import glob
from setuptools import find_packages, setup

package_name = 'uv_to_world'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml', 'README.md']),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    tests_require=['pytest'],
    zip_safe=True,
    maintainer='hero',
    maintainer_email='hero@example.com',
    description='Back-project RGB pixels onto a known plane in the world frame.',
    license='Apache-2.0',
    entry_points={'console_scripts': [
        'uv_to_world_node = uv_to_world.node:main',
        'handeye_calibrator = uv_to_world.handeye_node:main',
        'calibrated_tf_publisher = uv_to_world.calibrated_tf_node:main',
        'generate_charuco_board = uv_to_world.generate_board:main',
    ]},
)
