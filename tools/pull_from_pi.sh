#!/usr/bin/env bash
# Bring measured configs and demo/calibration logs back from the Pi (scp, read-only on the Pi).
#   bash tools/pull_from_pi.sh [host] [remote_dir]
set -euo pipefail
HOST=${1:-labpi}
DEST=${2:-esd-demo-1215}
cd "$(dirname "$0")/.."
scp -q "$HOST:$DEST/configs/axis-limits.json" configs/axis-limits.json
scp -q "$HOST:$DEST/configs/pointer-*.json" configs/ 2>/dev/null || echo "no pointer files yet"
mkdir -p logs/raw
scp -q -r "$HOST:$DEST/logs/raw/*" logs/raw/ 2>/dev/null || echo "no raw logs yet"
git status --short configs
