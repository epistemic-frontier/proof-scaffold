"""Non-mutating preflight for local agent tools. Never dispatch a worker."""

from __future__ import annotations

import json
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from skfd.skill_install import check_installation, skill_topics

from .mcp import LEGACY
from .query import Index, Result
from .tools import NAMES


def doctor(path: Path, root: Path) -> Result:
    with closing(Index(path)) as index:
        expected = index.index_info()
    topics = skill_topics()
    if (
        not {"overview", "knowledge", "witness", "coordinator", "proof-cost", "extract"}
        <= topics.keys()
    ):
        raise ValueError("Incomplete bundled proof guides")
    installed = {}
    details = {}
    for host, folder in (("codex", ".agents"), ("claude", ".claude")):
        dest = root / folder / "skills/proofscaffold-prove"
        if not dest.exists() and not dest.is_symlink():
            installed[host] = "missing"
            continue
        issues = check_installation(dest)
        installed[host] = "different" if any(issues.values()) else "current"
        details[host] = issues
    requests: list[Result] = [
        dict(
            id=1,
            method="initialize",
            params=dict(
                protocolVersion=LEGACY[0],
                capabilities={},
                clientInfo=dict(name="skfd-harness", version="1"),
            ),
        ),
        dict(method="notifications/initialized"),
        dict(id=2, method="tools/list"),
        dict(id=3, method="tools/call", params={"name": "index_info", "arguments": {}}),
    ]
    argv = [
        sys.executable,
        "-P",
        "-m",
        "skfd.cli",
        "mcp",
        "--index",
        str(path.resolve()),
    ]
    child = subprocess.run(
        argv,
        input="".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    try:
        hello, listing, info = [json.loads(line) for line in child.stdout.splitlines()]
        if (
            [r["id"] for r in (hello, listing, info)] != [1, 2, 3]
            or hello["result"]["protocolVersion"] != LEGACY[0]
            or [tool["name"] for tool in listing["result"]["tools"]] != list(NAMES)
            or info["result"]["structuredContent"] != expected
        ):
            raise ValueError("MCP tool set or snapshot mismatch")
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid MCP response") from exc
    return dict(
        ok="different" not in installed.values(),
        skill_issues=details,
        snapshot=expected["snapshot"],
        tools=NAMES,
        project_skill=installed,
        bundled_topics=sorted(topics),
        stdio=dict(command=argv[0], args=argv[1:]),
    )
