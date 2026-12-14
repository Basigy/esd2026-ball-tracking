#!/usr/bin/env bash
# Capture the Pi camera while one PCA9685 servo is held at a known pulse.
set -euo pipefail
export PATH=/usr/sbin:$PATH

if [[ $# -ne 3 || ! $1 =~ ^[0-3]$ || ! $2 =~ ^[0-9]+$ ]]; then
  echo 'Usage: bash tools/servo_hold_capture.sh CHANNEL TICKS PHOTO.jpg' >&2
  exit 2
fi
channel=$1
ticks=$2
photo=$3
if ((ticks < 266 || ticks > 348)); then
  echo 'Hold-capture is restricted to the exploratory 266..348 ticks.' >&2
  exit 2
fi
if [[ ! -r /dev/i2c-1 || ! -w /dev/i2c-1 ]]; then
  echo 'User needs access to /dev/i2c-1.' >&2
  exit 1
fi
off_h=$((0x09 + 4 * channel))
on_l=$((0x06 + 4 * channel))
on_h=$((on_l + 1))
off_l=$((on_l + 2))

off() { i2cset -y 1 0x40 "$off_h" 0x10 >/dev/null 2>&1 || true; }
trap off EXIT
trap 'exit 130' INT TERM

prescale=$(i2cget -y 1 0x40 0xFE)
if ((prescale != 0x79)); then
  echo "Unexpected PCA9685 prescale $prescale; expected 0x79 for nominal 50Hz." >&2
  exit 1
fi
off
i2cset -y 1 0x40 "$on_l" 0x00
i2cset -y 1 0x40 "$on_h" 0x00
i2cset -y 1 0x40 "$off_l" "$((ticks & 0xFF))"
i2cset -y 1 0x40 "$off_h" "$((ticks >> 8))"
sleep 2
python3 -m tools.capture_full_fov --out "$photo"
echo "CH${channel} held at ${ticks} ticks for photo; output OFF on exit."
