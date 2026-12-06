#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -ne 1 ]]; then
  printf '%s\n' 'Usage: bash examples/record_mock.sh /absolute/new/dataset/path' >&2
  exit 2
fi

exec lerobot-record \
  --robot.type=bi_piper_v3_follower \
  --robot.backend=mock \
  --robot.left_port=mock_follower1 \
  --robot.right_port=mock_follower2 \
  --robot.allow_motion=true \
  --robot.command_timeout_action=pause \
  --robot.cameras='{"front":{"type":"piper_mock","width":64,"height":64,"fps":10}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.backend=mock \
  --teleop.left_port=mock_leader1 \
  --teleop.right_port=mock_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --dataset.repo_id=local/piper_v3_mock \
  --dataset.root="$1" \
  --dataset.single_task="Synthetic integration test; no robot" \
  --dataset.num_episodes=2 \
  --dataset.episode_time_s=1 \
  --dataset.reset_time_s=0 \
  --dataset.video=true \
  --dataset.fps=10 \
  --dataset.no_stamp=true \
  --dataset.push_to_hub=false \
  --dataset.streaming_encoding=true \
  --dataset.encoder_threads=2 \
  --play_sounds=false
