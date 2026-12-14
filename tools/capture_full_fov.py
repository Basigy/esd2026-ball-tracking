"""Save one Pi CSI photo using the widest reported sensor crop."""

import argparse
from pathlib import Path
from time import sleep

from src.sensing.observe import cv2, widest_sensor_setting


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    from picamera2 import Picamera2

    camera = Picamera2()
    try:
        sensor = widest_sensor_setting(camera.sensor_modes, prefer_detail=True)
        config = camera.create_still_configuration(
            main={"size": (4608, 2592), "format": "RGB888"},
            sensor=sensor, queue=False,
        )
        camera.configure(config)
        actual = camera.camera_configuration()["sensor"]
        camera.start()
        sleep(2)
        request = camera.capture_request()
        try:
            image = request.make_array("main")
            crop = request.get_metadata().get("ScalerCrop")
        finally:
            request.release()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(args.out), image):
            raise OSError(f"Cannot save image: {args.out}")
        print(f"photo={args.out} size={image.shape[1]}x{image.shape[0]}")
        print(f"sensor={actual} scaler_crop={crop}")
    finally:
        camera.close()


if __name__ == "__main__":
    main()
