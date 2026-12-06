#!/usr/bin/env bash
# Ubuntu 22.04 workstation setup. Run as the normal desktop user, not with sudo.
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: bash scripts/install_linux.sh [--dry-run]

Prepare Ubuntu 22.04 x86_64, conda Python 3.12 and the PiPER LeRobot package.
Existing PyTorch installations are kept. A new environment starts with CPU PyTorch.
--dry-run prints the installation plan without downloads or system changes.
EOF
}

PIPER_DRY_RUN=false
case "${1:-}" in
    --dry-run) PIPER_DRY_RUN=true ;;
    -h|--help) usage; exit 0 ;;
    "") ;;
    *) usage >&2; exit 2 ;;
esac
if (( $# > 1 )); then usage >&2; exit 2; fi

PIPER_PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PIPER_ENV_NAME=piper_v3_plugin
PIPER_MINIFORGE_VERSION=26.9.4-2
# Digest published by conda-forge for this fixed official release asset.
PIPER_MINIFORGE_SHA256=bbaf16b3897da24c4be50315934ba74848f617b4495982841d6a0a60e0edbbdf
PIPER_OS_ID=unknown
PIPER_OS_VERSION=unknown
if [[ -r /etc/os-release ]]; then
    PIPER_OS_ID="$(. /etc/os-release; printf '%s' "$ID")"
    PIPER_OS_VERSION="$(. /etc/os-release; printf '%s' "$VERSION_ID")"
fi

if "$PIPER_DRY_RUN"; then
    cat <<EOF
Target: Ubuntu 22.04 x86_64; detected: $PIPER_OS_ID $PIPER_OS_VERSION $(uname -m)
1. Install missing CAN/camera/build tools with apt.
2. Reuse conda, or install official Miniforge $PIPER_MINIFORGE_VERSION after SHA-256 verification.
3. Create/reuse $PIPER_ENV_NAME with Python 3.12.
4. Keep existing torch/torchvision; install CPU builds only when both are absent.
5. Install this checkout with [cli,training], python-can 4.6.1, then run pip check.
6. Write $PIPER_PROJECT_DIR/.piper/activate.sh.
No commands that move robots, change CAN links, or modify the system have run.
EOF
    exit 0
fi

if [[ "$PIPER_OS_ID" != ubuntu || "$PIPER_OS_VERSION" != 22.04 || "$(uname -m)" != x86_64 ]]; then
    printf '%s\n' 'This installer targets Ubuntu 22.04 x86_64. See docs/MANUAL_INSTALL_KO.md for manual setup.' >&2
    exit 1
fi
if (( EUID == 0 )); then
    printf '%s\n' 'Run this script as the desktop user without sudo. It requests sudo only for apt.' >&2
    exit 1
fi

PIPER_PACKAGES=(git wget iproute2 can-utils ethtool v4l-utils udev build-essential libgl1 libglib2.0-0)
PIPER_MISSING=()
for PIPER_PACKAGE in "${PIPER_PACKAGES[@]}"; do
    if [[ "$(dpkg-query -W -f='${Status}' "$PIPER_PACKAGE" 2>/dev/null || true)" != 'install ok installed' ]]; then
        PIPER_MISSING+=("$PIPER_PACKAGE")
    fi
done
if (( ${#PIPER_MISSING[@]} )); then
    sudo apt-get update
    sudo apt-get install -y "${PIPER_MISSING[@]}"
fi

PIPER_CONDA_EXE=""
for PIPER_CANDIDATE in "${CONDA_EXE:-}" "$(type -P conda || true)" \
    "$HOME/miniforge3/bin/conda" "$HOME/miniconda3/bin/conda" "$HOME/anaconda3/bin/conda"; do
    if [[ -n "$PIPER_CANDIDATE" && -x "$PIPER_CANDIDATE" ]]; then
        PIPER_CONDA_EXE="$PIPER_CANDIDATE"
        break
    fi
done

PIPER_TEMP_DIR="$(mktemp -d -t piper-install.XXXXXXXX)"
trap 'rm -rf -- "$PIPER_TEMP_DIR"' EXIT
if [[ -z "$PIPER_CONDA_EXE" ]]; then
    if [[ -e "$HOME/miniforge3" ]]; then
        printf '%s\n' '$HOME/miniforge3 already exists but has no executable conda. Resolve that installation first.' >&2
        exit 1
    fi
    PIPER_INSTALLER="$PIPER_TEMP_DIR/Miniforge3-Linux-x86_64.sh"
    wget -O "$PIPER_INSTALLER" \
        "https://github.com/conda-forge/miniforge/releases/download/$PIPER_MINIFORGE_VERSION/Miniforge3-$PIPER_MINIFORGE_VERSION-Linux-x86_64.sh"
    printf '%s  %s\n' "$PIPER_MINIFORGE_SHA256" "$PIPER_INSTALLER" | sha256sum --check --status
    bash "$PIPER_INSTALLER" -b -p "$HOME/miniforge3"
    PIPER_CONDA_EXE="$HOME/miniforge3/bin/conda"
fi

PIPER_CONDA_BASE="$("$PIPER_CONDA_EXE" info --base)"
PIPER_ENV_LIST="$PIPER_TEMP_DIR/environments.json"
"$PIPER_CONDA_EXE" env list --json > "$PIPER_ENV_LIST"
if ! python3 - "$PIPER_ENV_LIST" "$PIPER_ENV_NAME" <<'PY'
import json
import pathlib
import sys

envs = json.loads(pathlib.Path(sys.argv[1]).read_text())["envs"]
sys.exit(0 if any(pathlib.Path(p).name == sys.argv[2] for p in envs) else 1)
PY
then
    "$PIPER_CONDA_EXE" create -n "$PIPER_ENV_NAME" --override-channels -c conda-forge python=3.12 -y
fi

PIPER_PYTHON=("$PIPER_CONDA_EXE" run --no-capture-output -n "$PIPER_ENV_NAME" python)
"${PIPER_PYTHON[@]}" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else "Existing piper_v3_plugin must use Python 3.12; its Python was not changed.")'
"${PIPER_PYTHON[@]}" -m pip install --upgrade pip
PIPER_TORCH_STATE="$("${PIPER_PYTHON[@]}" -c 'import importlib.util; print(int(importlib.util.find_spec("torch") is not None) + int(importlib.util.find_spec("torchvision") is not None))')"
case "$PIPER_TORCH_STATE" in
    0) "${PIPER_PYTHON[@]}" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu ;;
    2) printf '%s\n' 'Keeping the existing torch and torchvision builds.' ;;
    *) printf '%s\n' 'Only one of torch/torchvision is installed. Install a matching pair, then rerun; no build was replaced.' >&2; exit 1 ;;
esac

# Keep an existing CUDA build intact while resolving LeRobot's requirements.
PIPER_CONSTRAINTS="$PIPER_TEMP_DIR/constraints.txt"
"${PIPER_PYTHON[@]}" -c 'from importlib.metadata import version; print("torch==" + version("torch")); print("torchvision==" + version("torchvision")); print("python-can==4.6.1")' > "$PIPER_CONSTRAINTS"
"${PIPER_PYTHON[@]}" -m pip install -c "$PIPER_CONSTRAINTS" -e "$PIPER_PROJECT_DIR[cli,training]" python-can==4.6.1
"${PIPER_PYTHON[@]}" -m pip check

if [[ -L "$PIPER_PROJECT_DIR/.piper" || -L "$PIPER_PROJECT_DIR/.piper/activate.sh" ]]; then
    printf '%s\n' '.piper/activate.sh must be a local generated file, not a symlink.' >&2
    exit 1
fi
mkdir -p "$PIPER_PROJECT_DIR/.piper"
if [[ -e "$PIPER_PROJECT_DIR/.piper/activate.sh" ]] && \
    ! head -n 1 "$PIPER_PROJECT_DIR/.piper/activate.sh" | grep -qxF '# Generated by PiPER install_linux.sh'; then
    printf '%s\n' 'Existing .piper/activate.sh is not installer-generated; it was preserved.' >&2
    exit 1
fi
{
    printf '%s\n' '# Generated by PiPER install_linux.sh'
    printf 'source %q\n' "$PIPER_CONDA_BASE/etc/profile.d/conda.sh"
    printf 'conda activate %q\n' "$PIPER_ENV_NAME"
} > "$PIPER_PROJECT_DIR/.piper/activate.sh"
chmod 600 "$PIPER_PROJECT_DIR/.piper/activate.sh"

cat <<'EOF'

Installation complete. From this repository, run:
  source .piper/activate.sh
  sudo python3 scripts/setup_can.py

After CAN setup and reboot, activate this environment again and check:
  ip -br link show type can
  lerobot-find-cameras opencv

Use the lerobot-teleoperate, lerobot-record and lerobot-train examples in docs/QUICKSTART_KO.md.
Set CAN ports, camera Id and dataset options directly in those commands.
The quick start uses lerobot-teleoperate, lerobot-record and lerobot-train.

CAN setup only prepares network interfaces. It does not move or enable a robot.
EOF
