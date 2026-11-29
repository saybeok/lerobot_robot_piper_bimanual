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
  --teleop.type=bi_piper_v3_leader \
  --teleop.backend=mock \
  --teleop.left_port=mock_leader1 \
  --teleop.right_port=mock_leader2 \
  --dataset.repo_id=local/piper_v3_mock \
  --dataset.root="$1" \
  --dataset.single_task="Synthetic integration test; no robot" \
  --dataset.num_episodes=1 \
  --dataset.episode_time_s=2 \
  --dataset.reset_time_s=0 \
  --dataset.fps=30 \
  --dataset.push_to_hub=false \
  --dataset.no_stamp=true \
  --play_sounds=false \
  --display_data=false
