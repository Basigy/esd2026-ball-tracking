"""Run one short, supervised GPIO17 laser pulse before vision integration.

Wiring: laser S to BCM GPIO17 (physical pin 11), laser - to Pi GND.
The laser must NOT remain connected to 5V or 3V3. The middle pin is unused.
This script cannot check whether the module draws under the Pi pin limit.
"""

import argparse
from time import sleep


def pulse(device, duration_s, wait=sleep):
    """Start and end OFF, including if the delay is interrupted."""
    device.off()
    try:
        device.on()
        wait(duration_s)
    finally:
        device.off()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pulse-ms", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.pulse_ms <= 200:
        parser.error("--pulse-ms must be between 1 and 200")
    try:
        from gpiozero import DigitalOutputDevice
    except ImportError:
        parser.exit(1, "gpiozero is missing; no GPIO was driven\n")
    with DigitalOutputDevice(17, active_high=True, initial_value=False) as laser:
        pulse(laser, args.pulse_ms / 1000)
    print(f"GPIO17 pulse complete: {args.pulse_ms} ms; output OFF")


if __name__ == "__main__":
    main()
