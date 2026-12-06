# 제조사·LeRobot 공식 참고자료

AgileX Robotics와 Hugging Face가 관리하는 공식 저장소·문서입니다.
설치와 실행 순서는 [Linux 기준 설치](LINUX_STANDARD_KO.md)와
[양팔 사용 가이드](QUICKSTART_KO.md)를 따르고, 아래 자료에서 API·장치·데이터 형식의
원문을 확인합니다.

## 1. 현재 구성과 자료의 역할

| 구성 요소 | 담당 기능 | 기준 자료 |
| --- | --- | --- |
| AgileX PiPER SDK V3 | CAN 통신, 로봇 상태와 관절·그리퍼 명령 | 공식 `piper_sdk`의 `0.7.0a1` 태그 |
| Hugging Face LeRobot | Robot/Teleoperator 인터페이스, 카메라, 데이터셋, 정책 학습 | 공식 `lerobot`의 `v0.7.0` 태그 |
| 이 저장소 | 네 CAN 채널의 양팔 통합, 단위·시작 자세 검사, 수집·실행 세션 | `lerobot_robot_piper_v3` 패키지와 사용 가이드 |

현재 설치 의존성은 [`pyproject.toml`](../pyproject.toml)에서 확인합니다.
공식 저장소의 최신 브랜치·웹 문서는 이후 변경될 수 있으므로, 이 기준 설치의 API와
옵션을 확인할 때는 아래 **버전이 지정된 문서 원본**을 우선합니다.

## 2. AgileX 공식 PiPER SDK

