"""Live MJPEG view of the demo for the laptop screen (read-only, no control).

Serves the latest annotated camera frame at http://127.0.0.1:<port>/ on the Pi.
Open it on the laptop through an ssh tunnel: ssh -N -L 8080:127.0.0.1:8080 labpi
then http://localhost:8080 . Bound to 127.0.0.1 so nothing is exposed on the network.

Persistent page (student 2026-12-15 14:2x: keep the site open, video only while a run plays):
    python -m src.control.live_view            # on the Pi, leave it running
Each demo run then finds port 8080 taken and hands its frames over through FRAME_FILE; between
runs the page shows a waiting screen and picks the video up again by itself.
"""
from __future__ import annotations

import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html><html><head><meta charset="utf-8"><title>ball tracking - live</title>
<style>html,body{margin:0;height:100%;background:#000;overflow:hidden}
img{display:block;width:100vw;height:100vh;object-fit:contain}</style></head>
<body><img id="v" src="/stream" ondblclick="document.documentElement.requestFullscreen()">
<script>const v=document.getElementById("v");
v.onerror=()=>setTimeout(()=>{v.src="/stream?"+Date.now()},1000);</script></body></html>"""
FRAME_FILE = "/dev/shm/esd-live.jpg"   # tmpfs on the Pi: no SD card writes
IDLE_S = 3.0                           # no new frame for this long -> waiting screen


def annotate(image, info, k=1.0):
    """Draw ball, laser spot, aim and status text on a copy of the BGR frame (detection px x k)."""
    import cv2

    frame = image.copy()
    p = lambda u, v: (int(u * k), int(v * k))  # noqa: E731
    t = max(1, int(k))
    ball = info.get("ball")
    if ball is not None:
        cv2.circle(frame, p(ball.u, ball.v), max(2, int(ball.r * k)), (0, 255, 0), t, cv2.LINE_AA)
        cv2.drawMarker(frame, p(ball.u, ball.v), (0, 255, 0), cv2.MARKER_CROSS, int(10 * k), t)
    for other in info.get("others", ()):
        cv2.circle(frame, p(other.u, other.v), max(2, int(other.r * k)), (0, 160, 255), t, cv2.LINE_AA)
    spot = info.get("spot")
    if spot is not None:
        cv2.circle(frame, p(spot[0], spot[1]), int(6 * k), (255, 0, 255), t, cv2.LINE_AA)
    lines = [f"{info.get('pose') or ''} {info.get('phase', '')}  laser {'ON' if info.get('laser_on') else 'off'}",
             info.get("status", "")]
    for i, text in enumerate(lines):
        y = int((12 + 12 * i) * k)
        cv2.putText(frame, text, (4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35 * k, (0, 0, 0), 2 * t, cv2.LINE_AA)
        cv2.putText(frame, text, (4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35 * k, (255, 255, 255), t, cv2.LINE_AA)
    return frame


def idle_jpeg(text="waiting for the next run"):
    import cv2
    import numpy as np

    frame = np.zeros((720, 1280, 3), np.uint8)
    cv2.putText(frame, text, (330, 370), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (200, 200, 200), 2, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return buf.tobytes()


class LiveView:
    def __init__(self, port=8080, host="127.0.0.1", frame_file=FRAME_FILE):
        self._jpeg = None
        self._pending = None
        self._cond = threading.Condition()
        self.frame_file = frame_file
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if not self.path.startswith("/stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(PAGE)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                last = None
                try:
                    while True:
                        with view._cond:
                            view._cond.wait_for(lambda: view._jpeg is not last, timeout=2.0)
                            jpeg = last = view._jpeg
                        if jpeg is None:
                            continue
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                except (BrokenPipeError, ConnectionResetError):
                    return

        try:
            self.server = ThreadingHTTPServer((host, port), Handler)
        except OSError:
            # the persistent page server already holds the port: hand frames to it via frame_file
            self.server = None
        else:
            self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True) if self.server else None

    @property
    def shared(self):
        """True when frames go to the persistent page server instead of an own server."""
        return self.server is None

    def start(self):
        threading.Thread(target=self._encoder, daemon=True).start()
        if self.thread is not None:
            self.thread.start()
        return self

    def serve_file(self, poll_s=0.05, idle_s=IDLE_S, clock=time.monotonic, once=False):
        """Persistent server: stream frames a demo run writes to frame_file; waiting screen between."""
        last_mtime, last_new, idle = None, None, None
        while True:
            try:
                mtime = os.stat(self.frame_file).st_mtime_ns
            except OSError:
                mtime = None
            now = clock()
            if mtime is not None and mtime != last_mtime:
                try:
                    with open(self.frame_file, "rb") as f:
                        jpeg = f.read()
                except OSError:
                    jpeg = None
                if jpeg:
                    last_mtime, last_new = mtime, now
                    self._set(jpeg)
            elif last_new is None or now - last_new > idle_s:
                if idle is None:
                    idle = idle_jpeg()
                if self._jpeg is not idle:
                    self._set(idle)
            if once:
                return
            time.sleep(poll_s)

    def _set(self, jpeg):
        with self._cond:
            self._jpeg = jpeg
            self._cond.notify_all()

    def publish(self, image, info, full=None):
        """Hand the frame to the encoder thread (drawing + JPEG off the control loop).

        full: the camera frame before the detection downscale (1280x720, sharper on the laptop)."""
        with self._cond:
            self._pending = (image, info, full)
            self._cond.notify_all()

    def _render(self, image, info, full):
        import cv2

        if full is not None and full.shape[1] > image.shape[1]:
            frame = annotate(full, info, full.shape[1] / image.shape[1])
        else:
            frame = cv2.resize(annotate(image, info), None, fx=2, fy=2, interpolation=cv2.INTER_LINEAR)
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return buf.tobytes() if ok else None

    def _encoder(self):
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._pending is not None)
                job, self._pending = self._pending, None
            try:
                jpeg = self._render(*job)
            except Exception:  # the view must never stop the demo
                continue
            if jpeg is not None:
                if self.server is None:
                    try:   # atomic: the page server never reads half a file
                        tmp = self.frame_file + ".tmp"
                        with open(tmp, "wb") as f:
                            f.write(jpeg)
                        os.replace(tmp, self.frame_file)
                    except OSError:
                        pass
                self._set(jpeg)

    def close(self):
        if self.server is not None:
            if self.thread is not None and self.thread.is_alive():
                self.server.shutdown()   # only a running serve_forever can be shut down (else it blocks)
            self.server.server_close()


def main():
    import argparse

    p = argparse.ArgumentParser(description="persistent laptop view page (read-only)")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--frame-file", default=FRAME_FILE)
    args = p.parse_args()
    view = LiveView(args.port, frame_file=args.frame_file)
    if view.server is None:
        raise SystemExit(f"port {args.port} is in use (a demo run or another page server)")
    view.thread.start()
    print(f"Page server on 127.0.0.1:{args.port} (laptop: ssh -N -L {args.port}:127.0.0.1:{args.port} labpi, "
          f"then http://localhost:{args.port}). Ctrl+C stops it.", flush=True)
    try:
        view.serve_file()
    except KeyboardInterrupt:
        view.close()


if __name__ == "__main__":
    main()
