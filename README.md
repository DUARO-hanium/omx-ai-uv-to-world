# OMX-AI RGB 픽셀을 로봇 기준 3D 좌표로 변환하기

이 문서는 Ubuntu 24.04 WSL2, ROS 2 Jazzy, ROBOTIS OMX-AI와 노트북 USB RGB
카메라를 연결하여 이미지의 한 픽셀 `(u, v)`를 OMX-AI의 `base_link` 기준 3D
좌표 `(x, y, z)`로 변환하는 전체 절차를 설명한다.

처음 구성하는 사용자는 **1번부터 순서대로** 진행하면 된다. 명령 앞에
`[Windows]`가 붙으면 Windows PowerShell에서, `[WSL]`이 붙으면 Ubuntu WSL
터미널에서 실행한다.

> **중요한 수학적 제약**
>
> RGB 이미지 한 장과 픽셀 하나만으로는 깊이를 알 수 없다. 하나의 픽셀은
> 카메라에서 뻗는 3D 직선 하나를 정의할 뿐이다. 이 패키지는 그 직선과
> `base_link` 좌표계에 정의된 작업 평면(바닥 또는 테이블)의 교점을 구한다.
> 높이가 제각각인 물체 표면을 구하려면 RGB-D 카메라, 스테레오 카메라,
> 물체 형상 또는 다중 시점 추정이 추가로 필요하다.

## 0. 최종 구성과 데이터 흐름

```text
USB RGB camera
  ├─ /camera/image_raw
  └─ /camera/camera_info ── image_proc ── /camera/image_rect
                                             │
외부 검출기/사용자 ── /uv_point (u,v) ───────┤
                                             ▼
                                      uv_to_world_node
                                             │
OMX TF: base_link ← camera optical frame ────┤
작업 평면: z=상판 높이 ───────────────────────┤
                                             ▼
                                  /world_point (x,y,z)
                                  frame_id: base_link
```

필요한 정보는 세 가지다.

1. 카메라 내부 파라미터: 초점거리, 주점, 왜곡 계수 (`CameraInfo`)
2. 외부 파라미터: `base_link`에서 카메라까지의 위치와 자세 (TF2)
3. 점이 놓인 평면: 예를 들어 `base_link` 기준 `z=0.20 m`인 테이블

## 1. 현재 환경과 준비물

### 하드웨어

- ROBOTIS OMX-AI Follower 로봇과 전원
- OMX 통신용 U2D2/USB 장치
- UVC 호환 USB RGB 카메라
- 카메라를 움직이지 않게 고정할 브래킷 또는 삼각대
- 내부 파라미터 보정용 체커보드
- 카메라와 OMX base 사이를 측정할 줄자 또는 외부 파라미터 보정 도구

카메라는 변환을 수행하는 동안 OMX base에 대해 움직이면 안 된다. 카메라를
움직였다면 외부 파라미터를 다시 설정해야 한다.

### 소프트웨어 확인

```bash
# [WSL]
lsb_release -a
echo "$ROS_DISTRO"                 # jazzy
uname -a                           # microsoft-standard-WSL2
```

이 저장소를 작성한 시점의 머신에는 ROS 2 Jazzy가 설치되어 있지만
`v4l2_camera`, `camera_calibration`, `image_proc`와 OMX 패키지는 아직 ROS
패키지 목록에서 확인되지 않았다. 다음 절차에서 설치하거나 ROBOTIS 공식
Docker/워크스페이스를 사용해야 한다.

## 2. WSL2에 USB 장치 연결

WSL에서는 Windows가 소유한 USB 카메라와 OMX USB 장치가 자동으로
`/dev/video*`, `/dev/ttyUSB*`에 나타나지 않을 수 있다. Microsoft 공식 방식인
`usbipd-win`으로 필요한 장치를 WSL에 전달한다.

### 2.1 usbipd-win 설치

관리자 PowerShell에서 실행한다.

