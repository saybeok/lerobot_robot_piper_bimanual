# PiPER Linux 간단 설치

**처음 한 번:** 패키지 설치 → CAN 연결 지정 → 장비·카메라 설정 저장.
설치 후에는 [빠른 시작](QUICKSTART_KO.md)의 짧은 명령으로 사용합니다.

기준은 Ubuntu 22.04 LTS x86_64, Python 3.12, LeRobot 0.7.0,
AgileX PiPER SDK 0.7.0a1입니다. Python 환경은 설치 도구가 준비하며 ROS 2는 필요하지 않습니다.

## 1. 설치

새 PC에서 실행합니다. 같은 이름의 작업 폴더가 이미 있다면 기존 파일을 보존하고 다른 폴더를 사용하십시오.

```bash
sudo apt update
sudo apt install -y git
cd ~
git clone https://github.com/saybeok/lerobot_robot_piper_bimanual.git
cd lerobot_robot_piper_bimanual
bash scripts/install_linux.sh
source .piper/activate.sh
```

설치 도구는 필요한 시스템 도구와 `piper_v3_plugin` 환경을 준비합니다.
기존 conda가 없으면 공식 Miniforge를 내려받아 체크섬을 확인한 뒤 설치합니다.
기존 CUDA PyTorch는 유지하고, PyTorch가 없는 새 환경에는 CPU용을 설치합니다.

새 터미널에서는 다음 두 줄로 같은 환경을 사용합니다.

```bash
cd ~/lerobot_robot_piper_bimanual
source .piper/activate.sh
```

기존 conda를 사용하더라도 `.piper/activate.sh`가 설치 때 확인한 경로를 사용합니다.
설치 전에 수행할 작업만 확인하려면 `bash scripts/install_linux.sh --dry-run`을 사용합니다.

## 2. CAN 연결 지정

로봇 제어 프로그램을 종료하고 로봇을 지지합니다. 전원·CAN·USB 연결을 확인한 뒤 실행합니다.

```bash
sudo python3 scripts/setup_can.py
```

표시되는 현재 포트와 USB 위치를 **실제 케이블 라벨과 대조**해 네 역할을 선택합니다.

| 역할 | 저장할 이름 |
| --- | --- |
| 왼쪽 리더 / 리더 1 | `can_leader1` |
| 오른쪽 리더 / 리더 2 | `can_leader2` |
| 왼쪽 팔로워 / 팔로워 1 | `can_follower1` |
| 오른쪽 팔로워 / 팔로워 2 | `can_follower2` |

도구가 이름 고정과 1 Mbps 자동 활성화를 설정합니다. 안내에 따라 PC를 재부팅합니다.
이 설정은 CAN 인터페이스에 적용하며 로봇의 Master/Slave 역할이나 영점을 변경하지 않습니다.

USB 포트·허브 위치를 바꾸면 다시 식별합니다. 이름 변경 규칙 충돌이 표시되면
[CAN 상세 설정](CAN_SETUP_KO.md)을 확인하고 기존 규칙을 임의로 지우지 않습니다.

## 3. 장비·카메라 설정 저장

재부팅 후 환경을 열고 실행합니다.

```bash
cd ~/lerobot_robot_piper_bimanual
source .piper/activate.sh
piper-v3 configure
piper-v3 check
```

네 포트를 확인하고 카메라 번호 또는 장치 경로를 저장합니다. 카메라 없이 시연할 때는 `none`을 입력합니다.
카메라 장치는 `v4l2-ctl --list-devices`로 확인합니다.

설정 파일은 `~/.config/piper-v3/robot.json`입니다. 기본 데이터 위치는 `~/piper_data`,
학습 출력 위치는 `~/piper_outputs`입니다. 여러 장비 설정은 `--profile`로 구분할 수 있습니다.

`check`의 수신 준비 안내 뒤에 지지한 리더를 한 대씩 조금 움직입니다.
네 연결을 확인한 뒤 [양팔 텔레옵과 수집](QUICKSTART_KO.md)을 시작합니다.

## GPU 학습

설치 기본값은 CPU입니다. GPU 학습용 PC에서는 [PyTorch 공식 설치 선택기](https://pytorch.org/get-started/locally/)에서
설치된 NVIDIA 드라이버에 맞는 CUDA 명령을 선택하여 **같은 `piper_v3_plugin` 환경**에 적용합니다.
CUDA 사용 가능 여부를 확인한 뒤 `piper-v3 train --name demo01 --device cuda`를 실행합니다.

```bash
python -c "import torch; print(torch.cuda.is_available())"
```

## 기존 설치 갱신

실행 중인 로봇 프로그램을 종료한 뒤, 저장소에 직접 수정한 파일이 없다면 다음을 실행합니다.
직접 수정한 파일이 있거나 다른 커밋을 고정해 사용 중이면 기존 작업을 보존하고 별도 폴더에 설치합니다.

```bash
cd ~/lerobot_robot_piper_bimanual
git pull --ff-only
bash scripts/install_linux.sh
source .piper/activate.sh
```

CAN 배선과 USB 위치가 같으면 CAN 설정을 반복할 필요가 없습니다.
처음 이 빠른 시작을 사용하는 경우에는 `piper-v3 configure`로 장비 설정을 저장합니다.

[수동 설치·개발 점검](MANUAL_INSTALL_KO.md) · [공식 참고자료](REFERENCES_KO.md) · [설치·인수 기록](INSTALLATION_RECORD_KO.md)
