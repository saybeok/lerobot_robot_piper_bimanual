# PiPER 양팔 빠른 시작

[설치](LINUX_STANDARD_KO.md)를 마친 뒤 기본 LeRobot 명령으로 사용합니다.
양팔은 하나의 장치로 등록되어 한 프로세스에서 텔레옵하고 한 데이터셋에 함께 기록합니다.

## 1. 환경과 시작 자세

```bash
cd ~/lerobot_robot_piper_bimanual
source .piper/activate.sh
ip -br link show type can
```

네 CAN이 `UP`인지 확인합니다. 동일 CAN을 사용하는 다른 ROS 노드·GUI·SDK 예제를 종료하고,
리더 1 ↔ 팔로워 1, 리더 2 ↔ 팔로워 2의 시작 자세와 그리퍼 폭을 맞춥니다.
기본 시작 허용 오차는 관절당 5도·그리퍼 5 mm입니다. 시작 전 최대한 가깝게 맞추십시오.

기본 설정은 정지 중 송신하지 않는 리더를 위한 `leader_input_mode=event_hold`입니다.
시작 안내 뒤 지지한 리더를 한 대씩 조금 움직여 첫 입력을 보냅니다. 두 리더를 확인할 때까지
최대 60초 기다립니다. 정지 중에는 마지막 입력을 유지하며, 무송신만으로 리더의 전원·연결 상태를
판별하지 않습니다. [리더 입력 상세](LEADER_INPUT.md)를 참고하십시오.

## 2. 양팔 텔레옵

```bash
lerobot-teleoperate --config_path configs/teleop.json --robot.allow_motion=true
```

왼쪽은 리더 1 → 팔로워 1, 오른쪽은 리더 2 → 팔로워 2입니다. 작은 움직임으로 각 쌍과
그리퍼를 확인합니다. 종료는 `Ctrl+C`입니다.

`--robot.allow_motion=true`는 실제 동작을 허용합니다. `Ctrl+C`는 프로그램 종료이며
이미 전달된 목표 취소·토크 해제·자동 복귀를 수행하지 않습니다. 하드웨어 정지 방법을 준비하십시오.

팔로워가 CAN 제어 모드가 아니면 교시 기록을 종료하고 장비를 지지한 뒤
`--robot.allow_mode_transition=true`를 추가합니다. 허용된 상태에서 STANDBY → CAN_CTRL 전환을
확인하며, 진행 중인 교시 기록을 강제로 해제하지 않습니다.

## 3. 카메라 확인

```bash
lerobot-find-cameras opencv
```