```powershell
# [Windows 관리자 PowerShell]
winget install --interactive --exact dorssel.usbipd-win
wsl --update
```

설치 후 WSL 터미널 하나를 열어 둔 상태에서 장치를 나열한다.

```powershell
# [Windows 관리자 PowerShell]
usbipd list
```

출력에서 RGB 카메라와 OMX/U2D2의 `BUSID`를 찾는다. 아래 `4-4`, `4-5`는
예시이므로 실제 값으로 바꾼다.

```powershell
# 최초 한 번, 관리자 권한 필요
usbipd bind --busid 4-4
usbipd bind --busid 4-5

# attach는 일반 PowerShell에서도 가능
usbipd attach --wsl --busid 4-4
usbipd attach --wsl --busid 4-5
```

장치가 WSL에 연결된 동안에는 Windows 애플리케이션에서 동시에 사용할 수
없다. USB를 뽑거나 PC를 재부팅한 뒤에는 `attach`를 다시 해야 할 수 있다.

### 2.2 Ubuntu에서 확인

```bash
# [WSL]
sudo apt update
sudo apt install -y usbutils v4l-utils

lsusb
v4l2-ctl --list-devices
ls -l /dev/video* /dev/ttyUSB* 2>/dev/null
```

카메라가 `/dev/video0`이 아닐 수도 있다. 실제 장치 번호는 이후 모든 명령에
동일하게 사용한다.

권한 오류가 발생하면 현재 사용자가 `video` 및 `dialout` 그룹에 있는지
확인한다.

```bash
sudo usermod -aG video,dialout "$USER"
```

적용하려면 모든 WSL 터미널을 닫고 PowerShell에서 `wsl --shutdown` 후 다시
접속한다. 무조건 `chmod 777`로 장치 권한을 푸는 방법은 사용하지 않는다.

## 3. ROS 2 카메라 도구 설치

```bash
# [WSL]
source /opt/ros/jazzy/setup.bash
sudo apt update
sudo apt install -y \
  ros-jazzy-v4l2-camera \
  ros-jazzy-camera-calibration \
  ros-jazzy-image-proc \
  ros-jazzy-image-view \
  ros-jazzy-tf2-tools
```

카메라 제조사가 ROS 2 전용 드라이버를 제공한다면 `v4l2_camera` 대신 해당
드라이버를 사용해도 된다. 중요한 것은 아래 두 토픽이 같은 카메라와 해상도를
나타내야 한다는 점이다.

```text
/camera/image_raw
/camera/camera_info
```

## 4. USB RGB 카메라 실행

지원 해상도와 포맷을 먼저 확인한다.

```bash
v4l2-ctl --device=/dev/video0 --list-formats-ext
```

터미널 A에서 카메라 드라이버를 실행한다. 장치, 해상도, 프레임률은 실제
카메라가 지원하는 값으로 바꾼다.

```bash
# [WSL 터미널 A]
source /opt/ros/jazzy/setup.bash

ros2 run v4l2_camera v4l2_camera_node --ros-args \
  -r __ns:=/camera \
  -p video_device:=/dev/video0 \
  -p image_size:="[640,480]" \
  -p time_per_frame:="[1,30]" \
  -p camera_frame_id:=camera_optical_frame
```

드라이버 버전에 따라 파라미터 이름이 다르면 다음 명령으로 현재 지원 목록을
확인한다.

```bash
ros2 param list /camera/v4l2_camera
ros2 param describe /camera/v4l2_camera video_device
```

토픽과 실제 영상을 확인한다.

```bash
ros2 topic list | grep camera
ros2 topic hz /camera/image_raw
ros2 run image_view image_view --ros-args -r image:=/camera/image_raw
```

WSLg 창이 뜨지 않으면 `echo $DISPLAY`와 WSLg 설치 상태를 확인하거나 RViz,
Foxglove 또는 `ros2 topic hz`로 먼저 데이터 수신 여부를 점검한다.

## 5. 카메라 내부 파라미터 보정

