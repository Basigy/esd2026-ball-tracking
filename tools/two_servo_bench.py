"""Short, unloaded two-channel bench check. Run only beside the powered rig.

This is a two-axis power exploration, not the optical tracking controller.
The script never enables the laser and attempts to turn all four PWM outputs
off on entry and exit. It cannot measure servo-rail voltage or current.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import time

from hw.limits import BENCH_HOLD_SECONDS, BENCH_PULSE_TICKS

ADDRESS = "0x40"
CHANNELS = (0, 2)
ALL_CHANNELS = (0, 1, 2, 3)


def command(tool: str, *args: object, output: bool = False) -> str:
    prefix = [] if os.access("/dev/i2c-1", os.R_OK | os.W_OK) else ["sudo"]
    result = subprocess.run(
        [*prefix, tool, "-y", "1", ADDRESS, *(str(arg) for arg in args)],
        check=True,
        text=True,
        capture_output=output,
    )
    return result.stdout.strip() if output else ""


def put(register: int, value: int) -> None:
    command("i2cset", hex(register), hex(value))


def output_off(channel: int) -> None:
    put(0x09 + 4 * channel, 0x10)


def set_ticks(channel: int, ticks: int) -> None:
    base = 0x06 + 4 * channel
    put(base, 0)
    put(base + 1, 0)
    put(base + 2, ticks & 0xFF)
    put(base + 3, ticks >> 8)


def stop(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def run(channels: tuple[int, int] = CHANNELS) -> None:
    if len(channels) != 2 or len(set(channels)) != 2 or any(channel not in ALL_CHANNELS for channel in channels):
        raise ValueError("Select two different channels from 0..3")
    if not os.path.exists("/dev/i2c-1"):
        raise RuntimeError("/dev/i2c-1 is missing; check Pi I²C setup")
    signal.signal(signal.SIGTERM, stop)
    try:
        for channel in ALL_CHANNELS:
            output_off(channel)
        old_mode = int(command("i2cget", "0x00", output=True), 16)
        awake = old_mode & 0x6F
        put(0x00, awake | 0x10)
        put(0xFE, 0x79)  # Nominal 50.03 Hz at a 25 MHz PCA9685 oscillator.
        put(0x00, awake)
        time.sleep(0.01)
        put(0x00, awake | 0xA0)
        for ticks in BENCH_PULSE_TICKS:
            for channel in channels:
                set_ticks(channel, ticks)
            time.sleep(BENCH_HOLD_SECONDS)
    finally:
        for channel in ALL_CHANNELS:
            try:
                output_off(channel)
            except (OSError, subprocess.CalledProcessError):
                pass
    print(f"CH{channels[0]}+CH{channels[1]} short bench check finished; CH0..CH3 outputs OFF.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="actually send bench pulses")
    parser.add_argument("--channels", type=int, nargs=2, default=CHANNELS, metavar=("FIRST", "SECOND"))
    args = parser.parse_args()
    channels = tuple(args.channels)
    if len(set(channels)) != 2 or any(channel not in ALL_CHANNELS for channel in channels):
        parser.error("Select two different channels from 0..3")
    if not args.run:
        print(f"DRY RUN: channels={channels}, ticks={BENCH_PULSE_TICKS}, hold={BENCH_HOLD_SECONDS}s")
        print("No I²C writes were made. Add --run only beside the rig after checking clear motion paths.")
        return
    run(channels)


if __name__ == "__main__":
    main()
