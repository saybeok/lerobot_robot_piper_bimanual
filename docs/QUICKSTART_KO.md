# PiPER 양팔 운용 절차

[설치](LINUX_STANDARD_KO.md)를 마친 뒤 저장소 폴더에서 실행합니다.
장치, 포트, 카메라와 데이터셋을 LeRobot 명령의 옵션으로 직접 지정합니다.
양팔은 하나의 장치로 등록되어 한 프로세스에서 텔레옵하고 한 데이터셋에 함께 기록합니다.

## 1. 환경과 시작 자세

```bash
conda activate piper_v3_plugin
cd ~/lerobot_robot_piper_bimanual
ip -br link show type can
```

네 CAN이 `UP`인지 확인합니다. 동일 CAN을 사용하는 다른 ROS 노드·GUI·SDK 예제를 종료하고,
리더 1 ↔ 팔로워 1, 리더 2 ↔ 팔로워 2의 시작 자세와 그리퍼 폭을 맞춥니다.
기본 시작 허용 오차는 관절당 5도·그리퍼 5 mm입니다. 시작 전 최대한 가깝게 맞추십시오.

아래 명령은 정지 중 송신하지 않는 리더에 맞춰 `--teleop.leader_input_mode=event_hold`를 지정합니다.
시작 안내 뒤 지지한 리더를 한 대씩 조금 움직여 첫 입력을 보냅니다. 두 리더를 확인할 때까지
최대 60초 기다립니다. 정지 중에는 마지막 입력을 유지하며, 무송신만으로 리더의 전원·연결 상태를
판별하지 않습니다. [리더 입력 상세](LEADER_INPUT.md)를 참고하십시오.

## 2. 양팔 텔레오퍼레이션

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

왼쪽은 리더 1 → 팔로워 1, 오른쪽은 리더 2 → 팔로워 2입니다. 작은 움직임으로 각 쌍과
그리퍼를 확인합니다. 종료는 `Ctrl+C`입니다.

`--robot.allow_motion=true`는 실제 동작을 허용합니다. `Ctrl+C`는 프로그램 종료이며
이미 전달된 목표 취소·토크 해제·자동 복귀를 수행하지 않습니다. 하드웨어 정지 방법을 준비하십시오.

팔로워가 CAN 제어 모드가 아니면 교시 기록을 종료하고 장비를 지지한 뒤
위 명령에 `--robot.allow_mode_transition=true`를 추가합니다. 허용된 상태에서 STANDBY → CAN_CTRL 전환을
확인하며, 진행 중인 교시 기록을 강제로 해제하지 않습니다.

## 3. 영상 수집용 카메라 설정

영상 수집에 사용할 카메라를 검색하고 실제 장치 `Id`와 지원 해상도를 확인합니다.

```bash
lerobot-find-cameras opencv
```

