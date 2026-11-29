# PiPER 양팔 LeRobot 시작 안내

## 개요

PiPER 리더 2대와 팔로워 2대를 LeRobot에서 제어하고 데이터를 수집하는 양팔
플러그인입니다. AgileX SDK V3와 4개의 독립 CAN 채널을 사용하며, 한 프로세스에서
좌우 팔을 함께 제어합니다. 각 팔의 관절 6개와 그리퍼를 합쳐 14차원 action/state를
사용합니다. 단일 리더·팔로워 구성도 지원합니다.

프로젝트의 개발 범위는 **텔레오퍼레이션, 데이터 수집, 정책 학습, 데이터 재생,
학습한 정책 실행**까지 이어지는 LeRobot 작업 흐름입니다.
단계별 구현·검증 항목은 [개발 로드맵](../ROADMAP.md)에서 관리합니다.

| 항목 | 값 |
| --- | --- |
| 저장소 | [lerobot_robot_piper_bimanual](https://github.com/saybeok/lerobot_robot_piper_bimanual) |
| Python 패키지 | `lerobot_robot_piper_v3` |
| 양팔 로봇 / 텔레오퍼레이터 | `bi_piper_v3_follower` / `bi_piper_v3_leader` |
| 환경 | Ubuntu · Python 3.12 · LeRobot 0.7.0 · PiPER SDK 0.7.0a1 · CAN 1 Mbps |

## 1. 새 환경에 설치

Ubuntu 터미널에서 저장소를 내려받고 전용 Python 환경에 설치합니다.

```bash
git clone https://github.com/saybeok/lerobot_robot_piper_bimanual.git
cd lerobot_robot_piper_bimanual
conda create -n piper_v3_plugin python=3.12 -y
conda activate piper_v3_plugin
python -m pip install --upgrade pip
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e ".[cli,dev]"
```

ZIP을 사용하는 경우에는 압축을 푼 뒤 `pyproject.toml`이 있는 폴더에서 환경 생성과
설치 명령을 실행합니다. CPU PyTorch는 검증·기록용 선택이며, GPU 학습 환경은
별도로 구성합니다. Ubuntu에서 빌드 도구가 필요하다는
오류가 나오면 해당 오류에 맞춰 `build-essential`, Python 헤더 등을 설치하십시오.

## 2. 로봇 없이 먼저 확인

```bash
piper-v3-mock-demo --seconds 2 --fps 30
```

`"backend": "mock"`, `"hardware_opened": false`, `"action_dimensions": 14`가
출력되면 설치와 양팔 제어 경로가 동작합니다. 이 데이터는 합성값입니다.

## 3. 장비 상태만 확인

다른 모든 로봇 제어 프로그램을 종료합니다. 다음 명령은 모터를 활성화하거나
목표 위치를 전송하지 않습니다.

```bash
piper-v3-check
```

| 논리 채널 | 리더 포트 | 팔로워 포트 |
| --- | --- | --- |
| left / 1번 쌍 | `can_leader1` | `can_follower1` |
| right / 2번 쌍 | `can_leader2` | `can_follower2` |

실제 좌우 배치는 라벨·물리 포트와 대조합니다. 네 포트는 이미 1 Mbps로 UP이어야
합니다. 이름·CAN 속도·서비스·로봇 역할·영점은 자동 변경하지 않습니다.
리더의 관절/그리퍼 명령 프레임, 팔로워의 위치/상태/모터 프레임을 각각 확인합니다.

그리퍼 원시 폭이 음수라면 `abs()`로 자동 보정하지 않습니다. 실제 열린 폭과
원시값을 비교한 소프트웨어 보정값을 지정해야 합니다. 예를 들어 실제 측정으로
확정한 값만 `--teleop.gripper_offset_mm='{"left":...,"right":...}'`에 넣습니다.
위 생략 기호는 실행할 숫자가 아니며, 임의의 보정값을 사용하지 마십시오.
이 소프트웨어 보정은 로봇의 공장 영점을 다시 설정하지 않습니다.

## 4. 양팔 실기 텔레오퍼레이션

`SAFETY.md`와 `HARDWARE_ACCEPTANCE.md`의 해당 동작 경계를 먼저 확인합니다.
처음에는 한 쌍에서 연결과 초기 자세 검사를 검증한 뒤 두 쌍으로 확장합니다.
리더와 팔로워를 사람이 안전하게 조정할 수 있는 절차에 따라 정렬합니다.
팔로워는 녹색 교시 기록이 종료되고 CAN 제어 모드여야 합니다.
리더의 입력 조작 절차는 제조사 매뉴얼을 따르며 LED 색만으로 통신 상태를 판단하지 않습니다.

다음은 **실제 모터 활성화와 동작을 허용하는 명령**입니다.

```bash
lerobot-teleoperate \
    --robot.type=bi_piper_v3_follower \
    --robot.id=piper_followers \
    --robot.left_port=can_follower1 \
    --robot.right_port=can_follower2 \
    --robot.allow_motion=true \
    --teleop.type=bi_piper_v3_leader \
    --teleop.id=piper_leaders \
    --teleop.left_port=can_leader1 \
    --teleop.right_port=can_leader2 \
    --fps=30
```

한 터미널, 한 프로세스, 하나의 14차원 양팔 인터페이스입니다.
기본 첫 목표의 허용 오차는 관절 5도·그리퍼 5 mm입니다. 초과하면 실행을 거부하며
자동 영점 이동이나 자동 자세 맞춤을 수행하지 않습니다.

팔로워가 `TEACHING_MODE / STOP_RECORDING` 상태이고 제조사의 모드 전환 자세
조건을 충족했다면 `--robot.allow_mode_transition=true`를 추가할 수 있습니다.
이 옵션을 명시한 경우에만 STANDBY를 거친 CAN_CTRL 전환을 수행하고 새 상태
피드백으로 확인합니다. `START_RECORDING`이나 재생 중에는 거부합니다.

`Ctrl+C`는 프로그램 종료입니다. 마지막 목표의 움직임이 남을 수 있으며
자동 주차·모터 전원 해제·비상 정지를 수행하지 않습니다. 실제 정지와 전원 차단은
제조사의 하드웨어 절차를 따르십시오.

## 5. 데이터 수집

README의 `lerobot-record` 명령을 사용합니다. action/state는 각각 14차원이며
관절은 도(degree), 그리퍼는 폭(mm)입니다. 현재 검증 범위는 카메라 없는 한 에피소드입니다.
`--dataset.push_to_hub=false`로 로컬에 저장합니다.

여러 에피소드 저장 사이에는 watchdog이 작동할 수 있으므로, 첫 버전은
`num_episodes=1`로 사용합니다. 카메라를 추가할 수 있는 인터페이스는 구현됐지만
실제 카메라 동기화·영상 기록·GPU 학습은 별도 검증 대상입니다.

## 지원 및 검증 현황

다음은 버전 `0.1.0a1` 기준입니다. [검증 기록](VALIDATION.md)과
[실기 점검표](HARDWARE_ACCEPTANCE.md)에 결과를 기록합니다.

| 기능 | 현재 상태 |
| --- | --- |
| 단일·양팔 텔레오퍼레이션 | 구현됨 · mock 및 가상 CAN 검증 완료 |
| 14차원 데이터 수집·저장·불러오기 | 카메라 없는 단일 에피소드 검증 완료 |
| RGB 카메라 연결 | 인터페이스 구현됨 · 영상 기록과 실물 검증 예정 |
| 여러 에피소드 수집·중단 후 재개 | 라이프사이클 연동 구현 예정 |
| 정책 학습·데이터 재생·정책 실행 | 연동 절차 및 동작 검증 예정 |
| 실제 PiPER 양팔 동작 | 이 플러그인으로 실기 검증 예정 |

## 자주 만나는 거부 메시지

| 메시지 | 확인할 사항 |
| --- | --- |
| `Motion is disabled` | 실기 점검 후 `--robot.allow_motion=true`를 명시했는지 확인 |
| `missing frames` | 해당 장치의 실제 역할·전원·CAN 포트·필수 CAN ID 확인 |
| `not in CAN_CTRL` | 교시 기록 종료와 실제 제어 모드 확인. LED OFF만으로 충분하지 않을 수 있음 |
| `startup alignment` | 사람이 안전한 절차로 두 팔의 자세를 맞춘 뒤 새 세션 시작 |
| `outside [...]` | 단위·관절 모델·측정된 그리퍼 보정값 확인 |
| `target changes too quickly` | 손 조작을 늦추거나 검증된 한도에서 명시 설정. 목표를 자동 잘라 기록하지 않음 |
| `stale frame` / `timed out` | CAN 상태·컴퓨터 부하·입력 중단 원인 확인 후 새 세션 시작 |
| `already held` | 다른 플러그인 인스턴스가 해당 CAN 장치를 사용 중 |

오류가 나면 원인을 확인한 뒤 새 프로세스를 시작합니다. 자동 재구동하지 않습니다.
그리퍼의 `homing_status=False`만으로 영점 재설정이 필요하다고 판단하지 않습니다.
