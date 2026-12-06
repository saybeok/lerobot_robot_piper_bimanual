# LeRobot 명령과 옵션

이 가이드는 LeRobot **0.7.0**과 PiPER 플러그인 **0.3.0**을 사용합니다.
`lerobot-teleoperate`, `lerobot-record`, `lerobot-train`, `lerobot-replay`,
`lerobot-rollout`, `lerobot-find-cameras`는 LeRobot이 설치하는 명령입니다.
`bi_piper_v3_follower`, `bi_piper_v3_leader`와 PiPER 제어 옵션은 이 저장소의 플러그인이 등록합니다.

`conda activate piper_v3_plugin`으로 환경을 활성화하고 저장소 폴더에서 실행합니다.
기존 WeGo 환경의 `piper_leader`·`piper_follower`에는 이 가이드의 PiPER 옵션을 그대로 적용하지 않습니다.

## 명령별 도움말

장치·정책 타입을 지정하면 해당 타입의 세부 옵션이 함께 표시됩니다.
아래 명령은 도움말만 출력하며 로봇을 연결하거나 움직이지 않습니다.

```bash
lerobot-teleoperate --robot.type=bi_piper_v3_follower --teleop.type=bi_piper_v3_leader --help
lerobot-record --robot.type=bi_piper_v3_follower --teleop.type=bi_piper_v3_leader --help
lerobot-train --policy.type=act --help
lerobot-replay --robot.type=bi_piper_v3_follower --help
lerobot-rollout --robot.type=bi_piper_v3_follower --help
lerobot-find-cameras --help
```

명령 자체를 찾지 못하면 Python 환경을 확인합니다. PiPER 타입을 찾지 못하면
같은 환경에 이 플러그인이 설치되어 있는지 확인합니다.
설치·갱신 절차는 [Linux 설치](LINUX_STANDARD_KO.md)를 따릅니다.

## 필수 장치 설정

| 옵션 | 이 구성에서 지정하는 값 | 제공 코드 |
| --- | --- | --- |
| `--robot.type` | `bi_piper_v3_follower` | LeRobot 타입 선택 + PiPER 등록 타입 |
| `--robot.left_port` / `--robot.right_port` | `can_follower1` / `can_follower2` | PiPER 플러그인 |
| `--teleop.type` | `bi_piper_v3_leader` | LeRobot 타입 선택 + PiPER 등록 타입 |
| `--teleop.left_port` / `--teleop.right_port` | `can_leader1` / `can_leader2` | PiPER 플러그인 |
| `--robot.allow_motion=true` | 팔로워 목표 전송 허용 | PiPER 플러그인; 기본 `false` |

리더 옵션은 텔레옵과 시연 수집에서 사용합니다. 에피소드 재생·정책 실행에는 리더가 필요하지 않습니다.
단일 쌍은 `piper_v3_follower`·`piper_v3_leader`와 각각 `--robot.port`·`--teleop.port`를 사용합니다.
`--robot.id`와 `--teleop.id`는 선택 사항입니다. 이 플러그인은 제조사 캘리브레이션을 사용하므로
기본 예제에 별도 캘리브레이션 식별자를 지정하지 않습니다.

## 예제의 운용값

