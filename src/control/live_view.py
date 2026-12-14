"""Live MJPEG view of the demo for the laptop screen (read-only, no control).

Serves the latest annotated camera frame at http://127.0.0.1:<port>/ on the Pi.
Open it on the laptop through an ssh tunnel: ssh -N -L 8080:127.0.0.1:8080 labpi
then http://localhost:8080 . Bound to 127.0.0.1 so nothing is exposed on the network.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html><html><head><meta charset="utf-8"><title>ball tracking - live</title>
<style>body{margin:0;background:#111;color:#ddd;font:14px sans-serif;text-align:center}
img{width:min(96vw,1280px);image-rendering:auto;margin-top:12px}</style></head>
<body><img src="/stream"></body></html>"""


def annotate(image, info):
    """Draw ball, laser spot, aim and status text on a copy of the BGR frame."""
    import cv2

    frame = image.copy()
    ball = info.get("ball")
    if ball is not None:
        cv2.circle(frame, (int(ball.u), int(ball.v)), max(2, int(ball.r)), (0, 255, 0), 1, cv2.LINE_AA)
        cv2.drawMarker(frame, (int(ball.u), int(ball.v)), (0, 255, 0), cv2.MARKER_CROSS, 8, 1)
    for other in info.get("others", ()):
        cv2.circle(frame, (int(other.u), int(other.v)), max(2, int(other.r)), (0, 160, 255), 1, cv2.LINE_AA)
    spot = info.get("spot")
    if spot is not None:
        cv2.circle(frame, (int(spot[0]), int(spot[1])), 5, (255, 0, 255), 1, cv2.LINE_AA)
    lines = [f"{info.get('pose') or ''} {info.get('phase', '')}  laser {'ON' if info.get('laser_on') else 'off'}",
             info.get("status", "")]
    for i, text in enumerate(lines):
        y = 12 + 12 * i
        cv2.putText(frame, text, (4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 2, cv2.LINE_AA)
        cv2.putText(frame, text, (4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (255, 255, 255), 1, cv2.LINE_AA)
    return frame


class LiveView:
    def __init__(self, port=8080, host="127.0.0.1"):
        self._jpeg = None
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
        self.thread.start()
        return self

    def publish(self, image, info):
        import cv2

        frame = annotate(image, info)
        frame = cv2.resize(frame, None, fx=2, fy=2, interpolation=cv2.INTER_LINEAR)
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            with self._cond:
                self._jpeg = buf.tobytes()
                self._cond.notify_all()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
