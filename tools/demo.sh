#!/usr/bin/env bash
# Demo shortcuts for 2026-12-15 (same commands as docs/demo-commands-2026-12-15.md).
# Run on the Pi from anywhere:
#   bash ~/esd-demo-1215/tools/demo.sh <1-7|palm|train|train-right|view> [extra demo_run options, e.g. --person-guard]
#   bash ~/esd-demo-1215/tools/demo.sh --print <...>   # show the command only, run nothing
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-$HOME/esd-pi3-check/.venv-ncnn/bin/python}
PRINT=0
if [ "${1:-}" = "--print" ]; then PRINT=1; shift; fi
WHICH=${1:-}
[ -n "$WHICH" ] && shift || true
POSES="--search-poses center,left:532,right:392"
case "$WHICH" in
  1|2|6) ARGS="--csi --scenario L2 $POSES --dwell-s 9 --duration-s 60" ;;     # one ball (in view / off left / by an object)
  3|4)   ARGS="--csi --scenario L3 $POSES --dwell-s 5 --duration-s 90" ;;     # two balls A -> B
  5)     ARGS="--csi --scenario L2 $POSES --dwell-s 20 --duration-s 60" ;;    # rolling ball (left-right only)
  7)     ARGS="--csi --scenario L2 $POSES --dwell-s 9 --duration-s 60 --hires-spot" ;;   # far ball
  train) ARGS="--csi --scenario TRAIN --search-poses center --dwell-s 3 --duration-s 150 --hires-spot" ;;
  palm)  ARGS="--csi --scenario L2 --search-poses center --dwell-s 20 --duration-s 60 --palm" ;;   # ball held up on a hand
  train-right) ARGS="--csi --scenario TRAIN $POSES --dwell-s 4 --duration-s 150" ;;   # searches center, left, right
  view)  CMD=("$PY" -m src.control.live_view) ;;
  *) echo "usage: demo.sh [--print] <1-7|palm|train|train-right|view> [extra options]"; exit 2 ;;
esac
if [ "$WHICH" != "view" ]; then
  # shellcheck disable=SC2206
  CMD=("$PY" -m src.control.demo_run $ARGS "$@")
fi
echo "${CMD[*]}"
[ "$PRINT" = 1 ] && exit 0
[ "$WHICH" != "view" ] && echo "throttled: $(vcgencmd get_throttled 2>/dev/null || echo unknown)"
exec "${CMD[@]}"
