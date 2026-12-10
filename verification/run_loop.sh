#!/usr/bin/env bash
# Usage: run_loop.sh <NN-flow-name> <flow_script> [display] [domain]
# Runs ONE numbered attempt; refuses once 5 attempts exist for the flow.
set -uo pipefail
flow=$1; script=$2; display=${3:-79}; domain=${4:-111}
here=$(cd "$(dirname "$0")" && pwd)
root=${EXPMASTER_RECORDINGS_ROOT:-/mnt/c/Users/owner/Documents/perturbation-ui/output/RISER-Connection-Recordings}
k=1
while [ -d "$root/$flow/attempt-$k" ]; do k=$((k + 1)); done
if [ "$k" -gt 5 ]; then
  echo "attempt cap (5) reached for $flow" >&2
  exit 9
fi
out="$root/$flow/attempt-$k"
mkdir -p "$out"
echo "attempt $k for $flow -> $out"

bash "$here/capture.sh" "$script" "$out" "$display" "$domain"
code=$?

if [ -f "$out/recording.mp4" ]; then
  ffmpeg -y -hide_banner -loglevel error -sseof -2 -i "$out/recording.mp4" -frames:v 1 "$out/after.png" || true
  if [ "$code" -ne 0 ]; then
    ffmpeg -y -hide_banner -loglevel error -i "$out/recording.mp4" -vf "fps=1,scale=600:-1,tile=6x5" -frames:v 1 "$out/contact.png" || true
  fi
fi

oracle=FAIL
if [ -f "$out/oracles.json" ]; then
  if "$HOME/expmaster-venv/bin/python" -c 'import json, sys; results = json.load(open(sys.argv[1])); sys.exit(not results or not all(v is True for v in results.values()))' "$out/oracles.json"; then oracle=PASS; fi
fi
if [ "$code" -eq 0 ] && [ "$oracle" = PASS ] && [ -s "$out/recording.mp4" ] && [ -s "$out/after.png" ]; then verdict=PASS; else verdict=FAIL; fi
printf '%s\nexit code: %s\noracles: %s\n' "$verdict" "$code" "$oracle" > "$out/RESULT.txt"
cat "$out/RESULT.txt"
[ "$verdict" = PASS ]