카메라 렌즈 왜곡을 제거하고 정확한 3D 광선을 얻으려면 사용하는 **동일한
해상도**로 카메라를 보정해야 한다. 해상도를 바꾸면 다시 보정하는 것이 안전하다.

체커보드의 내부 코너 수와 한 칸의 실제 길이를 잰다. 예를 들어 가로 9칸,
세로 7칸 보드는 내부 코너가 `8x6`이며 한 칸이 25 mm라면 `0.025 m`이다.

카메라 노드를 실행한 상태에서:

```bash
# [WSL 터미널 B]
source /opt/ros/jazzy/setup.bash

ros2 run camera_calibration cameracalibrator \
  --size 8x6 \
  --square 0.025 \
  image:=/camera/image_raw \
  camera:=/camera \
  --no-service-check
```

체커보드를 화면의 중앙뿐 아니라 좌·우·상·하, 가까운 곳과 먼 곳, 여러 기울기로
천천히 이동한다. GUI의 조건이 충분히 채워지면 `CALIBRATE`, 결과 확인 후
`SAVE`를 누른다.

드라이버가 `SetCameraInfo` 서비스를 제공하면 `COMMIT`으로 저장할 수 있다.
그렇지 않다면 생성된 YAML의 경로를 카메라 드라이버의 `camera_info_url`
파라미터에 지정한다. 정확한 파라미터는 다음으로 확인한다.

```bash
ros2 param list /camera/v4l2_camera | grep camera
```

보정 성공 여부:

```bash
ros2 topic echo /camera/camera_info --once
```

다음을 확인한다.

- `header.frame_id`가 비어 있지 않다.
- `width`, `height`가 실제 영상과 같다.
- `k[0]`과 `k[4]`가 0이 아니다.
- `d`, `k`, `r`, `p` 행렬이 보정 결과로 채워져 있다.

이 패키지는 `K[0] == 0`인 미보정 `CameraInfo`를 거부한다.

## 6. 왜곡 보정 영상 생성

입력 UV는 raw 영상이 아니라 해당 `CameraInfo`로 생성한 rectified 영상의
픽셀이어야 한다.

```bash
# [WSL 터미널 C]
source /opt/ros/jazzy/setup.bash
ros2 launch image_proc image_proc.launch.py namespace:=camera
```

설치된 `image_proc` 버전의 출력 이름을 확인한다.

```bash
ros2 topic list | grep -E 'image_rect|camera_info'
ros2 topic hz /camera/image_rect
```

검출기나 마우스 클릭 노드는 이 `/camera/image_rect`의 `(u,v)`를 보내야 한다.
raw 영상에서 얻은 UV와 rectified `CameraInfo`를 섞으면 특히 화면 가장자리에서
오차가 커진다.

## 7. OMX-AI 실행과 기준 프레임 확인

ROBOTIS 공식 ROS 2 운용 문서의 Follower bringup 명령은 다음과 같다.

```bash
# ROBOTIS 공식 Docker/ROS 환경 내부
ros2 launch open_manipulator_bringup omx_f.launch.py
```

Leader-Follower teleoperation 전체를 사용할 때의 공식 명령은 다음과 같다.

```bash
ros2 launch open_manipulator_bringup omx_ai.launch.py
```

이 변환 패키지만 사용할 때는 TF와 joint state를 제공하는 Follower bringup이면
충분하다. OMX 설치·U2D2 설정·Docker 실행은 사용하는 ROBOTIS 배포판 버전에
맞춰 공식 Setup Guide를 먼저 완료한다.

bringup 후 새 터미널에서 확인한다.

```bash
source /opt/ros/jazzy/setup.bash
# OMX가 별도 workspace라면 그 setup도 source한다.

ros2 topic echo /joint_states --once
ros2 node list
ros2 run tf2_tools view_frames
```

