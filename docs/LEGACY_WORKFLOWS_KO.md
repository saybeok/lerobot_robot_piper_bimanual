# 이전 PiPER 전용 실행 도구

이 문서는 0.2.x의 전용 수집·재생·정책 도구를 유지보수하는 개발자를 위한 참고입니다.
새 설치의 기본 경로는 [LeRobot 표준 명령](ADVANCED_USAGE_KO.md)입니다.
전용 기록기가 생성한 메타데이터와 표준 `lerobot-record` 데이터는 부가 파일이 다릅니다.

# PiPER 상세 실행 명령

평소 사용은 [빠른 시작](QUICKSTART_KO.md)의 저장된 장비 설정과 짧은 명령을 사용합니다.
이 문서는 포트·카메라·실행 옵션을 직접 지정하거나, 재생·정책 실행을 확장할 때 참고합니다.

PiPER 리더 2대와 팔로워 2대를 한 프로세스에서 제어하고, 카메라 영상과
관절 데이터를 함께 수집합니다. 저장한 데이터는 LeRobot으로 학습하며,
같은 인터페이스로 에피소드 재생과 학습한 정책 실행을 수행합니다.

새 PC의 준비는 [Linux 기준 환경 및 최초 설치](LINUX_STANDARD_KO.md)에서 시작합니다.
이 문서는 설치를 마친 뒤의 사용 순서를 설명합니다.
API와 학습 원문은 [AgileX·LeRobot 공식 참고자료](REFERENCES_KO.md)를 참조하십시오.

| 작업 | 명령 |
| --- | --- |
| CAN 및 로봇 상태 확인 | `piper-v3-check` |
| 단일·양팔 텔레오퍼레이션 | `lerobot-teleoperate` |
| 여러 에피소드 수집·이어서 수집 | `piper-v3-record` |
| 정책 학습 | `lerobot-train` |
| 데이터 재생 | `piper-v3-replay` |
| 학습한 정책 실행 | `piper-v3-rollout` |
| 전체 소프트웨어 경로 확인 | `piper-v3-workflow-smoke` |

Python 패키지는 `lerobot_robot_piper_v3`이며, 양팔 장치 유형은
`bi_piper_v3_leader`와 `bi_piper_v3_follower`입니다.

## 1. 설치한 환경 활성화

[Linux 기준 설치](LINUX_STANDARD_KO.md)에 따라 Ubuntu 22.04와 Python 3.12 환경을
준비하고, 새 터미널에서 설치한 환경을 활성화합니다.

```bash
conda activate piper_v3_plugin
cd ~/lerobot_robot_piper_bimanual
```

LeRobot 0.7.0과 PiPER SDK 0.7.0a1을 사용합니다. CPU/GPU 빌드 선택,
CAN 고정 이름·1 Mbps 설정, 카메라 식별과 설치 버전 기록은 기준 설치 문서를 따릅니다.

## 2. 장비 연결 전 소프트웨어 확인

```bash
piper-v3-check --mock --leader-input-mode event_hold
piper-v3-mock-demo --seconds 2 --fps 30
piper-v3-workflow-smoke --output-dir ./test-output/workflow-check
```

마지막 명령은 RGB 영상이 포함된 2개 에피소드를 저장하고, 새 세션에서 1개를
추가한 다음 실제 LeRobot 학습 명령으로 ACT 모델을 3스텝 학습하고, 체크포인트에서
1스텝을 이어 학습합니다. 저장된 모델을 다시 불러와 데이터 재생과 정책 실행까지
확인합니다. 결과는 지정한 폴더의
`report.json`과 단계별 로그에 저장됩니다. 이미 존재하는 출력 폴더는 덮어쓰지 않습니다.

이 명령은 합성 영상과 mock 로봇만 사용합니다. CAN·실물 카메라에 연결하거나
데이터·모델을 외부에 업로드하지 않습니다. 함께 생성되는 작은 모델은 소프트웨어
연결 확인용이며, 실제 작업 학습에는 해당 작업의 시연 데이터를 사용합니다.

## 3. 네 CAN 채널 확인

다른 로봇 제어 프로그램을 종료한 뒤 실행합니다.

```bash
ip -br link show type can
piper-v3-check --leader-input-mode event_hold --timeout 30
```

| 논리 채널 | 리더 포트 | 팔로워 포트 |
| --- | --- | --- |
| left / 1번 쌍 | `can_leader1` | `can_follower1` |
| right / 2번 쌍 | `can_leader2` | `can_follower2` |

