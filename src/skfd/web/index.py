"""Read-only Web transport. No request can select a filesystem path."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import parse_qs, urlparse

from skfd.knowledge.query import Result
from skfd.knowledge.tools import Tools


def handler(tools: Tools) -> type[BaseHTTPRequestHandler]:
    page = files("skfd.web").joinpath("index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def send(
            self, status: int, body: bytes, kind: str = "application/json"
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            u = urlparse(self.path)
            if u.path in ("/", "/index.html"):
                self.send(200, page, "text/html")
                return
            status = 200
            result: Result
            try:
                q = parse_qs(u.query, keep_blank_values=True, max_num_fields=48)
                if u.path == "/api/ping":
                    result = {"ok": True}
                elif u.path.startswith("/api/index/"):
                    name = u.path.removeprefix("/api/index/")
                    args: Result = {}
                    for k, values in q.items():
                        if k != "exclude" and len(values) != 1:
                            raise ValueError("Repeated parameter")
                        args[k] = values if k == "exclude" else values[0]
                    result = tools.call(name, args, http=True)
                elif u.path in (
                    "/api/graph",
                    "/api/search",
                    "/api/node",
                    "/api/mm_context",
                ):
                    op = u.path[5:]
                    with tools.index.lock:
                        result = tools.index.legacy(
                            op,
                            int(q.get("sid", ["0"])[0]),
                            q.get("q", [""])[0],
                            int(q.get("context", ["6"])[0]),
                        )
                else:
                    result = {"error": "not found"}
                    status = 404
            except (ValueError, OverflowError) as exc:
                status = 404 if str(exc) == "not found" else 400
                result = {"error": str(exc)}
            self.send(status, json.dumps(result).encode())

    return Handler


def serve(tools: Tools, host: str, port: int) -> None:
    with ThreadingHTTPServer((host, port), handler(tools)) as httpd:
        print(
            f"Serving theorem browser on http://{host}:{httpd.server_port}/", flush=True
        )
        httpd.serve_forever()