`view_frames`는 현재 디렉터리에 `frames.pdf`를 만든다. PDF에서 로봇의 기준
프레임을 확인한다. 본 패키지는 기본값으로 `base_link`를 사용하지만 실제 OMX
URDF가 다른 이름을 사용하면 `config/uv_to_world.yaml`의 `target_frame`을
그 이름으로 바꾼다.

## 8. ChArUco eye-to-hand 외부 보정

정밀 작업의 기본 경로다. 줄자나 각도계로 `x,y,z,roll,pitch,yaw`를 입력하지
않는다. 외부 고정 카메라가 gripper에 단단히 고정된 ChArUco 보드를 여러 자세에서
관측하고, 다음 두 변환을 같은 이미지 timestamp에서 자동 수집한다.

```text
TF2:     base_link → tool_frame
영상 PnP: camera_optical_frame → charuco_board
```

여러 상대운동의 `AX=XB`를 풀어 `base_link → camera_optical_frame`을 계산한다.
보드가 tool에 정확히 어디에 달렸는지는 미리 측정하지 않아도 된다. 단, 보정 중
보드가 tool에 대해 조금이라도 움직이면 모든 샘플을 다시 수집해야 한다.

### 8.1 ChArUco 보드 생성 및 장착

```bash
source /opt/ros/jazzy/setup.bash
source ~/jazzy_ws/install/setup.bash
cd ~/jazzy_ws
ros2 run uv_to_world generate_charuco_board --output charuco_7x5.png
```

생성 보드 사양은 다음과 같다.

- `7 × 5` squares
- square `25 mm`
- marker `18 mm`
- dictionary `DICT_5X5_100`
- 실제 인쇄 크기 `175 × 125 mm`

인쇄할 때 반드시 `100%` 또는 `Actual size`를 선택하고 `Fit to page`를 끈다.
인쇄 후 서로 떨어진 여러 square를 캘리퍼스로 재어 실제 한 변이 25.0 mm인지
확인한다. 종이를 평평한 알루미늄 복합판, 아크릴 또는 두꺼운 보드에 붙이고 OMX
gripper/tool에 강하게 고정한다. 휘어진 종이나 손으로 들고 있는 보드는 사용하지
않는다.

다른 치수로 출력했다면 `config/handeye_calibration.yaml`의 `squares_x`,
`squares_y`, `square_length`, `marker_length`, `dictionary`를 실제 보드와 정확히
일치시켜야 한다.

### 8.2 실제 OMX tool frame 설정

TF 트리에서 보드를 운반하는 마지막 고정 링크를 확인한다.

```bash
ros2 run tf2_tools view_frames
ros2 topic echo /tf_static --once
```

`config/handeye_calibration.yaml`에서 다음을 실제 OMX 프레임명으로 바꾼다.

```yaml
base_frame: base_link
tool_frame: end_effector_link  # 반드시 실제 OMX 링크명으로 변경/확인
camera_frame: camera_optical_frame
```

확인:

```bash
ros2 run tf2_ros tf2_echo base_link end_effector_link
```

로봇을 움직였을 때 이 TF가 관절 상태에 맞춰 변해야 한다.

### 8.3 보정 노드 실행

카메라 내부 보정, 카메라 드라이버, OMX bringup을 모두 실행한 상태에서:

```bash
source /opt/ros/jazzy/setup.bash
source ~/jazzy_ws/install/setup.bash
ros2 launch uv_to_world handeye_calibration.launch.py
```

기본 입력은 `/camera/image_raw`이다. PnP가 `CameraInfo`의 왜곡 계수를 직접
사용하므로 raw 영상이 맞다. UV→3D 실행 단계에서는 rectified 영상을 사용한다.

### 8.4 샘플 수집

보드가 카메라에 선명하게 보이는 자세로 OMX를 이동하고 완전히 정지시킨다.
각 자세에서 다음을 한 번 실행한다.

```bash
ros2 service call /handeye_calibrator/capture std_srvs/srv/Trigger '{}'
```

성공 예:

```text
success=True
message='Sample 1 captured; 20 corners, 0.31px reprojection error'
```

