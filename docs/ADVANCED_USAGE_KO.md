# 기본 LeRobot 옵션으로 실행

[빠른 시작](QUICKSTART_KO.md)과 같은 표준 LeRobot CLI를 사용합니다.
`lerobot-teleoperate`, `lerobot-record`, `lerobot-train`, `lerobot-replay`,
`lerobot-rollout`에 장치 타입과 포트·카메라·데이터셋·정책 옵션을 직접 전달합니다.
이 플러그인은 로봇·리더 장치 타입을 등록합니다.

| 구성 | 로봇 타입 | 리더 타입 |
| --- | --- | --- |
| 단일 쌍 | `piper_v3_follower` | `piper_v3_leader` |
| 양팔 | `bi_piper_v3_follower` | `bi_piper_v3_leader` |

단일 쌍은 `--robot.port`·`--teleop.port`, 양팔은 각각 `left_port`·`right_port`를 사용합니다.
아래 명령은 설치와 CAN 설정을 마친 뒤 저장소 폴더에서 Python 환경을 활성화하고 실행합니다.
예제는 플러그인 `0.3.0`, LeRobot `0.7.0`, PiPER SDK `0.7.0a1`을 기준으로 합니다.

## 양팔 텔레옵

```bash
lerobot-teleoperate \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --teleop.type=bi_piper_v3_leader \
  --teleop.id=piper_bimanual_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --fps=30
```

양팔 14개 목표를 한 LeRobot 장치의 입력으로 처리하므로 텔레옵 프로세스 하나를 실행합니다.
`--robot.allow_motion=true`가 실제 목표 전송을 허용합니다. 실행 전 리더와 팔로워의
시작 자세를 맞추십시오. `event_hold`는 첫 완전한 입력 후 리더가 조용하면 마지막 목표를
유지합니다. 첫 입력을 기다릴 때는 지지한 리더를 각각 조금 움직입니다. 예제의 연결 대기 시간은
`--teleop.connect_timeout_s=60`입니다.

## 양팔과 카메라 수집

먼저 `lerobot-find-cameras opencv`로 카메라를 확인하고, 출력의 실제 **`Id`** 값을
`index_or_path`에 넣습니다. 아래의 `0`은 예시이며 목록에서 몇 번째인지와 다를 수 있습니다.

```bash
lerobot-record \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.command_timeout_action=pause \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.id=piper_bimanual_leader \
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
  --dataset.push_to_hub=false \
  --dataset.no_stamp=true \
  --dataset.streaming_encoding=true \
  --dataset.encoder_threads=2 \
  --play_sounds=false
```

재정리 구간에도 **텔레옵은 계속되며 프레임만 저장하지 않습니다.** `n`은 다음 단계,
`r`은 현재 에피소드 재수집, `q`는 저장 마무리와 종료입니다.
새 작업은 `--dataset.repo_id`와 `--dataset.root`를 함께 바꿉니다.

### 같은 데이터셋에 에피소드 추가

기존 데이터셋의 카메라·장치·작업 설정을 유지하고 `--resume=true`를 지정합니다.
`--dataset.num_episodes=5`는 기존 수량에 **5개를 추가**한다는 뜻입니다.

```bash
lerobot-record \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.command_timeout_action=pause \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.id=piper_bimanual_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --dataset.repo_id=local/demo01 \
  --dataset.root=local_data/demo01 \
  --dataset.single_task="양손으로 물체 옮기기" \
  --dataset.fps=30 \
  --dataset.num_episodes=5 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.push_to_hub=false \
  --dataset.no_stamp=true \
  --dataset.streaming_encoding=true \
  --dataset.encoder_threads=2 \
  --play_sounds=false \
  --resume=true
```

### 카메라 추가

```bash
lerobot-find-cameras opencv
```

수집 명령의 `--robot.cameras` 옵션을 다음처럼 바꿉니다. `0`, `2`, `4`는 예시이므로
검색 결과의 실제 `Id`와 장치가 지원하는 해상도·FPS에 맞춰 변경하십시오.

```bash
--robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30},"left_wrist":{"type":"opencv","index_or_path":2,"width":640,"height":480,"fps":30},"right_wrist":{"type":"opencv","index_or_path":4,"width":640,"height":480,"fps":30}}'
```

위 옵션은 전체 `lerobot-record` 명령에 넣습니다. 카메라 이름은 데이터셋과 학습·정책 실행에서
일치시킵니다. 정책 실행에도 같은 이름과 해상도의 `--robot.cameras` 옵션을 사용합니다.
단순 텔레옵에는 카메라가 필수가 아닙니다. 영상 없는 관절 데이터만 수집하려면
`--robot.cameras='{}'`를 지정합니다.

## ACT 학습

`--output_dir`에는 아직 존재하지 않는 새 학습 폴더를 지정합니다.
아래 명령은 로컬 데이터셋으로 학습하며 하드웨어에 연결하지 않습니다.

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
  --num_workers=4 \
  --steps=100000 \
  --env_eval_freq=0 \
  --trackio.enable=false
