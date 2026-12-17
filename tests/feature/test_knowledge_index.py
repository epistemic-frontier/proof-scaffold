from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from skfd.cli import main
from skfd.knowledge import mcp
from skfd.knowledge.build import build
from skfd.knowledge.query import Index
from skfd.knowledge.tools import NAMES, Tools
from skfd.verifier.mmverify import MMError
from skfd.web import index as web

SOURCE = rb"""$c |- class ( ) -> /\ e. Grp Mnd Smgrp $.
$v X Y $.
vx $f class X $.
vy $f class Y $.
cg $a class Grp $.
cm $a class Mnd $.
cs $a class Smgrp $.
gm $a |- ( X e. Grp -> X e. Mnd ) $.
ms $a |- ( X e. Mnd -> X e. Smgrp ) $.
gs $a |- ( X e. Grp -> X e. Smgrp ) $.
wrong $a |- ( X e. Smgrp -> Y e. Grp ) $.
${
  $d X Y $.
  e $e |- Y e. Mnd $.
  law $a |- ( X e. Smgrp -> X e. Grp ) $.
$}
both $a |- ( ( X e. Mnd /\ X e. Grp ) -> X e. Smgrp ) $.
$( The unused ms in the compressed header must never appear as a call. $)
copy $p |- ( X e. Grp -> X e. Mnd ) $= ( gm ms ) AB $.
again $p |- ( X e. Grp -> X e. Mnd ) $= vx copy $.
"""


@pytest.fixture
def tools(tmp_path: Path) -> Iterator[Tools]:
    (tmp_path / "law.md").write_text("a private note", encoding="utf-8")
    db = tmp_path / "demo.sqlite"
    build(SOURCE, db, source="demo.mm", wiki=tmp_path)
    with closing(Index(db)) as index:
        yield Tools(index)


def test_decoded_dependencies_and_scope(tools: Tools) -> None:
    ix = tools.index
    assert ix.index_info()["dependencies"] == 2
    assert ix.proof_neighbors("copy")["items"] == ["gm"]
    assert ix.proof_neighbors("copy", "used_by", True)["items"] == ["again"]
    assert ix.proof_neighbors("ms", "used_by")["items"] == []
    law = ix.assertion("law")
    assert [h["label"] for h in law["hypotheses"]] == ["vx", "vy", "e"]
    assert law["dv"] == [["X", "Y"]]
    assert law["membership_classes"] == ["Mnd", "Smgrp"]
    assert ix.assertion("again")["dv"] == []
    assert ix.mm_context("gm", 0)["lines"] == [
        {"no": 8, "text": SOURCE.splitlines()[7].decode()}
    ]
    assert ix.search("note", "wiki")["items"][0]["label"] == "law"
    assert ix.search("grp", "statement", limit=1)["next_offset"] == 1
    assert ix.search("copy")["total"] == 1
    assert ix.concepts("GRP")["total"] == 2
    with pytest.raises(sqlite3.OperationalError):
        ix.db.execute("DELETE FROM node")


def test_paths_are_strict_and_suggestions_are_not_proofs(tools: Tools) -> None:
    ix = tools.index
    assert ix.index_info()["implications"] == 5
    assert not ix.concept_path("Grp", "Mnd", "gm")["found"]
    assert not ix.concept_path("Smgrp", "Grp", "again")["found"]
    assert ix.concept_path("Grp", "Grp", "gm")["found"]
    assert ix.concept_path("Grp", "Smgrp", "copy")["witness"][0]["label"] == "gs"
    path = ix.concept_path("Grp", "Smgrp", "gs")
    assert [step["label"] for step in path["witness"]] == ["gm", "ms"]
    assert ix.concept_path("Grp", "Smgrp", "copy", ["gs"])["witness"] == path["witness"]
    assert not ix.concept_path("Grp", "Smgrp", "copy", ["gs", "ms"])["found"]
    result = ix.theory_candidates("Grp", "copy", "law", ["gs"])
    assert result["items"] == [
        dict(law="law", matched_class="Mnd", via=["gm"]),
        dict(law="law", matched_class="Smgrp", via=["gm", "ms"]),
    ]
    assert not result["verified_application"]
    assert ix.theory_candidates("Grp", "copy", "both", limit=1)["total"] == 2
    assert not ix.theory_candidates("Grp", "copy", "law", ["law"])["items"]
    assert not ix.theory_candidates("Grp", "law", "law")["items"]


