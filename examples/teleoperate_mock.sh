#!/usr/bin/env bash
set -euo pipefail

exec lerobot-teleoperate \
  --robot.type=bi_piper_v3_follower \
  --robot.backend=mock \
  --robot.left_port=mock_follower1 \
  --robot.right_port=mock_follower2 \
  --robot.allow_motion=true \
  --teleop.type=bi_piper_v3_leader \
  --teleop.backend=mock \
  --teleop.left_port=mock_leader1 \
  --teleop.right_port=mock_leader2 \
  --fps=30 \
  --teleop_time_s=2 \
  --display_data=false
