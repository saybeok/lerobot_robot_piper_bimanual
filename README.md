# PiPER Bimanual for LeRobot

[![Software checks](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml)

**PiPER 리더 2대·팔로워 2대의 텔레옵과 카메라 데이터 수집을 한 번에 실행합니다.**
장비 설정은 처음 한 번 저장하고, 평소에는 `piper-v3` 명령을 사용합니다.
AgileX 공식 PiPER SDK V3와 LeRobot을 연결하는 양팔 플러그인입니다.

[처음 설치](docs/LINUX_STANDARD_KO.md) · [평소 사용](docs/QUICKSTART_KO.md) · [공식 참고자료](docs/REFERENCES_KO.md)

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

설치 도구가 Python 환경과 패키지를 준비합니다. 처음 설치하는 PyTorch는 CPU용이며,
기존 CUDA PyTorch는 유지합니다. GPU 학습은 [GPU 설정](docs/LINUX_STANDARD_KO.md#gpu-학습)을 확인하십시오.

### CAN 연결 지정

로봇 제어 프로그램을 종료하고 장비를 지지한 상태에서 실행합니다.

```bash
sudo python3 scripts/setup_can.py
```

표시되는 USB 어댑터를 **실제 케이블 라벨과 대조하여** 리더 1·리더 2·팔로워 1·팔로워 2에
배정합니다. 번호 순서로 역할을 추측하지 않습니다. 설정 후 PC를 재부팅합니다.
이미 이 도구로 설정한 같은 PC·같은 USB 연결에서는 반복하지 않습니다.

### 장비 설정 저장

```bash
cd ~/lerobot_robot_piper_bimanual
source .piper/activate.sh
piper-v3 configure
```

네 포트와 카메라를 확인하면 `~/.config/piper-v3/robot.json`에 저장됩니다.
카메라 없이 시연하려면 카메라 항목에 `none`을 입력합니다.

| 연결 | 리더 | 팔로워 |
| --- | --- | --- |
| 왼쪽 / 1번 쌍 | `can_leader1` | `can_follower1` |
| 오른쪽 / 2번 쌍 | `can_leader2` | `can_follower2` |

## 2. 평소 사용

새 터미널에서는 저장소 폴더에서 `source .piper/activate.sh`를 먼저 실행합니다.

**연결 확인**

```bash
piper-v3 check
```

수신 준비 안내가 나오면 지지한 리더를 한 대씩 조금 움직입니다. 이 점검은 팔로워를 움직이지 않습니다.

**양팔 텔레옵**

```bash
piper-v3 teleop --allow-motion
```

**카메라와 양팔 데이터 수집**

```bash
piper-v3 record --name demo01 --task "양손으로 물체 옮기기" --episodes 10 --allow-motion
```

기본값은 30 FPS, 에피소드당 20초입니다. 각 에피소드 안내에서 자세를 확인하고 Enter를 누릅니다.
기본 저장 위치는 `~/piper_data/demo01`입니다. 같은 데이터셋에 추가하려면 같은 명령에 `--resume`을 붙입니다.

**ACT 학습**

```bash
piper-v3 train --name demo01 --device cpu
```

CUDA 환경이 준비된 GPU PC에서는 `--device cuda`를 사용합니다.
기본 학습 출력은 `~/piper_outputs/demo01_act`입니다.

### 시작과 종료

각 리더와 팔로워의 시작 자세를 맞추고, 작업 공간과 하드웨어 정지 방법을 확인하십시오.
`--allow-motion`은 실제 동작을 허용합니다. `Ctrl+C`는 프로그램을 종료하며,
이미 전달된 목표 취소·토크 해제·자동 복귀를 수행하지 않습니다.
[자세한 사용 순서](docs/QUICKSTART_KO.md)에서 카메라, 모드 전환, 이어서 수집을 확인할 수 있습니다.

## 필요할 때 보는 자료

| 자료 | 내용 |
| --- | --- |
| [간단 설치](docs/LINUX_STANDARD_KO.md) | 새 PC, CAN 연결 지정, 장비 설정 저장 |
| [빠른 시작](docs/QUICKSTART_KO.md) | 텔레옵, 수집, 저장 결과, 학습 |
| [상세 명령](docs/ADVANCED_USAGE_KO.md) | 직접 옵션 지정, 기록 재생, 정책 실행 |
| [CAN 수동 설정](docs/CAN_SETUP_KO.md) | USB 식별·이름 고정·자동 활성화 문제 해결 |
| [수동 설치·점검](docs/MANUAL_INSTALL_KO.md) | 의존성과 설치 환경을 직접 확인할 때 |
| [개발·검증](CONTRIBUTING.md) | [데이터 규격](docs/DATA_AND_API.md), [소프트웨어 검사](docs/VALIDATION.md), [장비 인수 기록](docs/INSTALLATION_RECORD_KO.md) |

## 공식 참고자료

- **AgileX:** [PiPER SDK](https://github.com/agilexrobotics/piper_sdk/tree/0.7.0a1) · [V3 API](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/V3/INTERFACE_V3.MD) · [공식 예제](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/README.MD)
- **Hugging Face:** [LeRobot](https://github.com/huggingface/lerobot/tree/v0.7.0) · [카메라](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/cameras.mdx) · [모방학습](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/il_robots.mdx)
- [버전별 공식 문서 전체](docs/REFERENCES_KO.md)

`piper-v3`는 저장된 설정으로 기존 LeRobot 텔레옵과 PiPER 수집·학습 명령을 실행합니다.
기존 명령과 Python API도 사용할 수 있습니다. 저장소 이름은 `lerobot_robot_piper_bimanual`,
Python 패키지는 `lerobot_robot_piper_v3`입니다. ROS 2는 필요하지 않습니다.

Apache-2.0. 각 의존성의 라이선스는 해당 프로젝트를 따릅니다.
