"""Zero-dependency dev server exposing the same API as app/api.py.

Useful before `pip install` works, and for quick checks:
    python -m app.devserver --port 8000
"""
from __future__ import annotations

import argparse
import json
import mimetypes
mimetypes.add_type("application/manifest+json", ".webmanifest")
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import service

DIST = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/api/health":
                return self._json(200, service.health())
            if u.path in ("/api/route", "/api/compare"):
                if "from" not in q or "to" not in q:
                    return self._json(400, {"detail": "from and to are required"})
                fn = service.plan if u.path == "/api/route" else service.compare
                return self._json(200, fn(q["from"], q["to"], q.get("profile", "comfortable")))
            if u.path == "/api/network":
                return self._json(200, service.network(q.get("bbox")))
            return self._static(u.path)
        except service.BadRequest as e:
            return self._json(400, {"detail": str(e)})
        except FileNotFoundError as e:
            return self._json(503, {"detail": str(e)})
        except Exception:
            traceback.print_exc()
            return self._json(500, {"detail": "internal error"})

    def _static(self, path: str):
        rel = path.lstrip("/") or "index.html"
        full = os.path.abspath(os.path.join(DIST, rel))
        if not full.startswith(DIST) or not os.path.isfile(full):
            full = os.path.join(DIST, "index.html")
            if not os.path.isfile(full):
                return self._json(404, {"detail": "not found (frontend not built)"})
        with open(full, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(full)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    print(f"Ride Calgary dev server on http://{a.host}:{a.port}")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