검색 결과의 `Id`와 `outputs/captured_images`에 저장된 이미지를 확인합니다.
`Camera #0` 같은 목록 번호와 실제 장치 `Id`를 구분하십시오.
`configs/record.json`의 `robot.cameras.front.index_or_path`에 사용할 카메라의 `Id`를 입력합니다.
기본값은 0번 카메라, RGB 640 × 480, 30 FPS입니다. 여러 카메라는 같은 `cameras` 객체에
`left_wrist`, `right_wrist`처럼 고유 이름으로 추가합니다.
[카메라 옵션 예제](ADVANCED_USAGE_KO.md#카메라-추가)를 참고하십시오.

## 4. 양팔과 영상 수집

```bash
lerobot-record --config_path configs/record.json --robot.allow_motion=true
```

| 기본 설정 | 값 |
| --- | --- |
| 데이터셋 이름 | `local/demo01` |
| 저장 폴더 | `local_data/demo01` |
| 작업 설명 | `양손으로 물체 옮기기` |
| 기록 | 30 FPS, 에피소드당 20초, 10개 |
| 재정리 시간 | 에피소드 사이 10초 |
| 업로드 | 사용 안 함 (`dataset.push_to_hub=false`) |

시작 후 바로 수집합니다. Enter를 기다리지 않습니다.
**재정리 시간에도 리더 입력에 따라 팔로워가 움직입니다.** 그 시간에는 프레임을 저장하지 않습니다.

| 키 | 기능 |
| --- | --- |
| `→` 또는 `n` | 현재 에피소드 또는 재정리 시간을 끝내고 다음 단계로 진행 |
| `←` 또는 `r` | 현재 에피소드를 버리고 다시 수집 |
| `Esc` 또는 `q` | 수집 세션을 끝내고 저장 마무리 |

정상 종료는 `q`를 사용합니다. `Ctrl+C`로 중단하면 이미 저장한 에피소드는 남지만
진행 중 에피소드 저장은 보장하지 않습니다. 수집·재수집·이어서 수집은 기본 LeRobot 동작을 따릅니다.

파일 저장처럼 제어 호출이 끊기는 동안에는 새 목표 전송을 멈추고 피드백 감시를 유지합니다.
다시 입력이 들어오면 현재 팔로워 자세와의 시작 오차를 검사합니다. 저장 중 리더만 크게 옮기면
다음 에피소드가 자세 불일치로 중단될 수 있으므로, 재정리 단계의 텔레옵으로 자세를 맞추십시오.
이는 기록 설정의 `robot.command_timeout_action=pause` 동작입니다.

### 작업·에피소드 수 변경

설정 파일의 값을 바꾸거나 기본 LeRobot 옵션으로 덮어씁니다.

```bash
lerobot-record --config_path configs/record.json \
  --robot.allow_motion=true \
  --dataset.single_task="양손으로 상자 옮기기" \
  --dataset.num_episodes=20
```

새 데이터셋은 `dataset.repo_id`와 `dataset.root`를 함께 바꿉니다.
기본값은 `dataset.no_stamp=true`이므로 이름에 시간이 자동으로 붙지 않습니다.
이미 있는 폴더는 새 수집으로 덮어쓰지 않습니다.

### 이어서 수집

```bash
lerobot-record --config_path configs/record.json \
  --robot.allow_motion=true --resume=true --dataset.num_episodes=5
```

`dataset.num_episodes`는 **이번에 추가할 개수**입니다. 같은 포트·카메라·FPS·작업 설정을 사용합니다.

## 5. 데이터 확인과 ACT 학습

`local_data/demo01`의 `meta/`, `data/`, `videos/`를 확인합니다.
`observation.state`와 `action`은 양팔 14개 값이며, `observation.images.front`에 영상이 저장됩니다.
영상·동작·작업 설명이 맞는지 확인한 뒤 학습합니다.

```bash
lerobot-train --config_path configs/train_act.json
```

기본값은 CPU입니다. CUDA 환경이 준비되었다면 `--policy.device=cuda`를 추가합니다.
출력은 `outputs/train/demo01_act`이며, 학습은 로봇을 움직이지 않습니다.
새 학습에는 아직 존재하지 않는 출력 경로를 지정합니다. 이미 만들어진 폴더는 비어 있어도 사용할 수 없습니다.
데이터셋을 바꾸면 학습 설정의 `dataset.repo_id/root`도 함께 바꿉니다.

## 문제 해결

| 증상 | 확인 |
| --- | --- |
| `lerobot-*` 명령이 없음 | 저장소에서 `source .piper/activate.sh` 실행 |
| 장치 타입이 없음 | 같은 환경에 플러그인 설치 여부 확인, [설치](LINUX_STANDARD_KO.md) 참고 |
| CAN 포트가 없음 | USB 위치·라벨·재부팅 여부 확인, [CAN 설정](CAN_SETUP_KO.md) 참고 |
| 리더 첫 입력을 기다림 | 수신 준비 안내 뒤 지지한 리더를 각각 조금 움직임 |
| 시작 또는 저장 후 자세 불일치 | 리더·팔로워 자세를 맞춘 뒤 다시 실행 |
| 팔로워 CAN 제어 모드가 아님 | 교시 기록 종료 후 `--robot.allow_mode_transition=true` 검토 |
| 카메라를 열 수 없음 | `lerobot-find-cameras opencv`와 `record.json`의 장치 번호·해상도 확인 |
| 데이터 폴더가 이미 있음 | 이어서 수집은 `--resume=true`, 새 작업은 새 `repo_id/root` |

[옵션을 직접 지정하는 예제](ADVANCED_USAGE_KO.md) · [데이터 규격](DATA_AND_API.md) · [공식 참고자료](REFERENCES_KO.md)