```

CUDA가 준비된 학습 PC에서는 `--policy.device=cpu`를 `--policy.device=cuda`로 바꿉니다.
기본 학습은 100,000단계이며 데이터와 학습 결과를 보고 조정합니다.
프로세스 간 데이터 로딩이 제한된 환경은 `--num_workers=0`으로 실행할 수 있습니다.
저장된 체크포인트는 `outputs/train/demo01_act/checkpoints/last/pretrained_model`에서 확인합니다.

## 저장한 에피소드 재생

로봇의 시작 자세를 해당 에피소드 첫 목표에 맞춘 뒤 실행합니다.

```bash
lerobot-replay \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --dataset.repo_id=local/demo01 \
  --dataset.root=local_data/demo01 \
  --dataset.episode=0 \
  --dataset.fps=30 \
  --play_sounds=false
```

위 명령은 `local_data/demo01`의 0번 에피소드를 재생합니다. 다른 에피소드는
`--dataset.episode=1`처럼 바꿉니다. 재생은 실제 팔로워를 움직이며 리더는 사용하지 않습니다.
데이터의 관절 단위(도), 그리퍼 단위(mm), 좌우 채널과 장비 구성이 일치해야 합니다.

## 학습한 정책 실행

학습 때 사용한 카메라 이름·해상도를 `--robot.cameras`에 지정하고,
실제 카메라 `Id`와 팔로워 포트를 맞춥니다. 실행 전 첫 목표와 현재 자세를 확인합니다.

```bash
lerobot-rollout \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --policy.path=outputs/train/demo01_act/checkpoints/last/pretrained_model \
  --strategy.type=base \
  --inference.type=sync \
  --device=cpu \
  --fps=30 \
  --duration=10 \
  --task="양손으로 물체 옮기기" \
  --return_to_initial_position=false \
  --play_sounds=false
```

위 명령은 ACT 마지막 체크포인트를 CPU에서 10초 실행합니다.
GPU 정책 실행은 `--device=cuda`, 실행 시간 변경은 `--duration` 값을 사용합니다.
학습 명령의 GPU 옵션 `--policy.device`와 정책 실행 명령의 `--device`를 구분하십시오.

`--return_to_initial_position=false`는 종료 시 자동 복귀를 끕니다.
드라이버의 자세·속도·피드백 제한은 정책 실행에도 적용됩니다.
학습 완료가 작업 성공이나 충돌 없는 동작을 뜻하지는 않습니다.

## PiPER에 적용되는 설정

| 옵션 | 의미 |
| --- | --- |
| `--robot.allow_motion=true` | 명시적으로 실제 목표 전송을 허용 |
| `--robot.allow_mode_transition=true` | 허용된 정지 상태에서 STANDBY → CAN_CTRL 전환 확인 |
| `--teleop.leader_input_mode=event_hold` | 완전한 첫 입력 후 리더 무송신 중 마지막 목표 유지 |
| `--teleop.connect_timeout_s=60` | 연결 시 첫 완전한 리더 입력을 최대 60초 대기 |
| `--robot.command_timeout_action=pause` | 기록 중 호출 공백은 목표 전송 중지 후 새 입력에서 자세 재검사 |

필요한 경우 위 텔레옵 명령에 `--robot.allow_mode_transition=true`를 추가합니다.
기본값은 모드 전환을 허용하지 않으며, 연결만으로 역할·영점을 변경하지 않습니다.

기록 명령의 `pause`는 저장·인코딩 등의 호출 공백이 명령 기한을 넘으면 새 목표 전송을 중지합니다.
새 입력은 최신 피드백과 양팔 시작 자세 검사를 다시 통과해야 합니다. 피드백·모드·모터 오류
검사는 계속되며, 이미 발생한 오류를 해제하지 않습니다. 일반 텔레옵·재생·정책 실행은 기본
`command_timeout_action=fault`를 사용합니다. 상세 계약은 [런타임 동작](SAFETY.md)에 있습니다.

이 플러그인은 제조사 영점을 사용합니다. `Ctrl+C`는 프로그램 종료이며 하드웨어 비상정지,
토크 해제 또는 홈 복귀를 수행하지 않습니다. 이미 수락된 동작은 계속될 수 있습니다.

## 설정 파일 사용 (선택)

같은 옵션을 파일로 관리하려면 저장소의 `configs/*.json`을 LeRobot의 기본
`--config_path` 옵션으로 사용할 수 있습니다. 위 명령에 필요한 파일은 아니며 별도 실행 도구도
필요하지 않습니다. 장치 포트·카메라 `Id`·데이터 경로를 설치 환경에 맞춥니다.
동작을 실행하는 프리셋은 `allow_motion=false`로 저장되어 있으므로 실행할 때 명시적으로 허용합니다.

```bash
lerobot-teleoperate --config_path=configs/teleop.json --robot.allow_motion=true
lerobot-record --config_path=configs/record.json --robot.allow_motion=true
lerobot-train --config_path=configs/train_act.json
lerobot-replay --config_path=configs/replay.json --robot.allow_motion=true
lerobot-rollout --config_path=configs/rollout.json --robot.allow_motion=true
```

[공식 모방학습 문서](https://github.com/huggingface/lerobot/blob/v0.7.0/docs/source/il_robots.mdx) ·
[장치·데이터 규격](DATA_AND_API.md) · [이전 전용 도구](LEGACY_WORKFLOWS_KO.md)
