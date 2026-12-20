"""Regression tests for discovery, global repricing and the publication guard."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import pytest

from skfd.cli import main
from skfd.proof.cost import CostIndex
from skfd.proof.cost_cli import register
from skfd.proof.optimize import optimize
from tests.feature.test_lemma_extraction import chains
from tests.feature.test_proof_mcp import session

BASE = b"""
$c |- term A B P G $.
$v x $. fx $f term x $.
ca $a term A $. cb $a term B $.
a $a |- P A A $.
${ h $e |- P x x $. widen $a |- P B B $. $}
${ e $e |- P x x $. finish $a |- G $. $}
"""
DIRECT = BASE + b"t $p |- G $= cb ca a widen finish $."
DUP = (
    BASE
    + b"""
b $a |- P B B $.
${ hu $e |- P x x $. discard $p |- P B B $= b $. $}
${ u $e |- P A A $. t $p |- G $= cb ca u discard finish $. $}
"""
)


def test_hidden_argument_and_ordered_evidence() -> None:
    result = optimize(DIRECT, only=["t"], endpoint="t")
    assert b"ca a finish" in result.data
    r = result.report
    assert r["operations_delta"] == -2 and not r["regressions"]
    assert r["selected"] == ["t"]
    event = r["observations"][0]
    assert event["variable"] == "x" and event["rule"] == "finish"
    assert event["premises"] == [dict(label="e", formula="|- P A A", proof=["a"])]
    assert event["before"] == "term B" and event["after"] == "term A"
    assert r["before"]["live_operations"] == 5
    assert r["after"]["live_operations"] == 3
    assert optimize(result.data, prefix="t").data == result.data


def test_unused_input_is_not_free_for_arbitrary_substitutions() -> None:
    safe = optimize(DUP, prefix="t")
    assert safe.data == DUP and safe.report["sites"] == []
    option = safe.report["observations"][0]
    assert not option["uniform"]
    assert option["delta"]["uses_delta"] == (1,)
    assert option["delta"]["work_regression"] is not None
    risky = optimize(DUP, prefix="t", guard="storage")
    assert risky.report["regressions"] == ["t"]
    assert risky.report["operations_delta"] == -2


def test_local_cut_can_cost_more_globally() -> None:
    source = DIRECT + b" t2 $p |- G $= cb ca a widen finish $."
    # One cheaper use breaks the common helper. Allowing both restores it.
    one = optimize(source, prefix="t", max_sites=1)
    assert one.report["selected"] == [] and one.report["helpers"]
    base, alt = one.report["plans"]
    assert alt["unshared_delta"] < 0
    assert alt["operations_delta"] > base["operations_delta"]
    both = optimize(source, prefix="t", max_sites=2)
    assert both.report["selected"] == ["t", "t2"]
    assert both.report["operations_delta"] == -5
    assert both.report["after"]["operations"] == 5


def test_ordered_support_must_be_complete() -> None:
    raw = BASE.replace(b"G $.", b"G Q $.", 1).replace(
        b"finish $a", b"eq $e |- Q x $. finish $a"
    )
    raw += b" q $a |- Q B $. t $p |- G $= cb ca a widen q finish $."
    result = optimize(raw, prefix="t")
    assert result.data == raw and result.report["search"]["typed_matches"] >= 1
    assert not result.report["observations"]


def test_alpha_renaming_protection_freshness_and_accounting() -> None:
    data = chains()
    result = optimize(data, prefix="t", protect=["t0"], helper_prefix="t")
    assert result.report["skipped"] == {"t0": "protected"}
    assert result.report["helpers"] and "t1" not in result.report["helpers"]
    assert b"h1" in result.data and b"h2" in result.data
    assert result.report["uniform_risks"] == []
    assert CostIndex.read(result.data).operations < CostIndex.read(data).operations
    assert optimize(data, prefix="t", max_helpers=0).data == data
    assert optimize(data, prefix="t", sharing="none").data == data


def test_explicit_scope_and_unsupported_proofs() -> None:
    for kw in (
        {},
        {"prefix": ""},
        {"only": ["missing"]},
        {"only": ["t"], "prefix": "t"},
        {"prefix": "t", "max_sites": 9},
        {"prefix": "t", "helper_prefix": "invalid $."},
        {"prefix": "t", "sha256": "0" * 64},
    ):
        with pytest.raises(ValueError):
            optimize(DIRECT, **kw)
    raw = BASE + b"t $p |- P A A $= ( a ) A $. tc $p |- G $= ca $( keep $) a finish $."
    result = optimize(raw, prefix="t")
    assert result.data == raw
    assert result.report["skipped"] == {"t": "compressed", "tc": "comments or scope"}


def test_cli_and_mcp_match_and_cannot_overwrite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "db.mm"
    dst = tmp_path / "new.mm"
    src.write_bytes(DIRECT)
    args = ["proof-cost", "optimize", str(src), "--prefix", "t", "--output", str(dst)]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert main(args) == 1
    assert src.read_bytes() == DIRECT
    with session(tmp_path / "index.sqlite", DIRECT) as (rpc, _):
        out = rpc("proof_optimize", prefix="t")
        assert rpc("proof_optimize", prefix="t", output="bad", error=True)
        assert rpc("proof_optimize", prefix="t", max_sites=9, error=True)
        assert rpc("proof_optimize", prefix="t", snapshot="stale", error=True)
        sha = hashlib.sha256(dst.read_bytes()).hexdigest()
        assert out["artifact"]["sha256"] == report["after_sha256"] == sha
        assert out["observations"] == report["observations"]
        assert rpc("proof_diff", sha256=sha)["regressions"] == []


def test_lock_allows_inherited_cost_change_while_protect_freezes_closure() -> None:
    data = DIRECT + b" endpoint $p |- G $= t $."
    result = optimize(
        data, only=["t", "endpoint"], lock=["endpoint"], endpoint="endpoint"
    )
    assert result.report["edits"] == ["t"]
    assert result.report["locked"] == ["endpoint"]
    assert result.data.endswith(b"endpoint $p |- G $= t $.")
    assert optimize(data, only=["t", "endpoint"], protect=["endpoint"]).data == data
    with pytest.raises(ValueError, match="locked"):
        optimize(data, only=["t"], lock=["endpoint"])
    with pytest.raises(TypeError):
        optimize(data, only="t")


def test_disjointness_rejects_diagonal_even_when_support_exists() -> None:
    raw = b"""
    $c |- term P G $. $v x y $. fx $f term x $. fy $f term y $.
    ${ hx $e |- P x $. grow $a |- P y $. $}
    ${ $d x y $. hy $e |- P y $. end $a |- G x $. $}
    ${ $d x y $. u $e |- P x $. t $p |- G x $= fx fy fx fy u grow end $. $}
    """
    res = optimize(raw, only=["t"])
    assert res.report["search"]["dv_rejections"] >= 1
    assert not res.report["observations"] and res.data == raw


def test_compressed_and_ordinary_callers_are_replayed_together() -> None:
    raw = DIRECT + b" t2 $p |- G $= ( t ) A $."
    result = optimize(raw, prefix="t", endpoint="t2")
    assert result.report["skipped"] == {"t2": "compressed"}
    assert result.report["inlined_to_selected"]
    assert result.report["after"]["live_operations"] == 4
    assert result.report["logical_steps_before"] == 3
    assert result.report["logical_steps_after"] == 2


@pytest.mark.parametrize(
    ("data", "options"),
    [
        (DIRECT, {"prefix": "t"}),
        (DUP, {"only": ["t"], "guard": "storage", "sharing": "none"}),
        (
            DIRECT + b" end $p |- G $= t $.",
            {"only": ["t", "end"], "lock": ["end"], "endpoint": "end"},
        ),
        (
            DIRECT + b" end $p |- G $= t $.",
            {"only": ["t", "end"], "protect": ["end"], "max_helpers": 0},
        ),
        (
            DIRECT + b" t2 $p |- G $= cb ca a widen finish $.",
            {"prefix": "t", "max_sites": 0, "sharing": "all", "helper_prefix": "cut"},
        ),
    ],
)
def test_optimize_interface_parity(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    data: bytes,
    options: dict[str, object],
) -> None:
    src = tmp_path / "db.mm"
    dst = tmp_path / "new.mm"
    src.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    args = ["proof-cost", "optimize", str(src), "--sha256", digest, "--output", str(dst)]
    for name, value in options.items():
        args.append("--" + name.replace("_", "-"))
        args.extend(value if isinstance(value, list) else [str(value)])
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    with session(tmp_path / "db.sqlite", data) as (rpc, _):
        result = rpc("proof_optimize", **options)
        assert result.pop("snapshot") == rpc("index_info")["snapshot"]
        assert result.pop("source_sha256") == digest == report["before_sha256"]
        artifact = result.pop("artifact")
        assert artifact["text"].encode() == dst.read_bytes()
        assert artifact["sha256"] == report["after_sha256"]
        assert json.loads(json.dumps(result)) == report


def test_skill_optimizer_options_match_cli_and_mcp(tmp_path: Path) -> None:
    guide = (
        Path(__file__).parents[2]
        / "src/skfd/skills/proofscaffold-prove/references/optimize.md"
    ).read_text()
    rows = re.findall(r"^\| `--([a-z-]+)` \| `([a-z_]+)` \|", guide, re.M)
    assert all(flag.replace("-", "_") == name for flag, name in rows)
    parser = argparse.ArgumentParser()
    register(parser)
    cli = vars(parser.parse_args(["optimize", "db.mm", "--prefix", "t"]))
    with session(tmp_path / "db.sqlite", DIRECT) as (_, tools):
        schema = tools.schemas["proof_optimize"]
        fields = {name for _, name in rows}
        assert fields == set(cli) - {"func", "action", "database", "sha256", "output"}
        assert fields == set(schema) - {"snapshot"}
        for name in fields:
            if name in ("only", "prefix"):
                continue
            default = [] if name in ("protect", "lock") else None
            assert cli[name] == schema[name].get("default", default)
