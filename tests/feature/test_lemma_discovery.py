from __future__ import annotations

import hashlib
import json
import os
import shutil
from itertools import permutations
from pathlib import Path

import pytest

from benchmarks.project030 import lemma_discovery as discovery
from skfd.proof.agent_handoff import Handoff
from skfd.proof.slice import TheoremSlice


@pytest.mark.parametrize(
    ("limit", "terms", "frames", "plans"),
    [(0, 1, 1, 0), (1, 13, 11, 0), (2, 133, 98, 1)],
)
def test_bounded_census(limit: int, terms: int, frames: int, plans: int) -> None:
    n, rules = discovery.catalog(limit)
    assert n == terms and len(rules) == frames
    assert len({(r.inputs, r.output) for r in rules}) == frames
    assert len({r.label for r in rules}) == frames
    assert len(discovery.plans("d", discovery.DIAMOND, ("p", "s"), rules)) == plans


def test_occurs_check_and_rigid_atoms() -> None:
    with pytest.raises(discovery._Clash):
        discovery._unify(0, (1, 2), {1: 0})
    with pytest.raises(discovery._Clash):
        discovery._unify("p", "q", {})
    with pytest.raises(ValueError, match="ground"):
        discovery.plans("d", ((0, "q"),), "q", ())
    with pytest.raises(ValueError, match="pilot"):
        discovery.catalog(3)


def test_frozen_transfer_and_ablations() -> None:
    _, rules = discovery.catalog(2)
    (first,) = discovery.plans("d", discovery.DIAMOND, ("p", "s"), rules)
    assert len(first.calls) == len(set(first.calls)) == 2
    assert len(first.inline) == len(first.modular) + sum(
        len(r.proof()) for r in first.calls
    )
    for order in permutations(discovery.DIAMOND):
        (plan,) = discovery.plans("renamed", order, ("p", "s"), rules)
        assert plan.calls == first.calls
    assert not discovery.plans("d", discovery.DIAMOND, ("s", "p"), rules)
    assert not discovery.plans("d", discovery.DIAMOND[1:], ("p", "s"), rules)
    for omit in first.calls:
        reduced = tuple(rule for rule in rules if rule != omit)
        assert not discovery.plans("d", discovery.DIAMOND, ("p", "s"), reduced)
        assert not discovery.plans("r", discovery.RELAY, ("p", "t"), reduced)
    reuse = discovery.plans("r", discovery.RELAY, ("p", "t"), first.calls)
    assert [(len(p.modular), len(p.inline)) for p in reuse] == [(18, 118), (20, 132)]
    assert all(p.calls == (first.calls[0], *first.calls) for p in reuse)


def test_pilot_checks_all_proofs_and_recovers_the_old_contracts(tmp_path: Path) -> None:
    knife = os.getenv("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not knife:
        pytest.skip("native verifier required")
    out = tmp_path / "discovery"
    discovery.run(out, Path(knife))
    with pytest.raises(ValueError, match="new output"):
        discovery.run(out, Path(knife))
    report = json.loads((out / "report.json").read_bytes())
    assert report == json.loads((discovery.POLICY / "reference.json").read_bytes())
    for artifact, evidence, theorems, exports in (
        ("catalog.mm", "catalog-verification.json", 98, 0),
        ("inline.mm", "inline-verification.json", 2, 2),
        ("final/artifact.mm", "final/verification.json", 4, 2),
        ("alternative-1/artifact.mm", "alternative-1/verification.json", 4, 2),
    ):
        data = (out / artifact).read_bytes()
        record = json.loads((out / evidence).read_bytes())
        assert data.split().count(b"$p") == theorems
        assert data.split().count(b"$a") == record["audit"]["axiom_frames"] == 4
        assert record["audit"]["export_frames"] == exports
        assert (
            record["artifact_sha256"]
            == hashlib.sha256(data).hexdigest()
            == record["cold_rebuild_sha256"]
        )
        assert {key: v["returncode"] for key, v in record["verifiers"].items()} == {
            "knife": 0,
            "mmverify": 0,
        }

    # Cross-check only after the entire discovery and verification run is over.
    # Use the same assertion name for comparison because anchors bind the label.
    original = Path(__file__).resolve().parents[2] / "examples/agent_team/task.json"
    old = Handoff.load(original).workspace.session("diamond").environment
    final = TheoremSlice.from_verified(
        (out / "final/artifact.mm").read_bytes(),
        "diamond",
        verified_sha256=report["artifact_sha256"],
    )
    assert final.anchors == old.anchors
    for discovered, known in zip(report["frozen"], ("syl", "mpd"), strict=True):
        assert final.imports[discovered["label"]].anchors(known) == old.imports[
            known
        ].anchors(known)


def test_missing_verifier_publishes_nothing(tmp_path: Path) -> None:
    out = tmp_path / "failed"
    with pytest.raises(ValueError, match="knife"):
        discovery.run(out, tmp_path / "missing")
    assert not out.exists()
