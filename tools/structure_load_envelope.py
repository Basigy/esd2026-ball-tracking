"""Evaluate assumed static camera-head loads, without any actuator control.

This is a gravity-only envelope, not a servo, optical, or closed-loop simulator.
The center-of-mass lever is the maximum perpendicular distance to gravity.
"""

import argparse
import csv
import json
from pathlib import Path


G = 9.80665
MASS_G = (100, 200, 300)
LEVER_MM = (10, 30, 50)


def evaluate():
    return [
        {
            "assumed_total_moving_mass_g": mass,
            "assumed_max_gravity_lever_mm": lever,
            "max_static_gravity_torque_Nm": mass / 1000 * G * lever / 1000,
            "max_static_gravity_torque_kgf_cm": mass / 1000 * lever / 10,
        }
        for mass in MASS_G for lever in LEVER_MM
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    rows = evaluate()
    with (args.out / "static-loads.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    metadata = {
        "model": "max static gravitational moment m*g*r",
        "assumptions_are_measurements": False,
        "mass_g": MASS_G,
        "max_gravity_lever_mm": LEVER_MM,
        "gravity_m_s2": G,
        "not_modeled": [
            "angular acceleration", "friction", "cable drag", "flexure",
            "backlash", "bearing loads", "servo holding capability", "thermal limits",
            "power supply", "camera or optical behavior", "control loop",
        ],
        "hardware_pass_fail": "undetermined",
        "conditions": len(rows),
    }
    (args.out / "assumptions.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
