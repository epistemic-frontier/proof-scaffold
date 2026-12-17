"""A narrow stdio binding for read-only tools. No HTTP listener or project imports."""

from __future__ import annotations

import json
import sys
from typing import BinaryIO

from skfd import __version__

from .query import Result
from .tools import Tools

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18")
KEY = "io.modelcontextprotocol/protocolVersion"
SERVER = {"name": "skfd", "version": __version__}
MAX_LINE = 1 << 20


def _error(ident: object, code: int, message: str, **extra: object) -> Result:
    return dict(
        jsonrpc="2.0", id=ident, error=dict(code=code, message=message, **extra)
    )


class Session:
    def __init__(self, tools: Tools) -> None:
        self.tools = tools
        self.initialized = False

    def handle(self, req: object) -> Result | None:
        if (
            not isinstance(req, dict)
            or req.get("jsonrpc") != "2.0"
            or not isinstance(req.get("method"), str)
        ):
            return _error(None, -32600, "Invalid Request")
        method = req["method"]
        if "id" not in req:
            return None
        ident = req["id"]
        if type(ident) not in (int, str):
            return _error(None, -32600, "Invalid request id")
        p = req.get("params", {})
        if not isinstance(p, dict) or not isinstance(p.get("_meta", {}), dict):
            return _error(ident, -32602, "Expected object parameters")
        version = p.get("_meta", {}).get(KEY)
        modern = version is not None
        if modern and version != MODERN:
            return _error(
                ident,
                -32022,
                "Unsupported protocol version",
                data=dict(supported=[MODERN, *LEGACY], requested=version),
            )

        def ok(**body: object) -> Result:
            if modern:
                body["resultType"] = "complete"
            return dict(jsonrpc="2.0", id=ident, result=body)

        if method == "ping":
            return ok()
        if modern and method == "server/discover":
            return ok(
                supportedVersions=[MODERN, *LEGACY],
                capabilities={"tools": {}},
                _meta={"io.modelcontextprotocol/serverInfo": SERVER},
            )
        if not modern and method == "initialize":
            requested = p.get("protocolVersion")
            if not isinstance(requested, str):
                return _error(ident, -32602, "Expected protocolVersion")
            self.initialized = True
            return ok(
                protocolVersion=requested if requested in LEGACY else LEGACY[0],
                serverInfo=SERVER,
                capabilities={"tools": {"listChanged": False}},
            )
        if method not in ("tools/list", "tools/call"):
            return _error(ident, -32601, "Method not found")
        if not modern and not self.initialized:
            return _error(ident, -32002, "Initialize before querying tools")
        if method == "tools/list":
            if p.get("cursor") is not None:
                return _error(ident, -32602, "Invalid cursor")
            return ok(tools=self.tools.tools)
        name = p.get("name")
        args = p.get("arguments", {})
        if (
            not isinstance(name, str)
            or name not in self.tools.handlers
            or not isinstance(args, dict)
        ):
            return _error(ident, -32602, "Unknown tool or invalid arguments")
        try:
            data = self.tools.call(name, args)
        except ValueError as exc:
            return ok(isError=True, content=[{"type": "text", "text": str(exc)}])
        return ok(
            isError=False,
            structuredContent=data,
            content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))],
        )


def run(
    tools: Tools, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None
) -> None:
    inp = stdin if stdin is not None else sys.stdin.buffer
    out = stdout if stdout is not None else sys.stdout.buffer
    session = Session(tools)
    reply: Result | None
    while line := inp.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = inp.readline(MAX_LINE + 1)
            reply = _error(None, -32600, "Request exceeds 1 MiB")
        else:
            try:
                reply = session.handle(json.loads(line.decode("utf-8")))
            except (ValueError, RecursionError):
                reply = _error(None, -32700, "Parse error")
        if reply is not None:
            out.write(json.dumps(reply, separators=(",", ":")).encode("ascii") + b"\n")
            out.flush()
