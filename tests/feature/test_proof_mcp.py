"""Exercise the advertised proof surface over both stdio protocol variants."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Iterator

import pytest
from skfd.knowledge.build import build
from skfd.knowledge.harness import doctor
from skfd.knowledge.mcp import Session, KEY, MODERN
from skfd.knowledge.query import Index
from skfd.knowledge.tools import Tools, NAMES, PROOF_NAMES, INDEX_NAMES
from skfd.proof.cost import CostIndex
from skfd.skill_install import install_skill
from tests.feature.test_coherent import _signatures
from tests.feature.test_lemma_extraction import chains
from tests.feature.test_proof_cost import DB

ROOT = Path(__file__).parents[2]


@contextmanager
def session(path: Path, data: bytes) -> Iterator[Any]:
    build(data, path, source="original.mm")
    original = hashlib.sha256(path.read_bytes()).digest()
    with closing(Index(path)) as index:
        tools = Tools(index)
        sess = Session(tools)

        def call(name: str, *, error: bool = False, **kw: Any) -> Any:
            if name in PROOF_NAMES:
                kw.setdefault("snapshot", index.meta["snapshot"])
            res: Any = sess.handle(
                dict(
                    jsonrpc="2.0",
                    id=1,
                    method="tools/call",
                    params=dict(name=name, arguments=kw, _meta={KEY: MODERN}),
                )
            )
            answer = res["result"]
            assert answer["isError"] == error, str(answer)[:200]
            if error:
                return answer["content"][0]["text"]
            out = answer["structuredContent"]
            assert json.loads(answer["content"][0]["text"]) == json.loads(
                json.dumps(out)
            )
            assert out["snapshot"] == index.meta["snapshot"]
            return out

        yield call, tools
    assert hashlib.sha256(path.read_bytes()).digest() == original


def test_costs_rules_check_and_boundary(tmp_path: Path) -> None:
    with session(tmp_path / "cost.sqlite", DB) as (rpc, t):
        assert rpc("proof_profile", target="dup", work=[10])["expanded_work"] == 21
        huge = rpc("proof_profile", target="dup", work=[2**53 - 1])
        assert huge["expanded_work"] == str(2**54 - 1)
        assert rpc("proof_trace", target="last", labels=["T"])["rows"]
        assert (
            rpc("proof_rank", rules=["P", "Q"], objective="work")["ranking"][0]["rule"]
            == "Q"
        )
        assert rpc("proof_rank", like="P", objective="multiplicity")["ranking"]
        advice = rpc("proof_advise", target="T", like="P", sketch=["h", "P"])
        rpn = advice["candidates"]["selected"]["rpn"]
        assert (
            rpc("proof_check", target="T", rpn=list(rpn))["status"]
            == "accepted_locally"
        )
        assert rpc("proof_reuse", target="long")["helper"]
        assert rpc("proof_check", target="T", rpn=["h", "T"], error=True)
        assert rpc("proof_profile", target="T", work=[True], error=True)
        assert rpc("proof_profile", target="missing", error=True)
        assert rpc("proof_rank", like="P", rules=["Q"], error=True)
        assert rpc("proof_trace", target="last", snapshot="stale", error=True)
        assert rpc("proof_trace", target="last", limit=0, error=True)
        assert rpc("proof_extract", knife="/bin/false", error=True)
        assert rpc("proof_extract", output="anything.mm", error=True)
        assert rpc("proof_extract", only=[1], error=True)
        assert rpc("witness_design", sources=["T"], cuts="unknown", error=True)
        assert rpc("witness_design", sources=["T"], premise_cost=True, error=True)
        assert rpc("proof_artifact", sha256="other", error=True)
        assert rpc("proof_reuse", target="T", spec="{}", error=True)
        assert (
            rpc(
                "observer_cover",
                spec='{"schema":"skfd.phases.v1","order":3,"boundary":"strict"}',
            )["snapshot_checked"]
            is False
        )
        for name in PROOF_NAMES:
            with pytest.raises(ValueError):
                t.call(name, {}, http=True)
        for kind in ("dual", "dual_lift"):
            checked = rpc("witness_study", kind=kind)
            assert checked["mmverify"] and checked["artifact"]["text"].encode() == DB
            assert checked["study_artifact"]["bytes"] == 0
        assert rpc("witness_study", kind="premises")["artifact"]["bytes"] == 0
        for kind in ("lift", "sync", "rigidity", "observer", "reverse"):
            assert rpc("witness_study", kind=kind, error=True)
        assert rpc("proof_profile", target="dup")["excess_uses"] == 1


def test_extract_and_read_checked_artifact(tmp_path: Path) -> None:
    with session(tmp_path / "mine.sqlite", chains()) as (rpc, _):
        result = rpc("proof_extract", depth=2, limit=1)
        assert (
            result["mmverify"] and result["helpers"] and result["operations_saved"] > 0
        )
        sha = result["artifact"]["sha256"]
        assert result["after_sha256"] == sha
        assert rpc("proof_diff", sha256=sha)["uniform_risks"] == []
        assert rpc("proof_diff", sha256=sha, protect=["t0"], error=True)
        chunk = rpc("proof_artifact", sha256=sha)
        assert base64.b64decode(chunk["base64"]) == result["artifact"]["text"].encode()
        assert rpc("proof_artifact", sha256=sha, offset=chunk["bytes"] + 1, error=True)


def test_design_and_paged_certificate(tmp_path: Path) -> None:
    data = _signatures()
    with session(tmp_path / "design.sqlite", data) as (rpc, _):
        labels = ["testsylan9bb", "testsylan9bbr", "test3bian12i"]
        discovered = rpc("witness_scopes")["coherent_lifts"]
        assert all("joint_design" in discovered[label] for label in labels)
        assert rpc("witness_coherent", sources=labels[:1], mode="coordinates")[
            "mmverify"
        ]
        extra = [
            "( ( ta <-> ( ps <-> ( ps <-> ( ta <-> ch ) ) ) ) <-> ch )",
            "( ( ps <-> ( ta <-> ( ps <-> ( ta <-> ch ) ) ) ) <-> ch )",
            "( ( ch <-> ( ta <-> ( ph <-> ( ch <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )",
            "( ( th <-> ( ta <-> ( ph <-> ( th <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )",
        ]
        result = rpc(
            "witness_design",
            sources=labels,
            cuts="patterns",
            also_prove=extra,
            certificate=True,
        )
        assert (result["required"], result["delta"], result["mmverify"]) == (
            40,
            1457,
            True,
        )
        sha = result["report_artifact"]["sha256"]
        raw = b""
        while True:
            part = rpc("proof_artifact", sha256=sha, offset=len(raw))
            raw += base64.b64decode(part["base64"])
            if part["next_offset"] is None:
                break
        assert hashlib.sha256(raw).hexdigest() == sha
        report = json.loads(raw)
        assert report["certificate"] and report["artifact"] == result["artifact"]
        proof = result["artifact"]["text"].encode()
        assert (
            CostIndex.read(data + proof).operations - CostIndex.read(data).operations
            == 1457
        )


def test_team_inline_only(tmp_path: Path) -> None:
    source = ROOT / "examples/agent_team"
    manifest = json.loads((source / "task.json").read_text())
    args = dict(
        task=json.dumps(manifest),
        approved_axioms=(source / "axioms.policy").read_text(),
        expected_exports=(source / "exports.policy").read_text(),
    )
    replies = [
        (source / "replay/responses" / (k + ".json")).read_text()
        for k in manifest["commit_order"]
    ]
    with session(
        tmp_path / "team.sqlite", (source / "diamond.source").read_bytes()
    ) as (rpc, _):
        packets = rpc("proof_team", **args)
        assert set(packets["packets"]) == set(manifest["targets"])
        assert (
            rpc("proof_team", **args, responses=replies[:1])["status"]
            == "accepted_locally"
        )
        assert rpc("proof_team", **args, responses=replies[:1] * 2, error=True)
        assert rpc(
            "proof_team",
            **args,
            responses=[replies[0].replace("mp", "bad")],
            error=True,
        )
        integrated = rpc("proof_team", **args, responses=list(reversed(replies)))
        assert integrated["mmverify"] and integrated["knife"] is False
        assert integrated["status"] == "integrated_preview"
        manifest["base"] = "/no/such/seed"
        args["task"] = json.dumps(manifest)
        assert rpc("proof_team", **args)["task_sha256"] != packets["task_sha256"]


@pytest.mark.parametrize(
    "copy",
    [
        DB,
        DB.rstrip(),
        DB.replace(b"\n", b"\r\n"),
        DB.replace(b"\n", b"\r\n", 1).rstrip(),
    ],
)
def test_source_matches_exact_bytes_and_legacy_digest(
    tmp_path: Path, copy: bytes
) -> None:
    path = tmp_path / "legacy.sqlite"
    build(copy, path, source="a")
    with closing(Index(path)) as idx:
        assert idx.source_bytes() == copy
    with closing(sqlite3.connect(path)) as db:
        db.execute("DROP TABLE line_ending")
        db.commit()
    with closing(Index(path)) as idx:
        if b"\r\n" in copy and b"\n" in copy.replace(b"\r\n", b""):
            with pytest.raises(ValueError, match="digest"):
                idx.source_bytes()
        else:
            assert idx.source_bytes() == copy


def test_doctor_and_portable_documentation(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    build(DB, path, source="team")
    codex = install_skill(tmp_path, host="codex", force=False)
    claude = install_skill(tmp_path, host="claude", force=False)
    for root in (codex, claude):
        for page in root.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", page.read_text()):
                if not link.startswith(("https://", "http://", "#")):
                    dest = (page.parent / link.split("#")[0]).resolve()
                    assert dest.is_relative_to(root.resolve()) and dest.is_file(), link
    guide = (codex / "references/knowledge.md").read_text()
    assert set(re.findall(r"^\| `([a-z_]+)` \|", guide, re.M)) == set(NAMES)
    assert set(INDEX_NAMES).isdisjoint(PROOF_NAMES)
    (codex / "references/witness.md").unlink()
    (claude / "SKILL.md").write_bytes(b"local edits")
    out: Any = doctor(path, tmp_path)
    assert not out["ok"] and set(out["project_skill"].values()) == {"different"}
    assert out["skill_issues"]["codex"]["missing"] == ["references/witness.md"]
    assert out["skill_issues"]["claude"]["different"] == ["SKILL.md"]
