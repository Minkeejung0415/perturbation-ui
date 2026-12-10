#!/usr/bin/env bash
# Usage: capture.sh <flow_script> <out_dir> <display_num> <ros_domain>
# One recorded attempt: Xvfb + ffmpeg + the flow script driving the real Qt app. Local WSL only.
set -eo pipefail
flow_script=$1; out=$2; dnum=${3:-79}; domain=${4:-111}
[ -n "$flow_script" ] && [ -n "$out" ] || { echo "usage: capture.sh <flow_script> <out_dir> <display_num> <ros_domain>" >&2; exit 2; }
mkdir -p "$out"; out=$(cd "$out" && pwd)
flow=$(basename "$flow_script" .py)

source /opt/ros/jazzy/setup.bash
export EXPMASTER_RISER_WS="${EXPMASTER_RISER_WS:-$HOME/riser-control/install/setup.bash}"
source "$EXPMASTER_RISER_WS"

repo=${EXPMASTER_REPO:-/mnt/c/Users/owner/Documents/perturbation-ui}
cd "$repo"
export QT_QPA_PLATFORM=xcb DISPLAY=":$dnum"
export PYTHONPATH="$PWD/src:$PWD:$PWD/tests${PYTHONPATH:+:$PYTHONPATH}"
export ROS_DOMAIN_ID="$domain" ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST GZ_PARTITION="expmaster_07_1_$domain"

# Mode-sensitive files live on the Linux filesystem (DrvFs keeps chmod at 777).
mkdir -p -m 700 "$HOME/.cache/expmaster/verify"
WORKDIR=$(mktemp -d "$HOME/.cache/expmaster/verify/$flow-XXXX")
chmod 700 "$WORKDIR"
echo "$WORKDIR" > "$out/workdir.txt"
export EXPMASTER_VERIFY_WORKDIR="$WORKDIR"
export EXPMASTER_PARAMETERS_PATH="$WORKDIR/parameters.yaml"
# Per-run private ROS_HOME: the ros2_control spawner lock is shared across ROS_DOMAIN_IDs.
mkdir -p "$out/ros_home"
export EXPMASTER_RISER_ROS_HOME="$out/ros_home"
export ROS_HOME="$out/ros_home"

# Clean run folder per attempt (a persisted parameters.yaml disables the Update button).
rm -f "$out"/run.log "$out"/display.log "$out"/encoder.log "$out"/recording.mp4

ps -eo pid,args > "$out/before-ps.txt"
: > "$out/run.log"
for lock in "$HOME/.ros/locks/ros2-control-controller-spawner.lock" "$out/ros_home/locks/ros2-control-controller-spawner.lock"; do
  if [ -e "$lock" ] && ! flock -n "$lock" -c true 2>/dev/null; then
    echo "PREFLIGHT spawner lock held: $lock" >> "$out/run.log"
  fi
done

Xvfb "$DISPLAY" -screen 0 2400x1200x24 -nolisten tcp >"$out/display.log" 2>&1 &
display_pid=$!
sleep 1
kill -0 "$display_pid"
ffmpeg -y -hide_banner -loglevel warning -f x11grab -framerate 12 -video_size 2400x1200 -i "$DISPLAY" \
  -c:v libx264 -preset ultrafast -threads 2 -crf 22 -pix_fmt yuv420p -movflags +faststart \
  "$out/recording.mp4" >"$out/encoder.log" 2>&1 &
record_pid=$!
trap 'kill -INT "$record_pid" 2>/dev/null || true; wait "$record_pid" 2>/dev/null || true; kill "$display_pid" 2>/dev/null || true' EXIT

set +e
timeout --signal=INT "${FLOW_TIMEOUT_S:-1500}" "$HOME/expmaster-venv/bin/python" "$flow_script" "$out" >>"$out/run.log" 2>&1
code=$?
set -e
echo "$code" > "$out/exit-code.txt"
ps -eo pid,args > "$out/after-ps.txt"
"$HOME/expmaster-venv/bin/python" -m verification.oracles copy-evidence "$WORKDIR" "$out" || true
# The workdir is kept for diagnosis; the next successful attempt of the same flow removes it.
exit "$code"
