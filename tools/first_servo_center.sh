#!/usr/bin/env bash
# One-channel bench diagnostic only. Run beside an unloaded, unobstructed tower.
set -euo pipefail

if [[ ${1:-} != --run && ${1:-} != --sweep ]]; then
  echo 'Usage: bash tools/first_servo_center.sh --run|--sweep' >&2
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
trap off EXIT
trap 'exit 130' INT TERM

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

# CH0: first test is 307 ticks (~1.50 ms); sweep is 297/317/307
# ticks (~1.45/1.55/1.50 ms). These are command pulses, not measured angles.
"${set_cmd[@]}" -y 1 0x40 0x06 0x00
"${set_cmd[@]}" -y 1 0x40 0x07 0x00

set_ticks() {
  local ticks=$1
  "${set_cmd[@]}" -y 1 0x40 0x08 "$((ticks & 0xFF))"
  "${set_cmd[@]}" -y 1 0x40 0x09 "$((ticks >> 8))"
}

if [[ $1 == --sweep ]]; then
  set_ticks 297
  sleep 0.4
  set_ticks 317
  sleep 0.4
  set_ticks 307
  sleep 0.4
else
  set_ticks 307
  sleep 0.4
fi
off
echo 'CH0 bench pulse finished; output is OFF.'