최소 15개, 권장 20~30개 자세를 수집한다. 좋은 자세 집합은 다음을 만족한다.

- 화면 중앙과 네 방향에 보드가 나타남
- 카메라와 가까운 자세 및 먼 자세가 섞임
- tool의 roll, pitch, yaw가 모두 다양함
- 보드 정면 자세만 반복하지 않음
- 각 자세에서 로봇 진동과 모션이 완전히 멈춤
- 보드 전체 또는 많은 ChArUco corner가 선명하게 검출됨

노드는 재투영 오차가 1 px보다 크거나 직전 자세와 너무 비슷하거나 이미지/TF가
오래됐으면 샘플을 거부한다. 같은 자세에서 횟수만 늘리는 것은 정확도에 도움이
되지 않는다.

잘못 수집했으면 전체 초기화한다.

```bash
ros2 service call /handeye_calibrator/reset std_srvs/srv/Trigger '{}'
```

### 8.5 계산과 자동 품질 판정

```bash
ros2 service call /handeye_calibrator/solve std_srvs/srv/Trigger '{}'
```

결과는 기본적으로 다음 파일에 저장된다.

```text
~/.ros/uv_to_world/eye_to_hand.yaml
```

기본 PASS 기준:

- 고정된 tool-to-board 변환의 translation RMS ≤ `5 mm`
- rotation RMS ≤ `1 degree`
- 최소 15개 유효 샘플
- 모든 translation 축과 충분한 rotation 다양성이 수학적으로 관측 가능함

`quality=FAIL`이면 결과를 사용하지 않는다. 카메라 초점/노출, 보드 평탄도와
고정 상태, 카메라 내부 보정, timestamp TF, 자세 다양성을 고친 뒤 reset하고
다시 수집한다. 5 mm/1°는 자동 거부를 위한 상한이며, 실제 정밀 pick에서는
별도 검증점 기준으로 더 엄격하게 판단한다.

### 8.6 보정 결과 TF 발행

PASS 결과만 다음 launch가 발행한다.

```bash
ros2 launch uv_to_world calibrated_camera_tf.launch.py
ros2 run tf2_ros tf2_echo base_link camera_optical_frame
```

품질 판정이 FAIL인 YAML은 publisher가 의도적으로 거부한다. 카메라나 카메라
브래킷, OMX base 위치가 움직였거나 카메라 해상도/초점 설정이 달라지면 보정을
다시 수행한다.

`camera_to_omx_base.launch.py`의 수동 6-DoF 입력은 빠른 배선 시험을 위한
fallback으로만 남겨 두었다. 정밀 결과에는 사용하지 않는다. 수동 TF와 보정 TF를
동시에 실행하면 안 된다.

## 9. 작업 평면 설정

설정 파일:

```text
~/jazzy_ws/src/uv_to_world/config/uv_to_world.yaml
```

평면식은 `target_frame`에서 다음과 같다.

```text
normal.x * x + normal.y * y + normal.z * z + offset = 0
```

예시:

```yaml
# base_link의 z=0 평면
plane_normal: [0.0, 0.0, 1.0]
plane_offset: 0.0

# 또는 base_link보다 0.20 m 높은 수평 테이블
plane_normal: [0.0, 0.0, 1.0]
plane_offset: -0.20
```

테이블 높이는 상판 표면까지 측정한다. 물체 윗면 좌표가 필요하다면 물체 높이를
반영한 평면을 사용하거나 깊이 센서를 사용한다.

## 10. 패키지 빌드

```bash
# [WSL]
cd ~/jazzy_ws
source /opt/ros/jazzy/setup.bash

rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install --packages-select uv_to_world
source install/setup.bash

ros2 pkg prefix uv_to_world
```

마지막 출력은 다음과 비슷해야 한다.

```text
/home/hero/jazzy_ws/install/uv_to_world
```

새 터미널마다 다음 두 줄을 실행한다.

