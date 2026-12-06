# PiPER Bimanual for LeRobot

[![Software checks](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml)

PiPER 리더 2대와 팔로워 2대를 하나의 LeRobot 장치로 사용합니다.
AgileX 공식 PiPER SDK V3를 사용하는 플러그인이며, 설치 후 `lerobot-teleoperate`,
`lerobot-record`, `lerobot-train`에 장치와 작업 옵션을 직접 지정합니다.

[설치](docs/LINUX_STANDARD_KO.md) · [운용 절차](docs/QUICKSTART_KO.md) · [CLI 옵션](docs/CLI_REFERENCE_KO.md) · [공식 참고자료](docs/REFERENCES_KO.md)

**기준 환경:** Ubuntu 22.04 LTS · Python 3.12 · LeRobot 0.7.0 · PiPER SDK 0.7.0a1 · CAN 1 Mbps × 4

## 1. 설치

Conda가 없으면 [Miniforge 공식 안내](https://github.com/conda-forge/miniforge#install)에 따라
Linux x86_64용을 설치합니다. 설치 시 conda 초기화에 `yes`로 응답한 뒤 새 터미널을 엽니다.
이미 `piper_v3_plugin` 환경이 있으면 `conda create`를 생략합니다.

```bash
conda create -n piper_v3_plugin python=3.12 -y
conda activate piper_v3_plugin

sudo apt update
sudo apt install -y git
cd ~
git clone https://github.com/saybeok/lerobot_robot_piper_bimanual.git
cd ~/lerobot_robot_piper_bimanual
bash scripts/install_linux.sh
```

설치기는 위 환경에 필요한 시스템 도구와 LeRobot·PiPER 패키지를 설치합니다.

로봇 제어 프로그램을 종료하고 장비를 지지한 상태에서 CAN 연결을 지정합니다.

```bash
sudo python3 scripts/setup_can.py
```

USB 위치를 실제 케이블 라벨과 대조해 배정하고, 확인 질문에 `yes`를 입력한 뒤 PC를 재부팅합니다.
같은 PC·같은 USB 연결에서는 반복하지 않습니다. CAN 이름과 1 Mbps 설정이 저장됩니다.

| 연결 | 리더 | 팔로워 |
| --- | --- | --- |
| 왼쪽 | `can_leader1` | `can_follower1` |
| 오른쪽 | `can_leader2` | `can_follower2` |

새 터미널에서는 아래 두 줄로 환경을 활성화합니다. 이후 명령은 이 저장소 폴더에서 실행합니다.

```bash
conda activate piper_v3_plugin
cd ~/lerobot_robot_piper_bimanual
```

## 2. CAN 연결 확인

```bash
ip -br link show type can
ip -details link show type can
```

네 CAN이 `UP`이고 `bitrate 1000000`인지 확인합니다.

## 3. 양팔 텔레오퍼레이션

리더 1·팔로워 1, 리더 2·팔로워 2의 관절 자세와 그리퍼 폭을 맞춥니다.
작업 공간을 비우고 하드웨어 정지 방법을 확인한 뒤 실행합니다.

```bash
lerobot-teleoperate \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --teleop.type=bi_piper_v3_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --fps=30
```

양팔을 한 프로세스에서 실행합니다. 첫 입력을 기다리면 지지한 리더를 각각 조금 움직입니다.
왼쪽과 오른쪽 팔, 그리퍼가 해당 리더를 따르는지 확인합니다.
동작 확인이 끝나면 `Ctrl+C`로 텔레옵 프로그램을 종료합니다.

## 4. 카메라와 양팔 데이터 수집

영상 수집에 사용할 카메라를 검색합니다.

```bash
lerobot-find-cameras opencv
```

검색 결과의 `Id`와 `outputs/captured_images/`의 이미지를 확인합니다.
아래 수집 명령의 `index_or_path`를 해당 `Id`로 바꿉니다. 예제는 카메라 0번, 640 × 480, 30 FPS입니다.
`--robot.cameras`에 카메라 설정을, `--dataset.*`에 저장 위치와 작업 조건을 입력합니다.
텔레옵 프로그램이 종료되어 있는지 확인하고 작업물과 시작 자세를 준비한 뒤 실행합니다.

```bash
lerobot-record \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.command_timeout_action=pause \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --dataset.repo_id=local/bimanual_pick_place \
  --dataset.root=local_data/bimanual_pick_place \
  --dataset.single_task="Pick up the box with both arms and place it in the target area." \
  --dataset.num_episodes=10 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.push_to_hub=false \
  --dataset.no_stamp=true
```

양팔 상태와 목표값 각각 14개, `front` 카메라 영상을 `local_data/bimanual_pick_place`에 함께 저장합니다.
수집 주기는 기본 30 FPS입니다. 자동 업로드는 사용하지 않으며, 장치 연결이 끝나면 바로 수집을 시작합니다.
음성 안내는 기본으로 켜집니다. 종료 시 영상 인코딩과 저장이 끝나 터미널 프롬프트가 돌아올 때까지 기다립니다.

**재정리 시간에도 텔레옵은 계속됩니다.** `n`은 현재 수집 또는 재정리 단계를 끝내고,
`r`은 현재 에피소드를 다시 수집하며, `q`는 수집을 마치고 저장합니다.
추가 수집·새 작업·카메라 변경은 [운용 절차](docs/QUICKSTART_KO.md)를 참고하십시오.

## 5. ACT 학습

수집한 데이터의 위치와 사용할 정책을 지정합니다.

```bash
lerobot-train \
  --dataset.repo_id=local/bimanual_pick_place \
  --dataset.root=local_data/bimanual_pick_place \
  --dataset.video_backend=pyav \
  --policy.type=act \
  --policy.device=cpu \
  --policy.push_to_hub=false \
  --output_dir=outputs/train/bimanual_pick_place_act
```

[CUDA 환경이 준비된 GPU PC](docs/LINUX_STANDARD_KO.md#gpu-학습)에서는 위 명령의
`--policy.device=cpu`를 `--policy.device=cuda`로 바꿉니다.
새 학습의 `--output_dir`에는 아직 존재하지 않는 폴더를 지정합니다.
기본 학습은 100,000단계입니다. 학습 명령은 로봇을 움직이지 않습니다.

`--robot.allow_motion=true`는 실제 동작을 허용합니다. `Ctrl+C`는 프로그램을 종료하며,
이미 전달된 목표 취소·토크 해제·자동 복귀를 수행하지 않습니다.

## 추가 안내

- [운용 절차](docs/QUICKSTART_KO.md): 시작 자세, 수집 키, 추가 수집, 데이터 확인
- [옵션과 추가 기능](docs/ADVANCED_USAGE_KO.md): 카메라 추가, 에피소드 재생, 학습한 정책 실행, 선택적 설정 파일 사용
- [CLI 옵션](docs/CLI_REFERENCE_KO.md): 명령별 도움말, PiPER 전용 옵션, 성능·음성 설정
- [CAN 상세 설정](docs/CAN_SETUP_KO.md) · [수동 설치](docs/MANUAL_INSTALL_KO.md)
- [데이터·장치 API](docs/DATA_AND_API.md) · [개발·검증](CONTRIBUTING.md) · [설치 기록](docs/INSTALLATION_RECORD_KO.md)

## 공식 참고자료

- **AgileX:** [PiPER SDK](https://github.com/agilexrobotics/piper_sdk/tree/0.7.0a1) · [V3 API](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/V3/INTERFACE_V3.MD) · [공식 예제](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/README.MD)
- **Hugging Face:** [LeRobot](https://github.com/huggingface/lerobot/tree/v0.7.0) · [카메라](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/cameras.mdx) · [모방학습](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/il_robots.mdx)
- [버전별 공식 문서 전체](docs/REFERENCES_KO.md)

저장소 이름은 `lerobot_robot_piper_bimanual`, Python 패키지는 `lerobot_robot_piper_v3`입니다.
ROS 2는 필요하지 않습니다. Apache-2.0. 각 의존성의 라이선스는 해당 프로젝트를 따릅니다.
