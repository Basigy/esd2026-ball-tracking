#!/usr/bin/env bash
# One-channel bench diagnostic only. Run beside an unloaded, unobstructed tower.
set -euo pipefail

if [[ ${1:-} != --run && ${1:-} != --sweep && ${1:-} != --sweep-wide && ${1:-} != --sweep-visible ]]; then
  echo 'Usage: bash tools/first_servo_center.sh --run|--sweep|--sweep-wide|--sweep-visible [channel 0..3]' >&2
  exit 2
fi

channel=${2:-0}
if [[ ! $channel =~ ^[0-3]$ ]]; then
  echo 'Only channels 0..3 are allowed for this bench test.' >&2
  exit 2
fi
on_l=$((0x06 + 4 * channel))
on_h=$((on_l + 1))
off_l=$((on_l + 2))
off_h=$((on_l + 3))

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
  "${set_cmd[@]}" -y 1 0x40 "$off_h" 0x10 >/dev/null 2>&1 || true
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

# Selected channel: center 307 ticks (~1.50 ms); small sweep 297/317/307 ticks
# (~1.45/1.55/1.50 ms); wider sweep 287/328/307 ticks
# (~1.40/1.60/1.50 ms). Visible sweep uses 307/266/348/307 ticks
# (~1.50/1.30/1.70/1.50 ms). These are command pulses, not measured angles.
"${set_cmd[@]}" -y 1 0x40 "$on_l" 0x00
"${set_cmd[@]}" -y 1 0x40 "$on_h" 0x00

set_ticks() {
  local ticks=$1
  "${set_cmd[@]}" -y 1 0x40 "$off_l" "$((ticks & 0xFF))"
  "${set_cmd[@]}" -y 1 0x40 "$off_h" "$((ticks >> 8))"
}

case $1 in
--sweep)
  ticks=(297 317 307)
  ;;
--sweep-wide)
  ticks=(307 287 328 307)
  ;;
--sweep-visible)
  ticks=(307 266 348 307)
  ;;
--run)
  ticks=(307)
  ;;
esac

first_tick=1
for tick in "${ticks[@]}"; do
  set_ticks "$tick"
  if ((first_tick)); then
    # A loaded tower may start at an end stop after PWM was disabled.
    # Let the nominal center settle before commanding either direction.
    sleep 2
    first_tick=0
  else
    sleep 0.4
  fi
done
off
echo "CH${channel} bench pulse finished; output is OFF."
