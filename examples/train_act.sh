#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -lt 2 || "$#" -gt 3 ]]; then
  printf '%s\n' 'Usage: bash examples/train_act.sh DATASET_ROOT NEW_OUTPUT_DIR [cpu|cuda]' >&2
  exit 2
fi

lerobot-train \
  --dataset.repo_id="${PIPER_DATASET_REPO_ID:-local/piper_bimanual}" \
  --dataset.root="$1" \
  --dataset.video_backend=pyav \
  --policy.type=act \
  --policy.device="${3:-cuda}" \
  --policy.push_to_hub=false \
  --batch_size="${PIPER_BATCH_SIZE:-8}" \
  --steps="${PIPER_TRAIN_STEPS:-100000}" \
  --env_eval_freq=0 \
  --trackio.enable=false \
  --output_dir="$2"

piper-v3-prepare-policy \
  --policy_path="$2/checkpoints/last/pretrained_model" \
  --dataset.root="$1" \
  --dataset.repo_id="${PIPER_DATASET_REPO_ID:-local/piper_bimanual}"
