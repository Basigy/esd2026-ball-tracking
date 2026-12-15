"""Live MJPEG view of the demo for the laptop screen (read-only, no control).

Serves the latest annotated camera frame at http://127.0.0.1:<port>/ on the Pi.
Open it on the laptop through an ssh tunnel: ssh -N -L 8080:127.0.0.1:8080 labpi
then http://localhost:8080 . Bound to 127.0.0.1 so nothing is exposed on the network.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html><html><head><meta charset="utf-8"><title>ball tracking - live</title>
<style>html,body{margin:0;height:100%;background:#000;overflow:hidden}
img{display:block;width:100vw;height:100vh;object-fit:contain}</style></head>
<body><img src="/stream" ondblclick="document.documentElement.requestFullscreen()"></body></html>"""


GUIDE_V = 95   # detection px


def annotate(image, info, k=1.0):
    """Draw ball, laser spot, aim and status text on a copy of the BGR frame (detection px x k)."""
    import cv2

    frame = image.copy()
    p = lambda u, v: (int(u * k), int(v * k))  # noqa: E731
    t = max(1, int(k))
    # Ball placement guide: today's hits were all with the ball centre below v=95 (r >= 14 px);
    # at v=75 (r 7) the laser dot could not be seen (rig 2026-12-15 13:0x).
    y = int(GUIDE_V * k)
    for x in range(0, frame.shape[1], int(12 * k)):
        cv2.line(frame, (x, y), (x + int(6 * k), y), (0, 200, 255), t)
    cv2.putText(frame, "place balls below this line", (int(4 * k), y - int(4 * k)), cv2.FONT_HERSHEY_SIMPLEX,
                0.3 * k, (0, 200, 255), t, cv2.LINE_AA)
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


class LiveView:
    def __init__(self, port=8080, host="127.0.0.1"):
        self._jpeg = None
        self._pending = None
        self._cond = threading.Condition()
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path != "/stream":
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

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        threading.Thread(target=self._encoder, daemon=True).start()
        self.thread.start()
        return self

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
                with self._cond:
                    self._jpeg = jpeg
                    self._cond.notify_all()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