검색 결과의 `Id`와 `outputs/captured_images/`에 저장된 이미지를 확인합니다.
`Camera #0` 같은 목록 번호와 실제 장치 `Id`를 구분하십시오.
다음 수집 명령의 `--robot.cameras` 안에서 `index_or_path`를 사용할 카메라의 `Id`로 바꿉니다.
예제는 0번 카메라, RGB 640 × 480, 30 FPS입니다. 해상도와 FPS는 해당 카메라의 지원값을 사용합니다.
여러 카메라는 같은 인수 안에 `left_wrist`, `right_wrist`처럼 고유 이름으로 추가합니다.
[카메라 추가 예제](ADVANCED_USAGE_KO.md#카메라-추가)를 참고하십시오.

## 4. 양팔과 영상 수집

텔레옵 프로그램을 종료하고 작업물과 시작 자세를 준비한 뒤 실행합니다.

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

| 수집 항목 | 설정값 |
| --- | --- |
| `--dataset.repo_id` | `local/bimanual_pick_place` |
| `--dataset.root` | `local_data/bimanual_pick_place` |
| `--dataset.single_task` | `Pick up the box with both arms and place it in the target area.` |
| 수집 주기 | 기본 30 FPS |
| `--dataset.num_episodes` | 10 |
| `--dataset.episode_time_s` | 20초 |
| `--dataset.reset_time_s` | 10초 |
| `--dataset.push_to_hub` | `false` — 로컬 저장 |

예제 작업 이름은 `bimanual_pick_place`이며, `single_task`에는 실제 수집할 동작을 영어 문장으로 적습니다.
새 작업을 수집할 때는 데이터셋 이름·저장 폴더·작업 설명을 함께 바꿉니다.

장치 연결 후 바로 수집합니다. Enter를 기다리지 않습니다.
음성 안내는 기본으로 켜집니다. 소리를 끄거나 인코딩 방식을 조정하려면
[선택 옵션](CLI_REFERENCE_KO.md#선택-옵션)을 참고하십시오.
**재정리 시간에도 리더 입력에 따라 팔로워가 움직입니다.** 그 시간에는 프레임을 저장하지 않습니다.

| 키 | 기능 |
| --- | --- |
| `→` 또는 `n` | 현재 에피소드 또는 재정리 시간을 끝내고 다음 단계로 진행 |
| `←` 또는 `r` | 현재 에피소드를 버리고 다시 수집 |
| `Esc` 또는 `q` | 수집 세션을 끝내고 저장 마무리 |

정상 종료는 `q`를 사용합니다. `Ctrl+C`로 중단하면 이미 저장한 에피소드는 남지만
진행 중 에피소드 저장은 보장하지 않습니다. 수집·재수집·이어서 수집은 기본 LeRobot 동작을 따릅니다.
종료 후 영상 인코딩과 저장을 마쳐 터미널 프롬프트가 돌아올 때까지 기다립니다.

파일 저장처럼 제어 호출이 끊기는 동안에는 새 목표 전송을 멈추고 피드백 감시를 유지합니다.
다시 입력이 들어오면 현재 팔로워 자세와의 시작 오차를 검사합니다. 저장 중 리더만 크게 옮기면
다음 에피소드가 자세 불일치로 중단될 수 있으므로, 재정리 단계의 텔레옵으로 자세를 맞추십시오.
위 명령의 `--robot.command_timeout_action=pause`가 이 동작을 지정합니다.

### 새 작업 수집

위 수집 명령에서 다음 세 옵션의 값을 바꿉니다. 아래는 **바꿀 인수**이며 단독 실행 명령이 아닙니다.

```bash
--dataset.repo_id=local/bimanual_handover \
--dataset.root=local_data/bimanual_handover \
--dataset.single_task="Pass the block from the left gripper to the right gripper."
```

`--dataset.num_episodes=20`처럼 수집 개수도 지정할 수 있습니다.
`--dataset.no_stamp=true`이므로 이름에 시간이 자동으로 붙지 않습니다.
새 수집에는 아직 존재하지 않는 저장 폴더를 사용합니다. 기존 데이터는 삭제하지 않습니다.

### 같은 데이터셋에 5개 추가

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
  --dataset.num_episodes=5 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.push_to_hub=false \
  --dataset.no_stamp=true \
  --resume=true
```

`--dataset.num_episodes`는 **이번에 추가할 개수**입니다.
기존 수집과 같은 포트·카메라·FPS·작업 설정을 사용합니다.

## 5. 데이터 확인과 ACT 학습

`local_data/bimanual_pick_place`의 `meta/`, `data/`, `videos/`를 확인합니다.
`observation.state`와 `action`은 각각 양팔 14개 값이며, `observation.images.front`에 영상이 저장됩니다.
영상·동작·작업 설명이 맞는지 확인한 뒤 학습합니다.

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

CUDA 환경이 준비되었다면 위 명령의 `--policy.device=cpu`를 `--policy.device=cuda`로 바꿉니다.
기본 학습은 100,000단계이며 배치 크기는 8입니다.
출력은 `outputs/train/bimanual_pick_place_act`이며, 학습은 로봇을 움직이지 않습니다.
새 학습에는 아직 존재하지 않는 `--output_dir` 경로를 지정합니다. 이미 만들어진 폴더는 비어 있어도 사용할 수 없습니다.
데이터셋을 바꾸면 `--dataset.repo_id`와 `--dataset.root`도 수집할 때의 값에 맞춥니다.

체크포인트는 `outputs/train/bimanual_pick_place_act/checkpoints/last/pretrained_model`에서 확인합니다.

## 문제 해결

| 증상 | 조치 |
| --- | --- |
| `lerobot-*` 명령이 없음 | 저장소에서 `source .piper/activate.sh` 실행 |
| 장치 타입이 없음 | 같은 환경에 플러그인 설치 여부 확인, [설치](LINUX_STANDARD_KO.md) 참고 |
| CAN 포트가 없음 | USB 위치·라벨·재부팅 여부 확인, [CAN 설정](CAN_SETUP_KO.md) 참고 |
| 리더 첫 입력을 기다림 | 수신 준비 안내 뒤 지지한 리더를 각각 조금 움직임 |
| 시작 또는 저장 후 자세 불일치 | 리더·팔로워 자세를 맞춘 뒤 다시 실행 |
| 팔로워 CAN 제어 모드가 아님 | 교시 기록 종료 후 아래 모드 전환 명령 실행 |
| 카메라를 열 수 없음 | 검색 결과의 `Id`와 `--robot.cameras`의 번호·해상도 확인 |
| 데이터 폴더가 이미 있음 | 추가 수집은 `--resume=true`, 새 작업은 새 `--dataset.repo_id`와 `--dataset.root` |

교시 기록을 종료하고 로봇을 지지한 뒤 실행합니다.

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
  --fps=30 \
  --robot.allow_mode_transition=true
```

[CLI 옵션](CLI_REFERENCE_KO.md) · [옵션과 추가 기능](ADVANCED_USAGE_KO.md) · [데이터 규격](DATA_AND_API.md) · [공식 참고자료](REFERENCES_KO.md)
