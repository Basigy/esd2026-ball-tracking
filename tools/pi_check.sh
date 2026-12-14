#!/usr/bin/env bash
# Read-only Pi readiness check for the demo folder. Drives nothing.
#   bash tools/pi_check.sh          # safe over ssh
#   bash tools/pi_check.sh --i2c    # student only: also reads I2C address 0x40 (read-mode probe)
set -u
cd "$(dirname "$0")/.."
PY=${PY:-$HOME/esd-pi3-check/.venv-ncnn/bin/python}
fail=0
say() { printf '%-22s %s\n' "$1" "$2"; }

say "folder" "$(pwd)"
say "source revision" "$(cat SOURCE_REVISION 2>/dev/null || echo missing)"
say "python" "$($PY --version 2>&1)"
for mod in ncnn picamera2 smbus2 gpiozero cv2 numpy yaml; do
  if $PY -c "import $mod" 2>/dev/null; then say "module $mod" ok; else say "module $mod" MISSING; fail=1; fi
done

if [ -f MANIFEST.sha256 ]; then
  if sha256sum --quiet -c MANIFEST.sha256 >/dev/null 2>&1; then
    say "code manifest" "ok ($(wc -l < MANIFEST.sha256) files match)"
  else
    say "code manifest" "MISMATCH"; sha256sum --quiet -c MANIFEST.sha256 2>&1 | head -5; fail=1
  fi
else
  say "code manifest" "missing"; fail=1
fi

$PY - <<'PYEOF' || fail=1
import hashlib, json, pathlib, sys
profile = json.loads(pathlib.Path("configs/pi3-first.json").read_text())
folder = pathlib.Path(profile["weights"])
bad = 0
for name, expected in profile["model_files_sha256"].items():
    path = folder / name
    actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "missing"
    ok = actual == expected
    bad += not ok
    print(f"{'model ' + name:<22} {'ok' if ok else 'MISMATCH ' + actual[:12]}")
print(f"{'model fields compared':<22} {len(profile['model_files_sha256'])}")
sys.exit(1 if bad else 0)
PYEOF

raw=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2)
if [ -n "$raw" ]; then
  now=$(( raw & 0xF )); past=$(( (raw >> 16) & 0xF ))
  say "throttled" "$raw (now=0x$(printf %x $now), since-boot=0x$(printf %x $past))"
  [ $now -ne 0 ] && { say "" "CURRENT under-voltage/throttle: fix power before the demo"; fail=1; }
  [ $((past & 1)) -ne 0 ] && say "" "under-voltage happened since boot (check supply under servo load)"
else
  say "throttled" "vcgencmd unavailable"; fail=1
fi
say "temperature" "$(vcgencmd measure_temp 2>/dev/null)"
say "groups" "$(id -nG | tr ' ' '\n' | grep -E '^(gpio|i2c|video)$' | tr '\n' ' ')"
say "GPIO17 state" "$(pinctrl get 17 2>/dev/null || echo 'pinctrl unavailable')"
say "camera" "$(rpicam-hello --list-cameras 2>&1 | grep -m1 -E 'imx|No cameras' || echo unknown)"
limits_msg=$($PY - <<'PYEOF' 2>&1
from hw.limits import load_axis_limits
try:
    print("ok", {k: (v.channel, v.min_tick, v.max_tick, v.home_tick) for k, v in load_axis_limits().items()})
except Exception as exc:
    print("NOT READY:", exc)
PYEOF
)
say "axis limits" "$limits_msg"
say "pointers" "$(ls configs/pointer-*.json 2>/dev/null | tr '\n' ' ' || true)"
if [ "${1:-}" = "--i2c" ]; then
  say "i2c 0x40" "$(i2cdetect -y -r 1 0x40 0x40 2>&1 | grep -E '^40:' || echo none)"
fi
[ $fail -eq 0 ] && echo "PI CHECK: PASS" || echo "PI CHECK: FAIL"
exit $fail