```bash
source /opt/ros/jazzy/setup.bash
source ~/jazzy_ws/install/setup.bash
```

ROS 2 바이너리 패키지와 Conda Python이 충돌할 수 있으므로 ROS 노드는 기본
시스템 Python 환경에서 실행하는 것을 권장한다.

## 11. 전체 시스템 실행 순서

아래 순서를 지키면 문제 발생 위치를 쉽게 찾을 수 있다.

### 터미널 A: OMX-AI Follower

```bash
ros2 launch open_manipulator_bringup omx_f.launch.py
```

### 터미널 B: RGB 카메라

```bash
ros2 run v4l2_camera v4l2_camera_node --ros-args \
  -r __ns:=/camera \
  -p video_device:=/dev/video0 \
  -p image_size:="[640,480]" \
  -p camera_frame_id:=camera_optical_frame
```

보정 YAML을 사용하는 드라이버라면 여기에 `camera_info_url`도 지정한다.

### 터미널 C: rectified 영상

```bash
ros2 launch image_proc image_proc.launch.py namespace:=camera
```

### 터미널 D: 보정된 base-to-camera TF

```bash
ros2 launch uv_to_world calibrated_camera_tf.launch.py
```

이 명령 전에 8절의 ChArUco eye-to-hand 보정을 한 번 완료해야 한다.

### 터미널 E: UV→3D 변환 노드

```bash
ros2 launch uv_to_world uv_to_world.launch.py
```

노드가 다음 메시지를 출력하면 준비된 것이다.

```text
Waiting for calibrated CameraInfo and UV points
```

## 12. UV 입력 및 결과 확인

먼저 `CameraInfo`의 실제 optical frame을 가져온다.

```bash
ros2 topic echo /camera/camera_info --once | grep frame_id
```

640×480 rectified 영상의 중앙 픽셀 `(320,240)`을 보내는 예시:

```bash
ros2 topic pub --once /uv_point geometry_msgs/msg/PointStamped \
  "{header: {frame_id: camera_optical_frame},
    point: {x: 320.0, y: 240.0, z: 0.0}}"
```

`camera_optical_frame`을 위에서 확인한 실제 값으로 바꾼다. 입력 메시지 의미는
다음과 같다.

- `point.x`: `u`, 영상의 가로 픽셀
- `point.y`: `v`, 영상의 세로 픽셀
- `point.z`: 사용하지 않음
- `header.frame_id`: UV가 속한 카메라 optical frame
- `header.stamp`: 실제 검출기에서는 해당 이미지의 timestamp를 그대로 복사

결과 확인:

```bash
ros2 topic echo /world_point
```

정상 예시:

```yaml
header:
  frame_id: base_link
point:
  x: 0.31
  y: -0.04
  z: 0.20
```

CLI 예시는 timestamp가 0이므로 최신 TF를 사용한다. 실제 영상 검출 노드는
UV 메시지의 `header`에 원본 rectified 이미지의 timestamp와 frame을 넣어야
로봇이나 카메라가 움직이는 상황에서도 올바른 시점의 TF를 사용한다.

## 13. 정확도 검증

알려진 위치에 표식을 놓고 최소 5개 지점에서 검증한다.

1. 테이블 위에 좌표를 잴 수 있는 표식을 놓는다.
2. rectified 영상에서 표식 중심의 UV를 입력한다.
3. `/world_point`의 `(x,y,z)`를 기록한다.
4. OMX base에서 직접 측정한 위치와 비교한다.
5. 화면 중앙뿐 아니라 네 모서리 부근에서도 반복한다.

오차 원인의 일반적인 우선순위:

1. `base_link → camera_link` 외부 파라미터 오차
2. 잘못된 테이블 높이 또는 기울어진 테이블
3. raw 영상 UV와 rectified `CameraInfo` 혼용
4. 카메라 보정 품질 또는 해상도 불일치
5. 잘못된 optical frame 이름
6. 움직이는 시스템에서 timestamp를 0으로 전송