| 공식 자료 | 확인할 내용 |
| --- | --- |
| [PiPER SDK — 0.7.0a1](https://github.com/agilexrobotics/piper_sdk/tree/0.7.0a1) | 설치, 버전, CAN 통신, SDK 전체 구성 |
| [V3 인터페이스 설명](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/V3/INTERFACE_V3.MD) | `C_PiperInterface_V3`와 V3 동작·메시지 API |
| [V2 공통 인터페이스 설명](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/V2/INTERFACE_V2.MD) | V3가 상속하는 공통 API의 매개변수·단위 |
| [CAN 모듈 설정 안내](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/can_config.MD) | USB-to-CAN 식별, 이름 지정, 비트레이트와 활성화 |
| [Master/Slave 설정과 데이터 읽기](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/double_piper.MD) | 역할 코드 `0xFA`·`0xFC`, 리더 제어 프레임과 팔로워 피드백의 구분 |
| [V3 공식 예제 목록](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/README.MD) | 상태·펌웨어 읽기, 관절·그리퍼 제어, 모드·역할·복귀 예제 |

자주 참고하는 개별 예제:

- [상태 읽기 — piper_read_status.py](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/piper_read_status.py)
- [펌웨어 읽기 — piper_read_firmware.py](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/piper_read_firmware.py)
- [그리퍼 제어 — piper_ctrl_gripper.py](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/piper_ctrl_gripper.py)
- [관절 제어 — piper_ctrl_joint.py](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/piper_ctrl_joint.py)
- [원점 위치로 이동 — piper_ctrl_go_zero.py](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/piper_ctrl_go_zero.py)

동작 예제는 실제 모터 활성화와 이동을 포함할 수 있습니다. 실행 전 예제의 CAN 이름,
목표값·반복 동작, 현재 자세와 해당 펌웨어의 조건을 확인하고, 같은 포트의 다른
제어 프로그램을 종료하십시오. 원점 위치로 이동하는 명령과 영점 보정은 다른 기능입니다.

### 현재 양팔 구성에 적용할 때

`double_piper.MD`의 하드웨어 연결 예제는 **리더 1대와 팔로워 1대의 CAN 직결**을
설명합니다. 본 프로젝트는 **리더 2대·팔로워 2대를 네 독립 CAN 채널로 PC에 연결**하고
프로그램에서 목표를 전달합니다. 공식 문서는 역할과 메시지 의미를 확인하는 데 사용하고,
현재 배선·네 채널 설정에는 [이 프로젝트의 CAN 설정](CAN_SETUP_KO.md)을 적용합니다.

공식 CAN 도구의 `--usb-port`에 사용하는 `bus-info`와 `.link` 파일의 `Path=`에
사용하는 udev `ID_PATH`는 서로 다른 식별값입니다. 각 명령에 맞는 값을 사용하십시오.
부팅 시 이름을 고정한 뒤 다른 활성화 스크립트로 같은 인터페이스를 다시 이름 변경하면
현재 매핑과 충돌할 수 있습니다.

## 3. Hugging Face 공식 LeRobot

공식 저장소: [huggingface/lerobot](https://github.com/huggingface/lerobot)
· 기준 소스: [v0.7.0](https://github.com/huggingface/lerobot/tree/v0.7.0)

| 주제 | 설치 버전에 맞춘 공식 문서 원본 | 공식 웹 문서 |
| --- | --- | --- |
| 환경 설치 | [Installation — v0.7.0](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/installation.mdx) | [Installation](https://huggingface.co/docs/lerobot/installation) |
| 로봇 인터페이스 연동 | [Bring Your Own Hardware — v0.7.0](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/integrate_hardware.mdx) | [Bring Your Own Hardware](https://huggingface.co/docs/lerobot/integrate_hardware) |
| 카메라 | [Cameras — v0.7.0](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/cameras.mdx) | [Cameras](https://huggingface.co/docs/lerobot/cameras) |
| 데이터 형식 | [LeRobotDataset v3.0 — v0.7.0](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/lerobot-dataset-v3.mdx) | [LeRobotDataset v3.0](https://huggingface.co/docs/lerobot/lerobot-dataset-v3) |
| 수집·학습·평가 흐름 | [Imitation Learning — v0.7.0](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/il_robots.mdx) | [Imitation Learning for Robots](https://huggingface.co/docs/lerobot/il_robots) |
| ACT 학습 | [ACT — v0.7.0](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/act.mdx) | [ACT](https://huggingface.co/docs/lerobot/act) |

LeRobot 일반 예제에는 SO-101 등 다른 장치 타입이 포함됩니다. PiPER의 장비 설정과
실행은 [빠른 시작](QUICKSTART_KO.md)을 따릅니다. `piper-v3 record`는 저장된 설정으로
일시 중지·재개 처리를 포함한 수집기를 실행합니다. 직접 옵션을 지정하려면
[상세 명령](ADVANCED_USAGE_KO.md)의 `piper-v3-record` 예제를 사용합니다.
데이터셋 형식과 학습은 위 LeRobot 원문으로 확인할 수 있습니다.

## 4. AgileX의 추가 공식 개발 경로

| 공식 자료 | 용도와 현재 기준 설치와의 관계 |
| --- | --- |
| [pyAgxArm](https://github.com/agilexrobotics/pyAgxArm) | AgileX의 새 Python 로봇 SDK를 검토할 때 참고합니다. 이 플러그인은 `piper_sdk==0.7.0a1` API를 사용하므로 SDK 변경에는 별도 어댑터 작업이 필요합니다. |
| [agx_arm_ros — ROS 2 공식 안내](https://github.com/agilexrobotics/agx_arm_ros/blob/ros2/README_EN.md) | `pyAgxArm` 기반 ROS 2 드라이버, 토픽·서비스를 사용하려는 경우의 공식 경로입니다. 현재 LeRobot 기준 설치는 ROS 2를 요구하지 않습니다. |

위 두 링크는 SDK 전환 또는 ROS 2 연동을 검토할 때 사용하는 추가 자료입니다.
현재 설치에는 1절의 버전과 [Linux 기준 설치 명령](LINUX_STANDARD_KO.md)을 적용합니다.

## 5. Linux CAN 이름과 부팅 설정의 공식 근거

- [Linux 5.15 SocketCAN](https://www.kernel.org/doc/html/v5.15/networking/can.html): CAN 비트레이트·UP/DOWN·상태 확인.
- [systemd 249 `.link`](https://www.freedesktop.org/software/systemd/man/249/systemd.link.html): `ID_PATH` 기반 이름 지정.
- [systemd 249 서비스](https://www.freedesktop.org/software/systemd/man/249/systemd.service.html): 포트 활성화 명령의 실행 방식.
- [systemd 249 장치 단위](https://www.freedesktop.org/software/systemd/man/249/systemd.device.html)와 [단위 의존성](https://www.freedesktop.org/software/systemd/man/249/systemd.unit.html): USB CAN 등장·제거와 서비스 연결.

실제 적용 파일과 확인·해제 명령은 [CAN 최초 설정](CAN_SETUP_KO.md)에 있습니다.