실제 좌우 배치를 로봇·케이블 라벨과 대조하십시오. 네 포트는 1 Mbps로 UP 상태여야
합니다. `piper-v3-check`는 상태를 읽으며, 모터 활성화·이름 변경·역할 변경·영점 설정을
수행하지 않습니다. 설치 시 [장비 점검 절차](HARDWARE_ACCEPTANCE.md)를 따릅니다.

PiPER 리더는 정지 중 목표 메시지 송신을 멈출 수 있습니다. 위 명령의
`event_hold`는 이 동작을 위한 명시적인 입력 모드입니다. 수신 경로가 열렸다는
안내 뒤에 리더를 한 대씩 작게 움직여 최초 입력을 발생시키십시오. 팔로워를
움직이는 명령은 보내지 않습니다. `quiet_or_offline`은 마지막 목표가 저장돼
있지만 현재 리더의 통신 생존 여부는 알 수 없다는 뜻입니다.

## 4. 양팔 텔레오퍼레이션

각 리더와 팔로워의 시작 자세를 맞춥니다. 작업 공간과 하드웨어 정지 방법을
확인한 후 다음 명령으로 실제 모터 활성화와 동작을 허용합니다.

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

팔로워는 CAN 제어 모드여야 합니다. 교시 기록을 종료한 상태에서 모드 전환이
필요하면 제조사의 자세 조건을 확인하고 `--robot.allow_mode_transition=true`를
추가하십시오. 프로그램이 STANDBY를 거쳐 CAN_CTRL로 전환하고 새 피드백으로 확인합니다.
교시 기록·재생 중에는 전환하지 않습니다. 녹색 LED만으로 제어 모드를 판단하지 않습니다.

첫 목표는 두 팔 모두 현재 자세와 관절 5도·그리퍼 5 mm 이내여야 합니다.
자동으로 원점에 복귀하거나 자세를 맞추지 않습니다. 그리퍼 원시값과 실제 열린 폭이
다르면 측정한 `--teleop.gripper_scale`, `--teleop.gripper_offset_mm`을 명시합니다.
관절 단위는 도(degree), 그리퍼 단위는 열린 폭(mm)입니다.

`event_hold`에서는 각 리더가 최초 완성된 목표 묶음을 보낼 때까지 최대 60초
기다립니다. 두 리더를 차례로 확인할 수 있으며, 초기 목표가 확보되기 전에는
팔로워 동작을 시작하지 않습니다. 이후 정지 중에는 마지막 목표를 유지합니다.
새 목표가 들어올 때의 수신 검사와 팔로워의 피드백·명령 시간·변화율·추종 오차
검사는 계속 적용합니다. 조용한 리더와 전원이 끊긴 리더를 침묵만으로 구분할 수는
없습니다. 자세한 동작은 [리더 입력 모드](LEADER_INPUT.md)를 참조하십시오.

**종료:** `Ctrl+C`는 프로그램과 연결을 종료합니다. 이미 로봇이 수신한 목표의
움직임이 남을 수 있으며, 모터 전원 해제나 자동 주차를 수행하지 않습니다.
실제 정지는 제조사의 하드웨어 절차를 사용하십시오.

## 5. 카메라와 여러 에피소드 수집

다음 예제는 OpenCV 카메라 0번을 `front`로 사용합니다. 실제 카메라 번호를
확인하고 새 데이터셋 폴더를 지정합니다.

```bash
piper-v3-record \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --dataset.repo_id=local/piper_bimanual \
  --dataset.root=./local_data/piper_bimanual \
  --dataset.single_task="Place the object in the tray using both arms" \
  --dataset.num_episodes=10 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.video=true \
  --fps=30
```

각 에피소드 저장·대기 전 목표 전송을 명시적으로 일시 중지합니다. 피드백 감시는
계속되며 모터 상태는 유지됩니다. 대기 중 작업물을 재배치하고 리더를 팔로워의
현재 자세와 맞춥니다. 재개 시 시작 자세를 다시 검사합니다. 일시 중지는 물리적
비상 정지가 아니며, 이미 발생한 오류를 해제하지 않습니다.

실제 장비에서는 각 에피소드 안내가 나오면 자세와 작업물을 확인하고 Enter를
누릅니다. 기본 확인 제한 시간은 120초이며 `--reset_timeout_s`로 변경할 수 있습니다.
시간 기준으로 연속 수집하려면 `--wait_for_enter=false`를 지정합니다.
mock에서는 시간 기준 수집을 기본으로 사용합니다.

`Ctrl+C` 또는 SIGTERM으로 중단하면 수집 중인 미완성 에피소드를 폐기하고
이미 저장한 에피소드는 보존합니다. 저장이 시작된 에피소드는 저장을 마친 뒤
종료합니다. 저장 실패가 기록된 데이터셋은 상태 확인 전 자동 추가를 거부합니다.

