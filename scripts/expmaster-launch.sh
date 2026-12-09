#!/usr/bin/env bash
# ExpMaster launcher for WSL Ubuntu-24.04 (desktop shortcut target).
# The backend kind is chosen in the app's connection panel; env only overrides.
set -eu

REPO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
ROS_SETUP="/opt/ros/jazzy/setup.bash"
WORKSPACE_SETUP="${EXPMASTER_LAUNCH_WS:-$HOME/riser-control/install/setup.bash}"
PYTHON="${EXPMASTER_LAUNCH_PYTHON:-$HOME/expmaster-venv/bin/python}"
MODE="${EXPMASTER_LAUNCH_DRYRUN:-}"

if [ "$MODE" = "1" ]; then
  echo "REPO=$REPO"
  echo "ROS_SETUP=$ROS_SETUP"
  echo "WORKSPACE_SETUP=$WORKSPACE_SETUP"
  echo "EXPMASTER_BACKEND=riser"
  echo "EXEC=$PYTHON -m perturbation_ui.main"
  exit 0
fi

if [ ! -f "$WORKSPACE_SETUP" ]; then
  echo "WORKSPACE_MISSING=$WORKSPACE_SETUP" >&2
  exit 3
fi
if [ "$MODE" = "check" ]; then
  exit 0
fi

LOG_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/expmaster"
mkdir -p "$LOG_DIR"
exec >>"$LOG_DIR/launch.log" 2>&1

set +u
# shellcheck disable=SC1090
source "$ROS_SETUP"
# shellcheck disable=SC1090
source "$WORKSPACE_SETUP"
set -u

export EXPMASTER_BACKEND=riser
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
cd "$REPO"
exec "$PYTHON" -m perturbation_ui.main