def test_atomic_verified_build_and_pinned_readers(tmp_path: Path) -> None:
    db = tmp_path / "out.sqlite"
    with pytest.raises(ValueError, match="SHA-256"):
        build(SOURCE, db, source="db", expected="0" * 64)
    with pytest.raises(ValueError, match="self-contained"):
        build(b"$[ another.mm $]", db, source="db")
    with pytest.raises(ValueError, match="no assertions"):
        build(b"$( $[ another.mm $] $)", db, source="db")
    assert not db.exists()
    build(SOURCE, db, source="db", expected=hashlib.sha256(SOURCE).hexdigest())
    original = db.read_bytes()
    with pytest.raises(FileExistsError):
        build(SOURCE, db, source="db")
    with pytest.raises(MMError):
        build(SOURCE.replace(b"AB $.", b"AC $."), db, source="db", force=True)
    assert original == db.read_bytes()
    with closing(Index(db)) as before:
        (tmp_path / "gm.md").write_text("new")
        build(SOURCE, db, source="db", wiki=tmp_path, force=True)
        with closing(Index(db)) as after:
            assert before.meta["sha256"] == after.meta["sha256"]
            assert before.meta["snapshot"] != after.meta["snapshot"]
            assert before.assertion("gm")["wiki"] == ""
            assert after.assertion("gm")["wiki"] == "new"
    db.write_bytes(b"unrelated")
    with pytest.raises(ValueError, match="unrelated"):
        build(SOURCE, db, source="db", force=True)
    assert db.read_bytes() == b"unrelated"
    with pytest.raises(ValueError, match="source"):
        build(SOURCE, tmp_path / "out.mm", source="db")
    with pytest.raises(ValueError, match="not found"):
        Index(tmp_path / "missing")
    old = tmp_path / "old"
    with closing(sqlite3.connect(old)) as con:
        con.execute("CREATE TABLE meta (key TEXT,value TEXT)")
    with pytest.raises(ValueError, match="Unsupported"):
        Index(old)


def test_compressed_saved_formula_is_not_a_dependency(tmp_path: Path) -> None:
    src = b"""$c |- A $.
ax $a |- A $.
${
first $e |- A $.
second $e |- A $.
combine $a |- A $.
$}
result $p |- A $= ( ax combine ) AZCB $.
"""
    db = tmp_path / "saved.sqlite"
    build(src, db, source="saved")
    with closing(Index(db)) as ix:
        assert ix.proof_neighbors("result")["items"] == ["ax", "combine"]


