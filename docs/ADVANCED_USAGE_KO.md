# 기본 LeRobot 옵션으로 실행

[빠른 시작](QUICKSTART_KO.md)의 JSON은 아래 옵션을 저장해 둔 파일입니다.
LeRobot에 설치된 `lerobot-teleoperate`, `lerobot-record`, `lerobot-train`을 그대로 실행합니다.
이 플러그인은 로봇·리더 장치 타입을 등록합니다.

| 구성 | 로봇 타입 | 리더 타입 |
| --- | --- | --- |
| 단일 쌍 | `piper_v3_follower` | `piper_v3_leader` |
| 양팔 | `bi_piper_v3_follower` | `bi_piper_v3_leader` |

단일 쌍은 `robot.port`·`teleop.port`, 양팔은 각각 `left_port`·`right_port`를 사용합니다.
아래 명령은 저장소 폴더에서 Python 환경을 활성화한 뒤 실행합니다.

## 양팔 텔레옵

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

두 개의 텔레옵 프로세스를 따로 실행하지 않습니다. 양팔 14개 목표가 한 LeRobot 장치의
입력으로 처리됩니다. `event_hold`의 첫 입력을 기다리면 지지한 리더를 각각 조금 움직입니다.

## 양팔과 카메라 수집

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
  --dataset.repo_id=local/demo01 \
  --dataset.root=local_data/demo01 \
  --dataset.single_task="양손으로 물체 옮기기" \
  --dataset.fps=30 \
  --dataset.num_episodes=10 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.no_stamp=true \
  --dataset.push_to_hub=false \
  --dataset.streaming_encoding=true \
  --dataset.encoder_threads=2 \
  --play_sounds=false
```

같은 설정은 `lerobot-record --config_path configs/record.json --robot.allow_motion=true`로 실행합니다.
재정리 구간에도 텔레옵은 계속됩니다. `n`은 다음 단계, `r`은 현재 에피소드 재수집,
`q`는 저장 마무리와 종료입니다. 같은 데이터셋에 추가할 때는 `--resume=true`와
추가할 `--dataset.num_episodes`를 지정합니다.

### 카메라 추가

```bash
lerobot-find-cameras opencv
```

예를 들어 `configs/record.json`의 `robot.cameras`를 다음처럼 지정합니다.
실제 장치 번호·해상도·대역폭에 맞춰 변경하십시오.

```json
{
  "front": {"type": "opencv", "index_or_path": 0, "width": 640, "height": 480, "fps": 30},
  "left_wrist": {"type": "opencv", "index_or_path": 2, "width": 640, "height": 480, "fps": 30},
  "right_wrist": {"type": "opencv", "index_or_path": 4, "width": 640, "height": 480, "fps": 30}
}
```

카메라 이름은 데이터셋과 학습·정책 실행에서 일치시킵니다.
단순 텔레옵에는 카메라가 필수가 아닙니다. 영상 없는 관절 데이터만 수집하려면
기록 설정의 `robot.cameras`를 `{}`로 변경합니다.

## ACT 학습

```bash
lerobot-train \
  --dataset.repo_id=local/demo01 \
  --dataset.root=local_data/demo01 \
  --dataset.video_backend=pyav \
  --policy.type=act \
  --policy.device=cpu \
  --policy.push_to_hub=false \
  --output_dir=outputs/train/demo01_act \
  --batch_size=8 \
  --steps=100000 \
  --env_eval_freq=0 \
  --trackio.enable=false
```

CUDA가 준비된 학습 PC에서는 `--policy.device=cuda`를 사용합니다.
기본 학습은 100,000단계이며 작업 성능을 보장하는 횟수는 아닙니다. 데이터와 학습 결과를 보고 조정합니다.
프로세스 간 데이터 로딩이 제한된 환경은 `--num_workers=0`으로 실행할 수 있습니다.
저장된 체크포인트는 `outputs/train/demo01_act/checkpoints/last/pretrained_model`에서 확인합니다.

## 저장한 에피소드 재생

로봇의 시작 자세를 해당 에피소드 첫 목표에 맞춘 뒤 실행합니다.

```bash
lerobot-replay --config_path configs/replay.json --robot.allow_motion=true
```

기본값은 `local_data/demo01`의 0번 에피소드입니다. 다른 에피소드는
`--dataset.episode=1`처럼 바꿉니다. 재생은 실제 팔로워를 움직이며 리더는 사용하지 않습니다.
데이터의 관절 단위(도), 그리퍼 단위(mm), 좌우 채널과 장비 구성이 일치해야 합니다.

## 학습한 정책 실행

학습 때 사용한 카메라 이름·해상도와 포트를 `configs/rollout.json`에 맞추고 실행합니다.

```bash
lerobot-rollout --config_path configs/rollout.json --robot.allow_motion=true
```

기본 예제는 ACT 마지막 체크포인트를 CPU에서 10초 실행합니다.
GPU 정책 실행은 `--device=cuda`, 기간 변경은 `--duration=10`처럼 지정합니다.
학습 명령의 GPU 옵션 `--policy.device`와 정책 실행 명령의 `--device`를 구분하십시오.

예제에는 `return_to_initial_position=false`를 지정해 자동 복귀를 끕니다.
실행 전 첫 목표와 현재 자세를 확인하며, 드라이버의 자세·속도·피드백 제한은 계속 적용됩니다.
학습 완료가 작업 성공이나 충돌 없는 동작을 뜻하지는 않습니다.

## PiPER에 적용되는 설정

| 옵션 | 의미 |
| --- | --- |
| `robot.allow_motion=true` | 명시적으로 실제 목표 전송을 허용 |
| `robot.allow_mode_transition=true` | 허용된 상태에서 STANDBY → CAN_CTRL 전환 확인 |
| `teleop.leader_input_mode=event_hold` | 완전한 첫 입력 후 리더 무송신 중 마지막 목표 유지 |
| `robot.command_timeout_action=pause` | 기록 중 호출 공백은 목표 전송 중지 후 새 입력에서 자세 재검사 |

일반 텔레옵·재생·정책 실행은 기본 `command_timeout_action=fault`를 사용합니다.
`pause`도 명령 기한을 검사하며 피드백·모드·모터 오류 검사를 유지합니다.
이미 발생한 피드백 오류를 해제하지 않습니다. 상세 계약은 [런타임 동작](SAFETY.md)에 있습니다.

이 플러그인은 제조사 영점을 사용하며 연결 시 역할·영점·복귀 자세를 자동 변경하지 않습니다.
`Ctrl+C`는 하드웨어 정지·토크 해제를 대신하지 않습니다.

[공식 모방학습 문서](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/il_robots.mdx) ·
[장치·데이터 규격](DATA_AND_API.md) · [이전 전용 도구](LEGACY_WORKFLOWS_KO.md)
