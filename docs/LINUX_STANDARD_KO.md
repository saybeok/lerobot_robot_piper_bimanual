# Linux 기준 환경 및 최초 설치

PiPER 리더 2대와 팔로워 2대를 사용하는 **이 프로젝트의 기준 구성**입니다.
새 PC 준비부터 네 CAN 채널 확인까지 이 문서를 따르고, 이후
[양팔 사용 가이드](QUICKSTART_KO.md)에서 텔레오퍼레이션·카메라 수집·학습을 진행합니다.

[제조사·LeRobot 공식 참고자료](REFERENCES_KO.md)에서 현재 설치 버전에 맞는
SDK API·공식 예제·카메라·데이터셋·ACT 학습 문서 원문을 확인할 수 있습니다.

## 1. 기준 구성

| 항목 | 기준 |
| --- | --- |
| 설치 대상 OS | Ubuntu 22.04 LTS, x86_64, Bash |
| Python 환경 | Miniforge/conda의 Python 3.12, 환경 이름 `piper_v3_plugin` |
| 플러그인 코드 | `0.2.1`, 아래 고정 커밋 |
| LeRobot | `0.7.0` |
| AgileX PiPER SDK | `piper_sdk==0.7.0a1`, V3 인터페이스 |
| CAN 전송 | Linux SocketCAN, 독립 USB-to-CAN 4개, 각 1 Mbps |
| python-can | 이 설치 절차는 `4.6.1` 사용 |
| 양팔 실행 | `bi_piper_v3_leader` + `bi_piper_v3_follower`, 단일 프로세스 |
| 리더 입력 | 정지 중 송신이 멈추는 리더에 `event_hold` 명시 |
| 수집 기준 예제 | 30 FPS, 좌우 합계 14차원 상태·목표와 선택한 RGB 카메라 |
| 초기 소프트웨어 점검 | CPU PyTorch; GPU 학습은 드라이버에 맞는 별도 빌드 선택 |