픽셀 중앙에서는 맞지만 가장자리에서 틀리면 내부 보정/왜곡 문제일 가능성이
높다. 모든 지점이 같은 방향으로 밀리면 외부 파라미터 문제일 가능성이 높다.

## 14. 테스트

```bash
cd ~/jazzy_ws
source /opt/ros/jazzy/setup.bash
source install/setup.bash

colcon test --packages-select uv_to_world --event-handlers console_direct+
colcon test-result --verbose
```

현재 구현은 광선-평면 교차, quaternion 회전, 카메라 뒤쪽 교점 거부 테스트를
포함하며 총 3개 테스트가 통과한다.

## 15. 문제 해결

### `/dev/video0`이 없다

- Windows에서 `usbipd list`로 카메라 상태를 확인한다.
- `usbipd attach --wsl --busid <BUSID>`를 다시 실행한다.
- WSL에서 `lsusb`, `v4l2-ctl --list-devices`를 확인한다.
- Windows 카메라 앱이 장치를 점유하고 있지 않은지 확인한다.

### `CameraInfo is uncalibrated`

- `/camera/camera_info`의 `K[0]`이 0인지 확인한다.
- 현재 해상도로 카메라를 다시 보정한다.
- 카메라 드라이버에 calibration YAML이 로드됐는지 확인한다.

### `No CameraInfo received yet`

```bash
ros2 topic list | grep camera_info
ros2 topic info /camera/camera_info -v
```

실제 토픽명이 다르면 `uv_to_world.yaml`의 `camera_info_topic`을 수정한다.

### TF lookup 오류

```bash
ros2 run tf2_ros tf2_echo base_link camera_optical_frame
ros2 run tf2_tools view_frames
```

`base_link → camera_link → camera_optical_frame`가 하나의 TF 트리로 연결돼야
한다. 프레임명 앞에 `/`를 붙이지 않는다.

### `camera ray is parallel to the configured plane`

카메라 광선이 평면과 거의 평행하다. 카메라 각도나 입력 UV, 평면 normal을
확인한다.

### `plane intersection lies behind the camera`

카메라 방향, static TF 회전, 평면 높이 중 하나가 잘못됐을 가능성이 높다.

### UV가 영상 밖이라는 경고

입력 UV가 `0 ≤ u < width`, `0 ≤ v < height` 범위인지 확인한다. 검출 영상과
`CameraInfo`의 해상도가 같은지도 확인한다.

### WSL과 Docker에서 ROS 토픽이 서로 보이지 않는다

- 두 환경의 `ROS_DOMAIN_ID`를 동일하게 설정한다.
- Docker 실행 시 사용하는 네트워크 모드를 ROBOTIS 공식 가이드와 맞춘다.
- `ROS_AUTOMATIC_DISCOVERY_RANGE`, 방화벽, DDS 설정을 확인한다.
- 가능하면 OMX bringup과 이 패키지를 같은 ROS/Docker 환경에서 실행한다.

```bash
echo "$ROS_DOMAIN_ID"
echo "$ROS_AUTOMATIC_DISCOVERY_RANGE"
```

## 16. 설정 및 인터페이스 요약

설정 파일 `config/uv_to_world.yaml`:

| 파라미터 | 기본값 | 설명 |
|---|---|---|
| `target_frame` | `base_link` | 출력 3D 좌표계 |
| `camera_info_topic` | `/camera/camera_info` | 카메라 보정 정보 |
| `uv_topic` | `/uv_point` | 입력 UV 토픽 |
| `output_topic` | `/world_point` | 출력 XYZ 토픽 |
| `plane_normal` | `[0,0,1]` | target frame에서 평면 법선 |
| `plane_offset` | `0.0` | 평면식의 offset |

외부 보정 설정 `config/handeye_calibration.yaml`:

