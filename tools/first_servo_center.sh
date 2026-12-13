#!/usr/bin/env bash
# One-channel bench diagnostic only. Run beside an unloaded, unobstructed tower.
set -euo pipefail

if [[ ${1:-} != --run ]]; then
  echo 'Usage: bash tools/first_servo_center.sh --run' >&2
  exit 2
fi

if [[ ! -e /dev/i2c-1 ]]; then
  echo 'Missing /dev/i2c-1; check I2C setup.' >&2
  exit 1
fi

set_cmd=(i2cset)
get_cmd=(i2cget)
if [[ ! -r /dev/i2c-1 || ! -w /dev/i2c-1 ]]; then
  sudo -v
  set_cmd=(sudo i2cset)
  get_cmd=(sudo i2cget)
fi

off() {
  "${set_cmd[@]}" -y 1 0x40 0x09 0x10 >/dev/null 2>&1 || true
}
trap off EXIT INT TERM

# Address 0x40 and the logic interface must respond before servo output.
old_mode_hex=$("${get_cmd[@]}" -y 1 0x40 0x00)
old_mode=$((old_mode_hex))
awake_mode=$((old_mode & 0x6F))
off

# PCA9685: 25 MHz / (4096 * (121 + 1)) = 50.03 Hz.
sleep_mode=$((awake_mode | 0x10))
"${set_cmd[@]}" -y 1 0x40 0x00 "$sleep_mode"
"${set_cmd[@]}" -y 1 0x40 0xFE 0x79
"${set_cmd[@]}" -y 1 0x40 0x00 "$awake_mode"
sleep 0.01
"${set_cmd[@]}" -y 1 0x40 0x00 "$((awake_mode | 0xA0))"

# CH0: 307 / 4096 * 19.99 ms = about 1.50 ms (nominal center).
"${set_cmd[@]}" -y 1 0x40 0x06 0x00
"${set_cmd[@]}" -y 1 0x40 0x07 0x00
"${set_cmd[@]}" -y 1 0x40 0x08 0x33
"${set_cmd[@]}" -y 1 0x40 0x09 0x01
sleep 0.4
off
echo 'CH0 center pulse finished; output is OFF.'
