"""Opt-in loopback calculator. Only packaged assets and one JSON endpoint."""

from __future__ import annotations

import json
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from threading import BoundedSemaphore

_ASSETS = {
    "/": ("index.html", "text/html"),
    "/calculator.css": ("calculator.css", "text/css"),
    "/calculator.js": ("calculator.js", "text/javascript"),
}
_BUSY = "This calculation is still undecided. Try a simpler expression or use the Python library."


def run_worker(body: bytes, *, timeout: float = 15) -> dict:
    """Resource failures are always inconclusive. Never invent a result."""
    try:
        p = subprocess.run(
            [sys.executable, "-m", "schanuel.web_worker"],
            input=body,
            capture_output=True,
            timeout=timeout,
            check=True,
        )
        return json.loads(p.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return {"error": _BUSY}


class _Handler(BaseHTTPRequestHandler):
    server: CalculatorServer

    def log_message(self, *args):
        # Calculations stay out of access logs.
        pass

    def _send(self, status: int, data: bytes, mime: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: int, **fields) -> None:
        self._send(status, json.dumps(fields).encode(), "application/json")

    def _local(self) -> bool:
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin") in (
            None,
            f"http://{host}",
        )

    def do_GET(self) -> None:
        if not self._local():
            return self._json(403, error="Use the local address printed by the calculator.")
        if self.path not in _ASSETS:
            return self._json(404, error="No such page.")
        path, mime = _ASSETS[self.path]
        self._send(200, files("schanuel").joinpath("static", path).read_bytes(), mime)

    def do_POST(self) -> None:
        if not self._local():
            return self._json(403, error="Use the local address printed by the calculator.")
        if self.path != "/calculate":
            return self._json(404, error="No such page.")
        if self.headers.get_content_type() != "application/json":
            return self._json(415, error="Expected a JSON calculation.")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._json(400, error="Missing request length.")
        if not 0 < length <= 32_768:
            return self._json(413, error="Shorten the calculation and try again.")
        if not self.server.slots.acquire(blocking=False):
            return self._json(503, error="Two calculations are already running. Try again shortly.")
        try:
            self.connection.settimeout(5)
            body = self.rfile.read(length)
            record = run_worker(body)
            self._json(422 if "error" in record else 200, **record)
        except TimeoutError:
            self._json(408, error="The request took too long. Please try again.")
        finally:
            self.server.slots.release()


class CalculatorServer(ThreadingHTTPServer):
    def __init__(self, port: int = 0):
        if not 0 <= port <= 65535:
            raise ValueError("Choose a port between 0 and 65535.")
        self.slots = BoundedSemaphore(2)
        super().__init__(("127.0.0.1", port), _Handler)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


def serve(port: int = 0) -> int:
    with CalculatorServer(port) as server:
        print(f"Open {server.url} on this computer. Press Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