같은 명령에 `--resume=true`를 추가하면 기존 데이터셋에 이어서 수집합니다.
`dataset.num_episodes`는 추가할 에피소드 수입니다. 기존 에피소드는 유지하며
로봇 유형·순서·단위·카메라 이름과 크기·FPS가 일치해야 합니다.
카메라가 없으면 `--robot.cameras` 옵션을 생략할 수 있습니다.

0.3.0부터 기본 `lerobot-record`를 직접 사용합니다. 아래 전용 도구는 기존 데이터·실행 계약을 유지하는 용도입니다.

## 6. ACT 정책 학습

```bash
bash examples/train_act.sh \
  ./local_data/piper_bimanual \
  ./outputs/train/piper_act \
  cuda
```

CPU에서 학습하려면 마지막 인자를 `cpu`로 지정합니다. 이 스크립트는 표준
`lerobot-train`을 실행합니다. 기본값은 100000 스텝, 배치 크기 8이며
`PIPER_TRAIN_STEPS`, `PIPER_BATCH_SIZE` 환경 변수로 변경할 수 있습니다.
학습 결과는 로컬에 저장하며 Hub로 자동 업로드하지 않습니다.
스크립트가 학습 완료 후 데이터 규격과 체크포인트를 연결하는 실행 준비도 처리합니다.

최신 모델·정규화 설정은 `outputs/train/piper_act/checkpoints/last/pretrained_model`에
있습니다. 학습 재개 명령은 [전체 작업 명령](WORKFLOWS.md)을 참조하십시오.

## 7. 기록한 에피소드 재생

두 팔로워를 해당 에피소드의 첫 목표 자세와 맞춘 뒤 실행합니다.

```bash
piper-v3-replay \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --dataset.repo_id=local/piper_bimanual \
  --dataset.root=./local_data/piper_bimanual \
  --dataset.episode=0 \
  --fps=30 \
  --max_steps=600 \
  --max_duration_s=25
```

재생 전에 관절 이름·순서·단위·유효한 숫자·에피소드 시간을 검사합니다.
동작 목표의 허용 범위와 속도 제한은 텔레오퍼레이션과 동일하게 적용합니다.
관절·그리퍼 데이터 재생에는 카메라 연결이 필요하지 않습니다.

## 8. 학습한 정책 실행

학습 때 사용한 데이터셋과 같은 카메라 이름·영상 크기를 사용합니다.
아래 예제는 CUDA PyTorch와 GPU를 사용합니다. CPU 환경에서는
`--device=cuda`를 `--device=cpu`로 변경하십시오.

```bash
piper-v3-rollout \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --dataset.repo_id=local/piper_bimanual \
  --dataset.root=./local_data/piper_bimanual \
  --policy_path=./outputs/train/piper_act/checkpoints/last/pretrained_model \
  --device=cuda \
  --task="Place the object in the tray using both arms" \
  --fps=30 \
  --max_steps=600 \
  --max_duration_s=25
```

저장된 LeRobot 전처리·후처리를 함께 불러오며, 정책의 14차원 출력을 로봇의
관절·그리퍼와 대조합니다. 모델 출력도 시작 자세·범위·목표 변화율 검사를 통과해야
전송합니다. 추론이 너무 느려 명령 유효 시간을 넘기면 세션이 오류로 종료됩니다.

## 오류 메시지 확인

| 메시지 | 확인 사항 |
| --- | --- |
| `Motion is disabled` | 장비 점검 후 `--robot.allow_motion=true`를 지정했는지 확인 |
| `missing frames` | 실제 역할·전원·CAN 포트·필수 메시지 ID 확인 |
| `not in CAN_CTRL` | 교시 기록 종료와 실제 제어 모드 확인 |
| `startup alignment` | 안전한 절차로 양쪽 시작 자세 정렬 |
| `outside [...]` | 관절 모델·단위·측정한 그리퍼 보정값 확인 |
| `target changes too quickly` | 입력 속도 또는 검증된 목표 변화율 설정 확인 |
| `stale frame` / `timed out` | CAN·카메라 상태, 컴퓨터 부하, 추론 시간 확인 |
| `already held` | 동일 CAN을 쓰는 다른 프로세스 종료 |

오류 원인을 확인한 뒤 새 세션을 시작합니다. 정지·모드·단위 관련 상세 동작은
[동작 규칙](SAFETY.md)과 [데이터 규격](DATA_AND_API.md)에 정리되어 있습니다.