코드 기준 커밋은
[`98575a93db9084b6fe253ee6b1fcc32c3dadbd0a`](https://github.com/saybeok/lerobot_robot_piper_bimanual/tree/98575a93db9084b6fe253ee6b1fcc32c3dadbd0a)입니다.
이 커밋의 [자동 소프트웨어 검사](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/runs/47022074367)는 통과했습니다.
CI 실행 OS는 `ubuntu-latest`이며, Ubuntu 22.04는 이 문서가 정한 설치 대상입니다.
수행한 소프트웨어 검증은 [검증 기록](VALIDATION.md), 연결한 장비의 결과는
[설치·인수 기록](INSTALLATION_RECORD_KO.md)에 구분하여 남깁니다.

이 경로는 LeRobot과 공식 PiPER SDK를 사용하는 프로젝트 구성입니다.
ROS 2 설치는 필요하지 않습니다. 저장소 이름은 `lerobot_robot_piper_bimanual`,
Python 패키지·import 이름은 `lerobot_robot_piper_v3`입니다.

## 2. 새 PC 준비

터미널에서 OS와 CPU 아키텍처를 확인하고 CAN·카메라 식별 도구를 설치합니다.

```bash
cat /etc/os-release
uname -m
sudo apt update
sudo apt install -y git wget iproute2 can-utils ethtool v4l-utils build-essential
```

`uname -m`의 기준 출력은 `x86_64`입니다. Ubuntu 22.04의 시스템 Python을
교체하지 않고, 아래 conda 환경에 Python 3.12를 설치합니다.

### conda가 없는 PC

이미 conda를 사용하는 PC에서는 이 단계를 건너뜁니다. 새 PC는
[Miniforge 공식 설치 안내](https://github.com/conda-forge/miniforge#install)를 따릅니다.
다음은 Linux x86_64의 기본 설치 경로 예제입니다.

```bash
wget -O /tmp/Miniforge3-Linux-x86_64.sh \
  https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash /tmp/Miniforge3-Linux-x86_64.sh -b -p "$HOME/miniforge3"
source "$HOME/miniforge3/etc/profile.d/conda.sh"
conda init bash
```

`$HOME/miniforge3`에 기존 설치가 있으면 재설치하지 말고 해당 conda를 사용합니다.

## 3. 기준 코드 설치

다음 명령은 홈 폴더에 저장소를 새로 받습니다. 같은 이름의 작업 폴더가 이미 있으면
기존 변경을 보존하고 별도 폴더에서 설치하십시오.

```bash
cd ~
git clone https://github.com/saybeok/lerobot_robot_piper_bimanual.git
cd ~/lerobot_robot_piper_bimanual
git checkout --detach 98575a93db9084b6fe253ee6b1fcc32c3dadbd0a

conda create -n piper_v3_plugin python=3.12 -y
conda activate piper_v3_plugin
python -m pip install --upgrade pip
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
python -m pip install "python-can==4.6.1"
python -m pip install -e ".[cli,training,dev]"
python -m pip check
```

`detached HEAD` 안내는 지정한 커밋으로 설치했다는 뜻입니다. 기준 코드를 유지하는
동안 `git pull`로 변경하지 않습니다. 이 Linux 안내 문서는 기준 코드 이후에 추가된
운영 문서이므로 GitHub에서 열어 사용하십시오.

위 명령은 CPU PyTorch를 선택합니다. 실제 GPU 학습용 PC에서는
[PyTorch 공식 설치 선택기](https://pytorch.org/get-started/locally/)로
드라이버와 맞는 빌드를 선택하고 설치 결과를 기록하십시오. CUDA 빌드를 설치한 뒤
위 CPU 설치 명령을 다시 실행하지 않습니다. PyTorch와 모든 전이 의존성을 고정한
환경 파일은 아니므로 설치 후 실제 버전을 보관합니다.

```bash
python --version
python - <<'PY'
from importlib.metadata import version

for name in ("lerobot_robot_piper_v3", "lerobot", "piper_sdk", "python-can", "torch", "torchvision", "av"):
    print(f"{name}: {version(name)}")
PY
```

플러그인 `0.2.1`, LeRobot `0.7.0`, PiPER SDK `0.7.0a1`, python-can `4.6.1`을
확인합니다. 새 터미널을 열 때는 다음 두 줄로 같은 환경에 들어갑니다.

```bash
conda activate piper_v3_plugin
cd ~/lerobot_robot_piper_bimanual
```

## 4. 장비 연결 전 소프트웨어 확인

```bash
piper-v3-check --mock --leader-input-mode event_hold
piper-v3-mock-demo --seconds 2 --fps 30
piper-v3-workflow-smoke --output-dir ./test-output/linux-reference-check
```

마지막 명령은 합성 RGB 영상으로 에피소드 저장·추가 수집·영상 재로딩,
실제 ACT 학습 3스텝과 재개 1스텝, mock 재생·정책 실행을 확인합니다.
실제 CAN과 카메라를 열지 않습니다. 출력 폴더의 `report.json`과 로그를 확인하고
설치 기록에 결과를 남깁니다. 다시 실행할 때는 새로운 출력 폴더를 지정합니다.

## 5. CAN 네 채널 준비

로봇과 케이블에 아래 논리 이름을 표시합니다. `can0`부터 나열된 순서만으로
로봇 역할을 판단하지 않습니다.

| 논리 측 | 리더 | 팔로워 | 물리 연결 |
| --- | --- | --- | --- |
| left / 1번 쌍 | `can_leader1` | `can_follower1` | 각 로봇에 독립 USB-to-CAN 1개 |
| right / 2번 쌍 | `can_leader2` | `can_follower2` | 각 로봇에 독립 USB-to-CAN 1개 |

[CAN 최초 설정](CAN_SETUP_KO.md)에서 실제 USB 경로를 확인하고 이름·1 Mbps·재부팅 후
활성화를 구성합니다. 이 단계는 네트워크 인터페이스 준비입니다. 로봇의 master/slave
역할, 영점, 모터 활성화는 인터페이스 이름과 별개의 설정입니다.

```bash
ip -br link show type can
ip -details -statistics link show type can
```

네 이름의 물리 매핑과 `UP` 플래그, `bitrate 1000000`을 확인합니다.
상태 요약의 `UP`/`UNKNOWN` 문자열만 보지 말고 상세 CAN 상태와 실제 피드백도 확인합니다.

## 6. 로봇을 움직이는 명령 없이 통신 확인

동일 포트를 사용하는 텔레옵·ROS 노드·SDK 제어 예제를 종료하고 실행합니다.

```bash
piper-v3-check \
  --leader-ports can_leader1 can_leader2 \
  --follower-ports can_follower1 can_follower2 \
  --leader-input-mode event_hold \
  --timeout 30 \
  --observe-seconds 1
```

수신 경로가 열렸다는 메시지 뒤에 **지지한 리더를 한 대씩 작게 움직여** 최초 목표를
발생시킵니다. 두 대를 동시에 움직일 필요는 없습니다. 이 진단은 팔로워 동작이나
모터 활성화를 명령하지 않습니다.

리더에서는 `0x155`, `0x156`, `0x157`, `0x159`의 완전한 목표 묶음,
팔로워에서는 상태·관절·그리퍼·모터 피드백을 확인합니다.
`quiet_or_offline`은 마지막 리더 목표가 있으나 현재 연결 생존 여부는 알 수 없다는
의미입니다. 정지 중 무송신과 케이블 분리는 침묵만으로 구분할 수 없습니다.
자세한 기준은 [리더 입력 모드](LEADER_INPUT.md)를 참조하십시오.

팔로워가 `STANDBY`이고 모터가 비활성 상태여도 피드백 진단은 성공할 수 있습니다.
통신 점검 성공과 실제 동작 준비 상태를 구분하고, 모드 전환은 다음 사용 가이드의
절차를 따릅니다.

## 7. 카메라 식별

```bash
v4l2-ctl --list-devices
ls -l /dev/v4l/by-id/
```

`/dev/v4l/by-id/`가 생성되지 않는 카메라는 `/dev/v4l/by-path/`와 V4L2 장치 목록을
확인합니다. 한 카메라가 여러 `/dev/videoN` 노드를 제공할 수 있으므로 실제 RGB
촬영 노드와 지원 해상도·FPS를 선택합니다. 다음 명령의 장치는 확인한 노드로 바꿉니다.

```bash
v4l2-ctl --device=/dev/video0 --list-formats-ext
```

사용 가이드의 `index_or_path: 0`은 예제입니다. 실제 장치 번호나 확인한 장치 경로를
사용하고, 카메라의 논리 이름(`front` 등), 장치 식별자, 설치 위치, 해상도와 FPS를
기록하십시오. 정책 실행 시에도 학습에 사용한 논리 이름과 영상 규격을 유지합니다.
공통 데이터셋 프레임에 저장하는 기능은 카메라 노출과 CAN 측정의 하드웨어 동기화를
의미하지 않습니다. [데이터 규격](DATA_AND_API.md)을 참조하십시오.

## 8. 양팔 시연에서 모방학습까지

준비가 끝나면 [양팔 사용 가이드](QUICKSTART_KO.md)의 4절부터 진행합니다.
각 단계는 앞 단계의 설치·장치 확인을 바탕으로 수행합니다.

| 순서 | 작업 | 완료 시 남길 자료 |
| --- | --- | --- |
| 1 | 각 쌍의 느린 추종·그리퍼 확인 후 한 프로세스 양팔 텔레옵 | 물리 매핑, 설정, 관찰 결과 |
| 2 | 실제 카메라와 `piper-v3-record`로 수집 | 에피소드 수, 14D 상태·목표, RGB 영상 |
| 3 | 저장 데이터 로딩과 추가 수집 확인 | 데이터셋 경로, 스키마, 추가 에피소드 결과 |
| 4 | `examples/train_act.sh`로 ACT 학습 | 학습 설정, 체크포인트 |
| 5 | 기록 에피소드 재생·학습 정책 실행 | 초기 자세, 실행 설정, 측정한 결과 |

실제 동작 전 각 리더·팔로워의 초기 자세와 작업 공간을 확인합니다.
이 코드의 `Ctrl+C`는 프로그램 종료이며, 이미 수신한 목표 취소·토크 해제·자동 복귀를
수행하지 않습니다. 하드웨어 정지 방법은 [동작 및 정지 안내](SAFETY.md)와
제조사 절차에 따라 준비합니다.

이 구성의 기본 실행은 단일 프로세스 양팔입니다. 두 개의 단일 팔 텔레옵 프로세스를
실행하는 과거 명령과 장치 타입·단위·데이터 저장 방식이 다릅니다.
모방학습 수집에는 이 저장소의 `piper-v3-record` 예제를 사용하십시오.

## 9. 납품할 자료

- 이 문서의 GitHub 링크와 [양팔 사용 가이드](QUICKSTART_KO.md).
- 사용한 코드 커밋과 설치 환경 기록.
- 실제 로봇·USB-to-CAN·케이블·카메라의 매핑.
- [설치·인수 기록](INSTALLATION_RECORD_KO.md)에 작성한 실행 결과와 증거 경로.
- 수집을 인수 범위에 포함했다면 짧은 실제 데이터셋과 로딩 확인 결과.

설치 완료 상태는 해당 장비의 기록으로 확인합니다. 작업별 데이터 수집량,
정책 성능과 연구 실험 설정은 연구팀의 작업 목표에 맞춰 이어갑니다.

## 문서 바로가기

| 문서 | 용도 |
| --- | --- |
| [CAN 최초 설정](CAN_SETUP_KO.md) | 포트 식별, 이름 고정, 1 Mbps, 재부팅 적용·해제 |
| [양팔 사용 가이드](QUICKSTART_KO.md) | 텔레옵, RGB 수집, ACT 학습, 재생, 정책 실행 |
| [전체 작업 명령](WORKFLOWS.md) | 데이터셋 추가 수집과 학습 재개 상세 명령 |
| [제조사·LeRobot 공식 참고자료](REFERENCES_KO.md) | AgileX SDK·공식 예제, LeRobot 카메라·데이터셋·학습 원문 |
| [설치·인수 기록](INSTALLATION_RECORD_KO.md) | 현장 환경과 실행 결과 양식 |
| [동작 및 정지 안내](SAFETY.md) | 모드, 활성화, 오류, 종료 동작 |
| [소프트웨어 검증 기록](VALIDATION.md) | 수행한 테스트와 실행 환경 |