| 명령 | 옵션 | 지정하는 이유 |
| --- | --- | --- |
| 텔레옵·수집 | `--teleop.leader_input_mode=event_hold` | 정지 중 송신하지 않는 리더의 마지막 완전한 입력 유지 |
| 텔레옵·수집 | `--teleop.connect_timeout_s=60` | 지지한 리더를 각각 움직여 첫 입력을 보낼 시간 확보 |
| 텔레옵 | `--fps=30` | 텔레옵 주기를 30 FPS로 지정; 기본값은 60 |
| 수집 | `--robot.command_timeout_action=pause` | 저장 중 제어 호출 공백 이후 새 입력에서 자세를 다시 검사 |
| 수집 | `--robot.cameras` | 실제 카메라 Id·이름·해상도·FPS 지정 |
| 수집·학습·재생 | `--dataset.repo_id` / `--dataset.root` | 사용할 데이터셋 이름과 로컬 저장 경로 지정 |
| 수집 | `--dataset.single_task` | 기록할 작업 설명 지정 |
| 수집 | `--dataset.num_episodes=10` | 10개 수집; 추가 수집 예제는 5개 |
| 수집 | `--dataset.episode_time_s=20` / `--dataset.reset_time_s=10` | 에피소드 20초, 재정리 10초 |
| 수집 | `--dataset.push_to_hub=false` / `--dataset.no_stamp=true` | 자동 업로드를 끄고 지정한 데이터셋 이름 유지 |
| 추가 수집 | `--resume=true` | 기존 데이터셋에 지정한 개수만큼 추가 |
| 학습 | `--policy.type=act` / `--policy.device=cpu` | ACT와 실행 장치 선택; GPU 환경에서는 `cuda` 사용 |
| 학습 | `--dataset.video_backend=pyav` | 영상 디코더를 PyAV로 지정 |
| 학습 | `--policy.push_to_hub=false` / `--output_dir` | 자동 업로드를 끄고 새 학습 결과 폴더 지정 |
| 재생 | `--dataset.episode=0` | 재생할 에피소드 선택; 재생 주기는 저장된 데이터셋의 FPS 사용 |
| 정책 실행 | `--policy.path` / `--robot.cameras` | 체크포인트와 학습 때 사용한 카메라 구성 지정 |
| 정책 실행 | `--device=cpu` / `--duration=10` / `--task` | CPU에서 10초 실행하고 작업 설명 지정 |
| 정책 실행 | `--return_to_initial_position=false` | 종료 시 자동 복귀 끄기 |

수집은 기본 30 FPS입니다. ACT 학습은 기본 배치 크기 8, 데이터 로더 4개, 100,000단계를 사용합니다.
정책 실행은 기본 `base` 전략, `sync` 추론, 30 FPS입니다.
`--duration`을 생략한 정책 실행은 시간 제한이 없으며, 자동 복귀 기본값은 `true`입니다.

## 선택 옵션

다음 옵션은 필요한 경우 해당 전체 명령에 추가합니다.

| 적용 명령 | 추가할 옵션 | 기본값과 용도 |
| --- | --- | --- |
| 수집·재생·정책 실행 | `--play_sounds=false` | 기본 `true`; 음성 안내 끄기 |
| 수집 | `--dataset.streaming_encoding=true` | 기본 `false`; PNG 저장 후 인코딩 대신 촬영 중 인코딩 사용 |
| 수집 | `--dataset.encoder_threads=2` | 기본 자동 선택; 인코더당 스레드 수 제한 |
| 수집 | `--dataset.fps=30` | 기본 30; 수집 주기를 바꿀 때 지정 |
| 학습 | `--steps`, `--batch_size`, `--num_workers` | 학습량·메모리·CPU 환경에 맞춰 기본값 변경 |
| 텔레옵·수집 | `--robot.allow_mode_transition=true` | 기본 `false`; 허용된 정지 상태에서 CAN 제어 모드로 전환 |

수집 종료 후에는 영상 인코딩과 저장이 끝나 터미널 프롬프트가 돌아올 때까지 기다립니다.
Linux 음성 안내는 `spd-say`를 사용합니다. 해당 도구가 없다는 경고가 나오거나 음성이 필요 없으면
`--play_sounds=false`를 추가합니다.
모드 전환 전에는 교시 기록을 종료하고 로봇을 지지하십시오.

## 참고 코드와 공식 문서

- [LeRobot 0.7.0 CLI 등록](https://github.com/huggingface/lerobot/blob/v0.7.0/pyproject.toml)
- [LeRobot 0.7.0 설정 API](https://huggingface.co/docs/lerobot/v0.7.0/api/configs)
- [LeRobot 0.7.0 정책 실행](https://huggingface.co/docs/lerobot/v0.7.0/inference)
- [LeRobot 0.7.0 수집 설정](https://github.com/huggingface/lerobot/blob/v0.7.0/src/lerobot/configs/dataset.py)
- [LeRobot 0.7.0 에피소드 재생](https://github.com/huggingface/lerobot/blob/v0.7.0/src/lerobot/scripts/lerobot_replay.py)
- [LeRobot 0.7.0 카메라 검색](https://github.com/huggingface/lerobot/blob/v0.7.0/src/lerobot/scripts/lerobot_find_cameras.py)
- [PiPER 장치 타입·옵션 정의](../src/lerobot_robot_piper_v3/devices.py)
- [PiPER 동작 및 정지 안내](SAFETY.md)