@pytest.mark.parametrize(
    "name,params",
    [
        ("close", {}),
        ("index_info", {"path": "other.sqlite"}),
        ("search", {"mode": "invalid"}),
        ("assertion", {}),
        ("assertion", {"label": "missing"}),
        ("search", {"query": "a" * 513}),
        ("mm_context", {"label": "gm", "radius": 51}),
        ("search", {"limit": True}),
        ("search", {"offset": -1}),
        ("proof_neighbors", {"label": "gm", "logical_only": 1}),
        (
            "theory_candidates",
            {"start": "Grp", "before": "again", "exclude": ["gm"] * 33},
        ),
        (
            "concept_path",
            {
                "start": "Grp",
                "target": "Mnd",
                "before": "again",
                "exclude": ["missing"],
            },
        ),
        ("concept_path", {"start": "none", "target": "Mnd", "before": "again"}),
        ("concept_path", {"start": "Grp", "target": "none", "before": "again"}),
    ],
)
def test_tool_boundaries(tools: Tools, name: str, params: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        tools.call(name, params)


def test_same_web_and_protocol_and_old_routes(tools: Tools) -> None:
    with ThreadingHTTPServer(("127.0.0.1", 0), web.handler(tools)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def fetch(path: str) -> bytes:
            with urlopen(
                f"http://127.0.0.1:{server.server_port}/" + path, timeout=5
            ) as response:
                return response.read()

        try:
            assert b"Mathematical structures" in fetch("")
            args = dict(
                start="Grp", target="Smgrp", before="copy", exclude=["gs", "both"]
            )
            p = {
                "name": "concept_path",
                "arguments": args,
                "_meta": {mcp.KEY: mcp.MODERN},
            }
            reply = mcp.Session(tools).handle(
                dict(jsonrpc="2.0", method="tools/call", id=0, params=p)
            )
            actual = json.loads(
                fetch(
                    "api/index/concept_path?start=Grp&target=Smgrp&before=copy&exclude=gs&exclude=both"
                )
            )
            assert reply and actual == reply["result"]["structuredContent"]
            assert actual["snapshot"] == tools.index.meta["snapshot"]
            page = json.loads(
                fetch("api/index/proof_neighbors?label=copy&logical_only=true&limit=1")
            )
            assert page["items"] == ["gm"]
            assert json.loads(fetch("api/ping"))["ok"]
            assert (
                json.loads(fetch("api/search?q=note"))["results"][0]["label"] == "law"
            )
            graph = json.loads(fetch("api/graph"))
            sid = tools.index.ids["copy"]
            assert graph["edges"][str(sid)] == [tools.index.ids["gm"]]
            assert json.loads(fetch(f"api/node?sid={sid}"))["reverse_deps"] == [
                tools.index.ids["again"]
            ]
            assert (
                json.loads(fetch(f"api/mm_context?sid={sid}&context=0"))["label"]
                == "copy"
            )
            for path, status in [
                ("other", 404),
                ("api/node?sid=999", 404),
                ("api/index/search?limit=1&limit=2", 400),
                ("api/index/search?offset=bad", 400),
            ]:
                with pytest.raises(HTTPError) as err:
                    fetch(path)
                assert err.value.code == status
        finally:
            server.shutdown()
            thread.join()


def test_stdio_lifecycle_parse_recovery_and_tool_errors(tools: Tools) -> None:
    def rpc(n: int, method: str, **kw: object) -> bytes:
        return (
            json.dumps(dict(jsonrpc="2.0", method=method, id=n, params=kw)).encode()
            + b"\n"
        )

    data = b"bad\n" + b"x" * (mcp.MAX_LINE + 1) + b"\n" + rpc(0, "tools/list")
    data += rpc(1, "initialize", protocolVersion="2025-06-18")
    data += b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
    data += rpc(2, "tools/list") + rpc(
        3, "tools/call", name="assertion", arguments={"label": "ms"}
    )
    data += rpc(4, "tools/call", name="search", arguments={"limit": 0}) + rpc(
        5, "tools/call", name="exec"
    )
    data += rpc(6, "not/a/method") + rpc(
        7, "server/discover", _meta={mcp.KEY: mcp.MODERN}
    )
    data += rpc(8, "tools/list", _meta={mcp.KEY: "unsupported"}) + rpc(9, "ping")
    buf = io.BytesIO()
    mcp.run(tools, io.BytesIO(data), buf)
    replies = [json.loads(line) for line in buf.getvalue().splitlines()]
    assert [r["error"]["code"] for r in replies[:3]] == [-32700, -32600, -32002]
    a, b, c, d, e, f, g, h, i = replies[3:]
    assert a["result"]["protocolVersion"] == "2025-06-18"
    assert [t["name"] for t in b["result"]["tools"]] == list(NAMES)
    assert all(t["annotations"]["readOnlyHint"] for t in b["result"]["tools"])
    assert c["result"]["structuredContent"] == tools.call("assertion", {"label": "ms"})
    assert d["result"]["isError"] and e["error"]["code"] == -32602
    assert (
        f["error"]["code"] == -32601
        and g["result"]["supportedVersions"][0] == mcp.MODERN
    )
    assert h["error"]["code"] == -32022 and i["result"] == {}


def test_project_build_serve_and_harness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--root", str(tmp_path)]
    assert main([*base, "init-pkg", "index_demo"]) == 0
    assert main([*base, "skill", "install"]) == 0
    capsys.readouterr()
    assert main([*base, "index", "build", "index_demo"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["assertions"] == 1
    seen = []

    def check(t: Tools, host: str, port: int) -> None:
        assert t.index.index_info()["assertions"] == 1
        key = next(iter(t.index.ids))
        assert t.index.assertion(key)["origin_module_id"] == "index_demo"
        seen.append(t.index.meta["snapshot"])

    monkeypatch.setattr(web, "serve", check)
    assert main([*base, "serve", "index_demo"]) == 0
    (tmp_path / "src" / "index_demo" / "build.py").write_text(
        'raise AssertionError("must not execute")'
    )
    assert main([*base, "serve", "--index", info["index"]]) == 0
    assert seen == [info["snapshot"], info["snapshot"]]
    assert main([*base, "harness", "doctor"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] and report["snapshot"] == info["snapshot"]
    assert report["project_skill"] == {"codex": "current", "claude": "missing"}
    assert "knowledge" in report["bundled_topics"]
    assert main([*base, "serve", "--index", info["index"], "--wiki-dir", "."]) == 1


def test_mm_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "input.mm").write_bytes(SOURCE)
    base = ["--root", str(tmp_path)]
    assert main([*base, "index", "build", "input.mm", "-o", "data.sqlite"]) == 0
    assert json.loads(capsys.readouterr().out)["source"] == "input.mm"
    assert main([*base, "index", "build", "input.mm", "-o", "input.mm", "--force"]) == 1
    assert main([*base, "mcp", "--index", "missing.sqlite"]) == 1
    assert "Index not found" in capsys.readouterr().err


def test_real_cross_unit_proof_and_origin(tmp_path: Path) -> None:
    base = tmp_path / "src" / "index_base"
    use = tmp_path / "src" / "index_user"
    for module in (base, use):
        module.mkdir(parents=True)
        (module / "__init__.py").touch()
        deps = '["index_base"]' if module == use else "[]"
        (module / "pyproject.toml").write_text(
            f'[project]\nname = "{module.name}"\n[tool.skfd]\nbuild-dependencies = {deps}\n'
        )
    (base / "build.py").write_text("""from skfd.api_v2 import BuildContextV2

def build(ctx: BuildContextV2) -> None:
    mm = ctx.mm
    tc = mm.sym.const("|-")
    x = mm.sym.const("Fact")
    ax = mm.sym.label("ax")
    mm.a(ax, tc=tc, expr=[x])
    mm.export(tc, x, ax)
""")
    (use / "build.py").write_text("""from skfd.api_v2 import BuildContextV2

def prove_copy(ctx: BuildContextV2) -> None:
    'A cross-module statement.'
    base = ctx.deps["index_base"]
    th = ctx.mm.sym.label("copy")
    ctx.mm.p(th, tc=base["|-"], expr=[base["Fact"]], proof=[base["ax"]])
    ctx.mm.export(th)

def build(ctx: BuildContextV2) -> None:
    prove_copy(ctx)
""")
    assert main(["--root", str(tmp_path), "index", "build", "index_user"]) == 0
    with closing(Index(tmp_path / "target/skfd-index.sqlite")) as ix:
        assert ix.proof_neighbors("copy")["items"] == ["ax"]
        assert ix.proof_neighbors("ax", "used_by")["items"] == ["copy"]
        assert ix.assertion("ax")["origin_module_id"] == "index_base"
        th = ix.assertion("copy")
        assert th["origin"]["file"] == str(Path("src/index_user/build.py"))
        assert th["docstring"] == "A cross-module statement."
