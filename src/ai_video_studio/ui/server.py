"""A small HTTP server for this computer only.

It binds to 127.0.0.1, rejects other Host headers (DNS rebinding), sends no CORS
headers and requires a custom header on every change, so other web pages cannot
drive it.
"""

from __future__ import annotations

import json
import mimetypes
import re
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit

from ai_video_studio.core.errors import StudioError
from ai_video_studio.ui.api import Api

STATIC = Path(__file__).parent / "static"
PAGES = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
MAX_JSON = 2_000_000
MAX_UPLOAD = 300_000_000


class Handler(BaseHTTPRequestHandler):
    api: Api
    server_version = "AIVideoStudio"

    def log_message(self, format: str, *args: Any) -> None:
        pass  # the production log records what matters

    def _host_ok(self) -> bool:
        port = self.server.server_port  # type: ignore[attr-defined]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _headers(self, status: int, content_type: str, length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self'; media-src 'self'; frame-ancestors 'none'",
        )

    def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(data, default=str).encode("utf-8")
        self._headers(status, "application/json", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path) -> None:
        """Send a file, honouring Range so video can be seeked."""
        size = path.stat().st_size
        start, end, status = 0, size - 1, HTTPStatus.OK
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if match and size and any(match.groups()):
            first, last = match.groups()
            if first:
                start, end = int(first), min(int(last or size - 1), size - 1)
            else:
                start = max(0, size - int(last))
            if start > end:
                self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                return
            status = HTTPStatus.PARTIAL_CONTENT
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        # Never let a user-supplied file run as a page in this origin.
        active = ("text/html", "image/svg+xml", "application/javascript", "text/javascript")
        if kind in active and path.parent != STATIC:
            kind = "text/plain"
        self._headers(status, kind, end - start + 1)
        self.send_header("Accept-Ranges", "bytes")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = end - start + 1
            while remaining and (chunk := handle.read(min(65536, remaining))):
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _guard(self, action: Any) -> None:
        try:
            if not self._host_ok():
                self._json({"error": "Forbidden host"}, HTTPStatus.FORBIDDEN)
                return
            action()
        except (BrokenPipeError, ConnectionError):
            pass  # the browser stopped reading, e.g. when seeking
        except StudioError as exc:
            self._json({"error": str(exc), "hint": exc.hint}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._json({"error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_GET(self) -> None:
        self._guard(self._get)

    def do_POST(self) -> None:
        self._guard(lambda: self._change("POST"))

    def do_PUT(self) -> None:
        self._guard(lambda: self._change("PUT"))

    def _get(self) -> None:
        path = urlsplit(self.path).path
        if path in PAGES:
            self._file(STATIC / PAGES[path])
        elif path == "/api/options":
            self._json(self.api.options())
        elif path == "/api/providers":
            self._json(self.api.providers())
        elif path == "/api/projects":
            self._json(self.api.projects())
        elif path == "/api/assets":
            self._json(self.api.assets())
        elif match := re.fullmatch(r"/api/projects/([a-z0-9-]+)", path):
            self._json(self.api.project(match[1]))
        elif match := re.fullmatch(r"/files/(asset)/([a-z0-9_-]+)", path):
            self._file(self.api.file(match[1], match[2], ""))
        elif match := re.fullmatch(r"/files/(project|output)/([a-z0-9-]+)/(.+)", path):
            self._file(self.api.file(match[1], match[2], unquote(match[3])))
        else:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _change(self, method: str) -> None:
        if self.headers.get("X-Studio") != "1":
            self._json({"error": "Missing X-Studio header"}, HTTPStatus.FORBIDDEN)
            return
        url = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        upload = url.path == "/api/assets"
        if not 0 <= length <= (MAX_UPLOAD if upload else MAX_JSON):
            self._json({"error": "Request too large"}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        data = self.rfile.read(length)
        if upload and method == "POST":
            self._json(self.api.add_asset(dict(parse_qsl(url.query)), data))
            return
        try:
            body = json.loads(data or b"{}")
        except json.JSONDecodeError:
            body = None
        if not isinstance(body, dict):
            self._json({"error": "Expected a JSON object"}, HTTPStatus.BAD_REQUEST)
            return
        project = re.fullmatch(r"/api/projects/([a-z0-9-]+)/(\w+)", url.path)
        if method == "POST" and url.path == "/api/projects":
            self._json(self.api.create(body))
        elif method == "POST" and url.path == "/api/presets":
            self._json(self.api.save_preset(body))
        elif project and method == "PUT" and project[2] == "script":
            self._json(self.api.save_script(project[1], body))
        elif project and method == "PUT" and project[2] == "settings":
            self._json(self.api.save_settings(project[1], body))
        elif project and method == "POST" and project[2] == "run":
            self._json(self.api.run(project[1], body))
        elif project and method == "POST" and project[2] == "regenerate":
            self._json(self.api.regenerate(project[1], body))
        else:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


def make_server(root: Path, port: int) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"api": Api(root)})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def serve(root: Path, port: int = 8765, *, open_browser: bool = True) -> None:
    server = make_server(root, port)
    address = f"http://127.0.0.1:{server.server_port}/"
    print(f"AI Video Studio at {address}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    finally:
        server.server_close()
