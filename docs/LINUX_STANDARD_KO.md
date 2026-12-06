# PiPER Linux 설치

처음 한 번 패키지를 설치하고 CAN 연결을 지정합니다.
설치 후에는 [LeRobot 명령](QUICKSTART_KO.md)에 포트·카메라·데이터셋을 직접 지정해 사용합니다.

기준은 Ubuntu 22.04 LTS x86_64, Python 3.12, LeRobot 0.7.0,
AgileX PiPER SDK 0.7.0a1입니다. Conda로 Python 환경을 만들며 ROS 2는 필요하지 않습니다.
하드웨어 조립과 로봇의 리더·팔로워 역할 설정이 완료된 장비를 기준으로 합니다.

## 1. 설치

새 PC에서 실행합니다. 같은 이름의 작업 폴더가 이미 있다면 기존 작업을 보존하십시오.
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

설치 스크립트에는 `sudo`를 붙이지 않습니다. 도구가 필요한 시스템 작업에서 권한을 요청합니다.
위에서 만든 `piper_v3_plugin` 환경을 재사용해 시스템 도구와 LeRobot·PiPER 패키지를 설치합니다.
기존 CUDA PyTorch는 유지하고, PyTorch가 없는 새 환경에는 CPU용을 설치합니다.

새 터미널에서는 다음 두 줄로 같은 환경을 사용합니다.

```bash
conda activate piper_v3_plugin
cd ~/lerobot_robot_piper_bimanual
```

기존 자동 설치 환경에서 `conda activate`가 인식되지 않으면 저장소 폴더에서
`source .piper/activate.sh`를 사용합니다.
설치 작업만 미리 확인하려면 `bash scripts/install_linux.sh --dry-run`을 사용합니다.

## 2. CAN 연결 지정

로봇 제어 프로그램을 종료하고 로봇을 지지합니다. 전원·CAN·USB 연결을 확인한 뒤 실행합니다.

```bash
sudo python3 scripts/setup_can.py
```

현재 CAN 포트와 USB 위치를 **실제 케이블 라벨과 대조**해 네 역할을 선택합니다.

| 역할 | 저장할 이름 |
| --- | --- |
| 왼쪽 리더 / 리더 1 | `can_leader1` |
| 오른쪽 리더 / 리더 2 | `can_leader2` |
| 왼쪽 팔로워 / 팔로워 1 | `can_follower1` |
| 오른쪽 팔로워 / 팔로워 2 | `can_follower2` |

배정 내용을 확인한 뒤 `Install this mapping? Type yes:`에 `yes`를 입력합니다.
도구가 이름 고정과 1 Mbps 자동 활성화 설정을 저장하면 PC를 재부팅합니다.
도구는 현재 인터페이스를 즉시 바꾸거나 PC를 자동으로 재부팅하지 않습니다.
이 설정은 CAN 인터페이스에 적용하며 로봇의 Master/Slave 역할이나 영점을 변경하지 않습니다.

USB 포트·허브 위치를 바꾸면 다시 식별합니다. 규칙 충돌은 [CAN 상세 설정](CAN_SETUP_KO.md)을 확인합니다.

## 3. 장치와 CLI 확인

재부팅 후 실행합니다.

```bash
conda activate piper_v3_plugin
cd ~/lerobot_robot_piper_bimanual
ip -br link show type can
ip -details link show type can
lerobot-teleoperate --robot.type=bi_piper_v3_follower --teleop.type=bi_piper_v3_leader --help
```

네 포트가 모두 `UP`이고 각 채널에 `bitrate 1000000`이 표시되는지 확인합니다.
`UP`은 인터페이스 활성 상태이며 로봇 피드백 수신 여부는 텔레옵 시작 시 별도로 확인됩니다.
도움말에 지정한 장치 타입과 `--robot.left_port`, `--teleop.left_port` 등의 옵션이 표시되어야 합니다.
장치 타입을 지정하지 않은 `--help`에는 타입별 세부 옵션이 모두 표시되지 않습니다.

`lerobot-*` 명령은 LeRobot에서 제공하고, `bi_piper_v3_*` 장치와
`allow_motion`, `leader_input_mode` 같은 옵션은 이 플러그인에서 등록합니다.
기존 WeGo의 `piper_leader`·`piper_follower`와는 다른 장치 타입이므로,
이 문서에서는 `piper_v3_plugin` 환경을 사용합니다. [명령별 도움말](CLI_REFERENCE_KO.md#명령별-도움말)을 참고하십시오.

| 실행할 명령의 옵션 | 입력할 값 |
| --- | --- |
| `--robot.type` | `bi_piper_v3_follower` |
| `--robot.left_port` / `--robot.right_port` | `can_follower1` / `can_follower2` |
| `--teleop.type` | `bi_piper_v3_leader` |
| `--teleop.left_port` / `--teleop.right_port` | `can_leader1` / `can_leader2` |

설치 확인이 끝나면 [양팔 텔레오퍼레이션](QUICKSTART_KO.md#2-양팔-텔레오퍼레이션)으로 동작을 확인합니다.
영상 수집용 카메라 설정과 데이터 수집은 그다음에 진행합니다.
예제 데이터는 `local_data/bimanual_pick_place`, 학습 결과는 `outputs/train/bimanual_pick_place_act`에 저장합니다.
상대 경로는 **명령을 실행하는 저장소 폴더 기준**입니다.

## GPU 학습

설치 기본값은 CPU입니다. GPU 학습용 PC에서는 [PyTorch 공식 설치 선택기](https://pytorch.org/get-started/locally/)에서
설치된 NVIDIA 드라이버에 맞는 CUDA 명령을 선택해 같은 `piper_v3_plugin` 환경에 적용합니다.

```bash
python -c "import torch; print(torch.cuda.is_available())"
```

`True`이면 [ACT 학습 명령](QUICKSTART_KO.md#5-데이터-확인과-act-학습)의
`--policy.device=cpu`를 `--policy.device=cuda`로 바꿔 실행합니다.

## 기존 설치 갱신

로봇 프로그램을 종료하고 직접 수정한 파일을 보관합니다. 저장소가 깨끗한 상태에서 실행합니다.

```bash
conda activate piper_v3_plugin
cd ~/lerobot_robot_piper_bimanual
git pull --ff-only
bash scripts/install_linux.sh
```

기존 데이터 폴더는 삭제하지 않습니다. CAN 배선과 USB 위치가 같으면 CAN 설정을 반복할 필요가 없습니다.
운용은 `lerobot-teleoperate`, `lerobot-record`, `lerobot-train` 명령을 사용합니다.
반복 설정을 파일에 보관하려면 [선택적 설정 파일 사용](ADVANCED_USAGE_KO.md#설정-파일-사용-선택)을 참고하십시오.

[수동 설치·개발 점검](MANUAL_INSTALL_KO.md) · [공식 참고자료](REFERENCES_KO.md) · [설치·인수 기록](INSTALLATION_RECORD_KO.md)