| 파라미터 | 기본값 | 설명 |
|---|---|---|
| `base_frame` | `base_link` | OMX 기준 프레임 |
| `tool_frame` | `end_effector_link` | 보드를 고정한 실제 OMX 링크 |
| `camera_frame` | `camera_optical_frame` | 보정 결과의 camera child frame |
| `minimum_samples` | `15` | solve에 필요한 최소 자세 수 |
| `max_reprojection_error_px` | `1.0` | 개별 ChArUco PnP 허용 오차 |
| `max_translation_rms_m` | `0.005` | 최종 translation RMS PASS 상한 |
| `max_rotation_rms_deg` | `1.0` | 최종 rotation RMS PASS 상한 |

ROS 인터페이스:

| 방향 | 토픽 | 타입 |
|---|---|---|
| 구독 | `/camera/camera_info` | `sensor_msgs/msg/CameraInfo` |
| 구독 | `/uv_point` | `geometry_msgs/msg/PointStamped` |
| 발행 | `/world_point` | `geometry_msgs/msg/PointStamped` |
| 서비스 | `/handeye_calibrator/capture` | `std_srvs/srv/Trigger` |
| 서비스 | `/handeye_calibrator/solve` | `std_srvs/srv/Trigger` |
| 서비스 | `/handeye_calibrator/reset` | `std_srvs/srv/Trigger` |

## 17. 공식 참고자료

- [ROBOTIS OMX ROS 2 Operation Guide](https://ai.robotis.com/omx/operation_omx.html)
- [ROBOTIS OMX Setup Guide](https://ai.robotis.com/omx/setup_guide_omx.html)
- [ROBOTIS OpenMANIPULATOR ROS 2 저장소](https://github.com/ROBOTIS-GIT/open_manipulator)
- [Microsoft: WSL에 USB 장치 연결](https://learn.microsoft.com/windows/wsl/connect-usb)
- [ROS 2 Jazzy CameraInfo 메시지](https://docs.ros.org/en/jazzy/p/sensor_msgs/msg/CameraInfo.html)
- [ROS 2 Jazzy image_geometry](https://docs.ros.org/en/jazzy/p/image_geometry/generated/index.html)
- [ROS 2 Jazzy image_proc 노드](https://docs.ros.org/en/jazzy/p/image_proc/doc/components.html)
- [ROS 2 단안 카메라 보정 튜토리얼](https://docs.ros.org/en/kilted/p/camera_calibration/doc/tutorial_mono.html)
- [ROS 2 Jazzy TF2 Python listener](https://docs.ros.org/en/jazzy/Tutorials/Intermediate/Tf2/Writing-A-Tf2-Listener-Py.html)
- [ROS 2 Jazzy tf2_ros Buffer API](https://docs.ros.org/en/jazzy/p/tf2_ros_py/tf2_ros.buffer.html)
- [MoveIt Hand-Eye Calibration](https://moveit.github.io/moveit_tutorials/doc/hand_eye_calibration/hand_eye_calibration_tutorial.html)
- [OpenCV ChArUco Detection and Pose](https://docs.opencv.org/master/df/d4a/tutorial_charuco_detection.html)
- [OpenCV Hand-Eye Calibration API](https://docs.opencv.org/master/d9/d0c/group__calib3d.html)

## 18. 관련 소스 파일

```text
uv_to_world/
├── config/handeye_calibration.yaml
├── config/uv_to_world.yaml
├── launch/calibrated_camera_tf.launch.py
├── launch/handeye_calibration.launch.py
├── launch/camera_to_omx_base.launch.py
├── launch/uv_to_world.launch.py
├── test/test_calibration_math.py
├── test/test_geometry.py
└── uv_to_world/
    ├── calibrated_tf_node.py
    ├── calibration_math.py
    ├── generate_board.py
    ├── geometry.py
    ├── handeye_node.py
    └── node.py
```

변환 핵심은 `image_geometry.PinholeCameraModel.projectPixelTo3dRay()`로
카메라 광선을 만든 뒤, TF2로 `target_frame`에 회전시키고 설정된 평면과의
교점을 계산하는 것이다.
