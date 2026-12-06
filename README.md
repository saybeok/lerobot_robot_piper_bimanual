# PiPER Bimanual for LeRobot

[![Software checks](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml)

**PiPER 리더 2대·팔로워 2대를 기본 LeRobot 명령으로 사용합니다.**
`lerobot-teleoperate`로 양팔을 조작하고, `lerobot-record`로 카메라와 양팔 데이터를 함께 수집하고,
`lerobot-train`으로 학습합니다. AgileX 공식 PiPER SDK V3를 사용하는 LeRobot 장치 플러그인입니다.

[설치](docs/LINUX_STANDARD_KO.md) · [사용법](docs/QUICKSTART_KO.md) · [공식 참고자료](docs/REFERENCES_KO.md)

**기준 환경:** Ubuntu 22.04 LTS · Python 3.12 · LeRobot 0.7.0 · PiPER SDK 0.7.0a1 · CAN 1 Mbps × 4

## 1. 처음 한 번 설치

```bash
sudo apt update
sudo apt install -y git
cd ~
git clone https://github.com/saybeok/lerobot_robot_piper_bimanual.git
cd lerobot_robot_piper_bimanual
bash scripts/install_linux.sh
source .piper/activate.sh
```

로봇 제어 프로그램을 종료하고 장비를 지지한 상태에서 CAN 연결을 지정합니다.

```bash
sudo python3 scripts/setup_can.py
```

표시된 USB 어댑터를 실제 케이블 라벨과 대조해 배정한 뒤 PC를 재부팅합니다.
같은 PC·같은 USB 연결에서는 반복하지 않습니다. 이 단계는 CAN 이름과 1 Mbps 설정을 저장합니다.

| 연결 | 리더 | 팔로워 |
| --- | --- | --- |
| 왼쪽 | `can_leader1` | `can_follower1` |
| 오른쪽 | `can_leader2` | `can_follower2` |

## 2. 장비 설정 확인

```bash
cd ~/lerobot_robot_piper_bimanual
source .piper/activate.sh
ip -br link show type can
lerobot-find-cameras opencv
```

네 CAN이 `UP`인지 확인하고, 카메라 번호를 `configs/record.json`의
`robot.cameras.front.index_or_path`에 입력합니다. 아래 파일은 **LeRobot이 직접 읽는 JSON 설정**입니다.

| 설정 파일 | 기본값 |
| --- | --- |
| [configs/teleop.json](configs/teleop.json) | 위 네 포트, 양팔 텔레옵, 30 FPS, 카메라 없음 |
| [configs/record.json](configs/record.json) | 같은 양팔, 카메라 0번, 640 × 480, 30 FPS, 10개 에피소드 |
| [configs/train_act.json](configs/train_act.json) | 수집한 `local_data/demo01`로 ACT 학습 |

장비에 맞춰 파일을 한 번 수정하면 됩니다. `--config_path`는 기본 LeRobot 옵션이며,
개별 값은 `--robot.left_port=...`처럼 명령행에서 덮어쓸 수 있습니다.

## 3. 텔레옵 → 수집 → 학습

새 터미널에서는 저장소 폴더에서 `source .piper/activate.sh`를 먼저 실행합니다.
리더와 팔로워의 시작 자세를 맞추고 작업 공간·하드웨어 정지 방법을 확인하십시오.

**양팔 텔레옵**

```bash
lerobot-teleoperate --config_path configs/teleop.json --robot.allow_motion=true
```

두 쌍을 한 프로세스에서 실행합니다. 첫 입력을 기다리면 지지한 리더를 각각 조금 움직입니다.

**카메라와 양팔 데이터 수집**

```bash
lerobot-record --config_path configs/record.json --robot.allow_motion=true
```

기본값은 30 FPS, 에피소드 20초 × 10개, 재정리 시간 10초입니다.
`local_data/demo01`에 저장하며 자동 업로드하지 않습니다.
**재정리 시간에도 텔레옵은 계속됩니다.** `n`은 다음 단계, `r`은 현재 에피소드 재수집,
`q`는 수집 종료입니다. [이어서 수집과 설정 변경](docs/QUICKSTART_KO.md)을 참고하십시오.

**ACT 학습**

```bash
lerobot-train --config_path configs/train_act.json
```

기본값은 CPU입니다. [CUDA PyTorch를 준비한 GPU PC](docs/LINUX_STANDARD_KO.md#gpu-학습)에서는
`--policy.device=cuda`를 추가합니다. 학습 출력은 `outputs/train/demo01_act`입니다.

`--robot.allow_motion=true`는 실제 동작을 허용합니다. `Ctrl+C`는 프로그램을 종료하며,
이미 전달된 목표 취소·토크 해제·자동 복귀를 수행하지 않습니다.

## 더 보기

- [빠른 시작](docs/QUICKSTART_KO.md): 카메라, 수집 키, 이어서 수집, 데이터 위치
- [일반 LeRobot 옵션 예제](docs/ADVANCED_USAGE_KO.md): 설정 파일 없이 `--robot.type`, `--teleop.type` 등 직접 지정
- [CAN 상세 설정](docs/CAN_SETUP_KO.md) · [수동 설치](docs/MANUAL_INSTALL_KO.md)
- [데이터·장치 API](docs/DATA_AND_API.md) · [개발·검증](CONTRIBUTING.md) · [설치 기록](docs/INSTALLATION_RECORD_KO.md)

## 공식 참고자료

- **AgileX:** [PiPER SDK](https://github.com/agilexrobotics/piper_sdk/tree/0.7.0a1) · [V3 API](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/V3/INTERFACE_V3.MD) · [공식 예제](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/README.MD)
- **Hugging Face:** [LeRobot](https://github.com/huggingface/lerobot/tree/v0.7.0) · [카메라](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/cameras.mdx) · [모방학습](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/il_robots.mdx)
- [버전별 공식 문서 전체](docs/REFERENCES_KO.md)

저장소 이름은 `lerobot_robot_piper_bimanual`, Python 패키지는 `lerobot_robot_piper_v3`입니다.
ROS 2는 필요하지 않습니다. Apache-2.0. 각 의존성의 라이선스는 해당 프로젝트를 따릅니다.
