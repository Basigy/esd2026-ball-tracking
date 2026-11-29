"""Serve the latest observed frame and its detector result over loopback."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

from .observe import cv2


class PreviewHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            self.respond(200, "text/html; charset=utf-8", self.server.page)
        elif url.path == "/frame":
            complete = self.server.complete
            packet = self.server.latest
            after = parse_qs(url.query).get("after", [""])[0]
            if packet is None or str(packet[0]) == after:
                self.respond(204, complete=complete)
            else:
                _, metadata, jpeg = packet
                self.respond(200, "image/jpeg", jpeg, metadata, complete=complete)
        else:
            self.respond(404)

    def respond(self, status, content_type=None, body=b"", metadata=None, *, complete=False):
        try:
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            if content_type:
                self.send_header("Content-Type", content_type)
            if metadata is not None:
                self.send_header("X-Observation", metadata)
            if complete:
                self.send_header("X-Preview-Status", "complete")
            if status != 204:
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *_):
        pass


class PreviewServer(ThreadingHTTPServer):
    def __init__(self, port, replay):
        self.page = Path(__file__).with_suffix(".html").read_bytes()
        self.latest = None
        self.complete = False
        self.replay = replay
        self.next_frame_at = 0.0
        super().__init__(("127.0.0.1", port), PreviewHandler)

    def __enter__(self):
        self.thread = Thread(target=self.serve_forever, daemon=True)
        self.thread.start()
        print(f"Preview: http://127.0.0.1:{self.server_port}", flush=True)
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.thread.join()
        self.server_close()

    def finish(self):
        self.complete = True
        # Let an active browser see the end of the run before closing the socket.
        sleep(1)

    def publish(self, frame_id, image, box, processing_ms):
        now = monotonic()
        if now < self.next_frame_at:
            return
        self.next_frame_at = now + 0.1
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not ok:
            return
        metadata = json.dumps({
            "frame_id": frame_id,
            "box": [float(value) for value in box] if box is not None else None,
            "processing_ms": round(processing_ms, 1),
            "mode": "replay" if self.replay else "camera",
        }, separators=(",", ":"))
        self.latest = (frame_id, metadata, encoded.tobytes())
