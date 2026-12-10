from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from skfd.proof.workspace import ProofWorkspace
from skfd.verifier.axiom_audit import AuditError, audit_release

PRELUDE = "$c wff $. $v x y $. fx $f wff x $. fy $f wff y $."
AXIOMS = PRELUDE + " ws.h0 $a wff x $."
DATABASE = (
    AXIOMS
    + """
${ h $e wff y $. A $p wff x $= fx $. $}
${ hh $e wff y $. C $p wff x $= fx fy hh A $. $}
$d x y $. B $p wff x $= fx $.
"""
).encode()
EXPORTS = (
    PRELUDE
    + """
${ h $e wff y $. A $a wff x $. C $a wff x $. $}
B $a wff x $.
"""
)


def edited() -> ProofWorkspace:
    ws = ProofWorkspace(
        DATABASE,
        verified_sha256=hashlib.sha256(DATABASE).hexdigest(),
        helpers={"A": {"B"}},
    )
    attempt = ws.session("A").start_attempt()
    attempt.replace_steps(0, 1, ("fx", "B"), revision=0)
    assert attempt.check().status == "accepted_locally"
    assert ws.emit_full() == DATABASE
    attempt.commit(revision=1)
    return ws


def test_reorder_restores_scopes_and_untouched_consumers(tmp_path: Path) -> None:
    ws = edited()
    data = ws.emit_full()
    assert data == edited().emit_full()
    text = data.decode()
    assert text.index("B $p") < text.index("A $p") < text.index("C $p")
    assert audit_release(text, AXIOMS, expected_exports=EXPORTS).exports == 3
    path = tmp_path / "full.mm"
    path.write_bytes(data)
    subprocess.run(
        [sys.executable, "-m", "skfd.verifier.mmverify", str(path)], check=True
    )
    with pytest.raises(AuditError):
        ws.verify_full(
            knife=tmp_path / "missing", approved_axioms="", expected_exports=EXPORTS
        )
    with pytest.raises(ValueError, match="knife +FAIL"):
        ws.verify_full(
            knife=tmp_path / "missing", approved_axioms=AXIOMS, expected_exports=EXPORTS
        )


def test_delayed_frame_retains_proof_only_dv_and_unused_essential(
    tmp_path: Path,
) -> None:
    base = b"""$c t $. $v x y z spare $.
    fx $f t x $. fy $f t y $. fz $f t z $. unused $f t spare $.
    $d x z spare $.
    ${ premise $e t y $. A $p t x $= fx $. $}
    ${ extra $e t z $. B $p t x $= fx $. $}
    """
    ws = ProofWorkspace(
        base, verified_sha256=hashlib.sha256(base).hexdigest(), helpers={"A": {"B"}}
    )
    change = ws.session("A").start_attempt()
    revision = change.replace_steps(0, 1, ("fx", "fz", "fz", "B"), revision=0)
    assert change.check().status == "accepted_locally"
    change.commit(revision=revision)
    data = ws.emit_full()
    frame = data.rsplit(b"${", 1)[1]
    assert b"$v x y z $." in frame and b"spare" not in frame
    assert b"$d x z $." in frame
    policy = "$c t $. $v x y $. x1 $f t x $. y1 $f t y $. h $e t y $. A $a t x $."
    assert audit_release(data.decode(), "$c t $.", expected_exports=policy).exports == 1
    path = tmp_path / "projected.mm"
    path.write_bytes(data)
    subprocess.run(
        [sys.executable, "-m", "skfd.verifier.mmverify", str(path)], check=True
    )


@pytest.mark.parametrize("compressed", [False, True])
def test_integrated_database_passes_both_verifiers(compressed: bool) -> None:
    knife = os.environ.get("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not knife:
        pytest.skip("set METAMATH_KNIFE to run independent native verification")
    ws = edited()
    assert ws.verify_full(
        knife=Path(knife),
        approved_axioms=AXIOMS,
        expected_exports=EXPORTS,
        compressed=compressed,
    ) == ws.emit_full(compressed=compressed)


def test_replace_proof_with_preceding_helper_without_reordering() -> None:
    ws = ProofWorkspace(
        DATABASE,
        verified_sha256=hashlib.sha256(DATABASE).hexdigest(),
        helpers={"B": {"ws.h0"}},
    )
    attempt = ws.session("B").start_attempt()
    attempt.replace_steps(0, 1, ("fx", "ws.h0"), revision=0)
    assert attempt.check().status == "accepted_locally"
    attempt.commit(revision=1)
    text = ws.emit_full().decode()
    assert "B $p wff x $= fx ws.h0 $." in text
    assert text.index("A $p") < text.index("C $p") < text.index("B $p")


def test_compressed_reordered_proofs_preserve_frames_and_short_syntax(
    tmp_path: Path,
) -> None:
    ws = edited()
    data = ws.emit_full(compressed=True)
    assert data == edited().emit_full(compressed=True)
    text = data.decode()
    proof = re.compile(r"\$=\s+(.*?)\s+\$\.", re.S)
    assert len(proof.findall(text)) == 3
    assert all(p.startswith("(") for p in proof.findall(text))
    normal = ws.emit_full().decode()
    assert proof.sub("$= $.", text).split() == proof.sub("$= $.", normal).split()
    assert audit_release(text, AXIOMS, expected_exports=EXPORTS).exports == 3
    path = tmp_path / "packed.mm"
    path.write_bytes(data)
    subprocess.run(
        [sys.executable, "-m", "skfd.verifier.mmverify", str(path)], check=True
    )


def test_compressed_unedited_snapshot_shares_repeated_subproof(tmp_path: Path) -> None:
    source = b"""$c t $. $v x y $. fx $f t x $. fy $f t y $.
    a $a t x $. join $a t x y $. $( this comment contains $= $. $)
    th $p t x x $= fx a fx a join $. """
    ws = ProofWorkspace(
        source, verified_sha256=hashlib.sha256(source).hexdigest(), helpers={}
    )
    data = ws.emit_full(compressed=True)
    assert "( a join ) ABZDC" in " ".join(data.decode().split())
    assert ws.emit_full() == source
    path = tmp_path / "shared.mm"
    path.write_bytes(data)
    subprocess.run(
        [sys.executable, "-m", "skfd.verifier.mmverify", str(path)], check=True
    )


@pytest.mark.parametrize("encoding_only", [True, False])
def test_replay_relocated_target_uses_frozen_normal_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, encoding_only: bool
) -> None:
    from skfd.proof import workspace

    ws = edited()
    normal = ws.emit_full()
    if not encoding_only:
        normal = normal.replace(b"ws.h1 B $.", b"ws.h2 B $.")
        monkeypatch.setattr(workspace, "emit_committed", lambda *_: normal)
    rejected = workspace.compress_committed(normal).replace(b"  AD\n", b"  BD\n")

    def faulty_backend(data: bytes) -> bytes:
        assert data == normal
        # A newer commit uses the original declaration order and hypothesis labels.
        change = ws.session("A").start_attempt()
        change.replace_steps(0, 2, ("fx",), revision=0)
        assert change.check().status == "accepted_locally"
        change.commit(revision=1)
        return rejected

    monkeypatch.setattr(workspace, "compress_committed", faulty_backend)
    with pytest.raises(workspace.WorkspaceVerificationFailure) as failure:
        ws.verify_full(
            knife=tmp_path / "missing",
            approved_axioms=AXIOMS,
            expected_exports=EXPORTS,
            compressed=True,
            evidence_dir=tmp_path,
        )
    report = failure.value.report
    assert (failure.value.verifier, report.theorem, report.kind) == (
        "mmverify",
        "A",
        "encoding" if encoding_only else "proof",
    )
    assert report.sha256 == hashlib.sha256(rejected).hexdigest()
    evidence = Path(report.evidence)
    assert evidence.read_bytes() == rejected
    replay = evidence.with_name("normal.dev.mm").read_text()
    assert replay.count("$p") == 1 and "ws.h1" in replay
    if not encoding_only:
        assert report.step and report.step.code == "conclusion_mismatch"


def test_workspace_missing_verifier_preserves_unlocalized_evidence(
    tmp_path: Path,
) -> None:
    from skfd.proof.workspace import WorkspaceVerificationFailure

    ws = edited()
    with pytest.raises(WorkspaceVerificationFailure) as failure:
        ws.verify_full(
            knife=tmp_path / "missing",
            approved_axioms=AXIOMS,
            expected_exports=EXPORTS,
            compressed=True,
            evidence_dir=tmp_path,
        )
    report = failure.value.report
    assert (failure.value.verifier, report.kind, report.theorem) == (
        "knife",
        "artifact",
        None,
    )
    assert Path(report.evidence).read_bytes() == ws.emit_full(compressed=True)
    assert not Path(report.evidence).with_name("normal.dev.mm").exists()


@pytest.mark.parametrize("compressed", [False, True])
def test_release_rebuilds_edges_independently_of_resident_graph(
    monkeypatch: pytest.MonkeyPatch, compressed: bool
) -> None:
    from skfd.proof import workspace
    from skfd.verifier.aggregate import VerifierResult

    base = b"$c t $. ax $a t $. A $p t $= ax $. B $p t $= ax $. C $p t $= B $."
    ws = ProofWorkspace(
        base, verified_sha256=hashlib.sha256(base).hexdigest(), helpers={"C": {"ax"}}
    )
    change = ws.session("C").start_attempt()
    change.replace_steps(0, 1, ("ax",), revision=0)
    assert change.check().status == "accepted_locally"
    change.commit(revision=1)
    clean = ws.emit_full(compressed=compressed)
    # Simulate stale graph metadata. Moving A past B still gives a valid proof.
    ws._edges["A"] |= {"B"}
    warm = ws.emit_full(compressed=compressed)
    assert warm != clean
    monkeypatch.setattr(
        workspace,
        "run_all",
        lambda *_: [
            VerifierResult(name, True, 0, "") for name in ("mmverify", "knife")
        ],
    )
    with pytest.raises(ValueError, match="workspace cold rebuild mismatch") as failure:
        ws.verify_full(
            knife=Path("knife"),
            approved_axioms="$c t $. ax $a t $.",
            expected_exports="",
            compressed=compressed,
        )
    for artifact in (clean, warm):
        assert hashlib.sha256(artifact).hexdigest() in str(failure.value)


def test_cold_rebuild_uses_commits_captured_before_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skfd.proof import workspace
    from skfd.verifier.aggregate import VerifierResult

    ws = edited()
    initial = ws.emit_full()

    def finish_verification(*_args: object) -> list[VerifierResult]:
        change = ws.session("A").start_attempt()
        change.replace_steps(0, 2, ("fx",), revision=0)
        assert change.check().status == "accepted_locally"
        change.commit(revision=1)
        return [VerifierResult(name, True, 0, "") for name in ("mmverify", "knife")]

    monkeypatch.setattr(workspace, "run_all", finish_verification)
    assert (
        ws.verify_full(
            knife=Path("knife"), approved_axioms=AXIOMS, expected_exports=EXPORTS
        )
        == initial
    )
    assert ws.emit_full() == DATABASE


@pytest.mark.parametrize("compressed", [False, True])
def test_verification_record_matches_returned_bytes(
    tmp_path: Path, compressed: bool
) -> None:
    import json

    from skfd.verifier import mmverify

    knife = os.environ.get("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not knife:
        pytest.skip("native verifier required for acceptance record")
    ws = edited()
    record_path = tmp_path / "evidence" / "record.json"
    options = dict(
        knife=Path(knife),
        approved_axioms=AXIOMS,
        expected_exports=EXPORTS,
        compressed=compressed,
        record_path=record_path,
    )
    artifact = ws.verify_full(**options)
    first = record_path.read_bytes()
    record = json.loads(first)
    assert record["schema"] == "proof-scaffold.workspace-verification.v1"
    assert record["base_sha256"] == hashlib.sha256(DATABASE).hexdigest()
    assert (
        record["committed_edits_sha256"]
        == hashlib.sha256(b'{"A":["fx","B"]}').hexdigest()
    )
    assert record["encoding"] == ("compressed" if compressed else "normal")
    digest = hashlib.sha256(artifact).hexdigest()
    assert record["artifact_sha256"] == record["cold_rebuild_sha256"] == digest
    assert record["artifact_bytes"] == len(artifact)
    assert (
        record["audit"]["export_frames"] == 3 and record["audit"]["axiom_frames"] == 1
    )
    assert (
        record["audit"]["approved_axioms_sha256"]
        == hashlib.sha256(AXIOMS.encode()).hexdigest()
    )
    for name, path in [("mmverify", mmverify.__file__), ("knife", knife)]:
        assert record["verifiers"][name] == {
            "returncode": 0,
            "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        }
    assert ws.verify_full(**options) == artifact
    assert record_path.read_bytes() == first


def test_failed_verification_does_not_publish_record(tmp_path: Path) -> None:
    ws = edited()
    record_path = tmp_path / "record.json"
    for previous in (None, b"previous evidence"):
        if previous is not None:
            record_path.write_bytes(previous)
        with pytest.raises(ValueError, match="knife +FAIL"):
            ws.verify_full(
                knife=tmp_path / "missing",
                approved_axioms=AXIOMS,
                expected_exports=EXPORTS,
                record_path=record_path,
            )
        if previous is None:
            assert not record_path.exists()
        else:
            assert record_path.read_bytes() == previous


@pytest.mark.parametrize(
    "fault", ["missing_result", "changed_artifact", "changed_tool"]
)
def test_record_rejects_inconsistent_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from skfd.proof import workspace
    from skfd.verifier.aggregate import VerifierResult

    knife = tmp_path / "knife"
    knife.write_text("#!/bin/sh\nexit 0\n")
    knife.chmod(0o755)
    record_path = tmp_path / "evidence.json"

    def inconsistent(path: Path, *_args: object) -> list[VerifierResult]:
        if fault == "changed_artifact":
            path.write_bytes(b"changed")
        if fault == "changed_tool":
            knife.write_text("#!/bin/sh\nexit 1\n")
        names = ["mmverify"] if fault == "missing_result" else ["mmverify", "knife"]
        return [VerifierResult(name, True, 0, "") for name in names]

    monkeypatch.setattr(workspace, "run_all", inconsistent)
    with pytest.raises(
        ValueError, match="incomplete verifier evidence|changed during checks"
    ):
        edited().verify_full(
            knife=knife,
            approved_axioms=AXIOMS,
            expected_exports=EXPORTS,
            record_path=record_path,
        )
    assert not record_path.exists()


@pytest.fixture
def native_knife() -> Path:
    executable = os.environ.get("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not executable:
        pytest.skip("native verifier required for dual-verifier fault regression")
    return Path(executable)


def test_cached_caller_does_not_certify_a_damaged_helper(
    tmp_path: Path, native_knife: Path
) -> None:
    from skfd.proof.session import LocalProofCache

    axioms = "$c t u $. good $a t $. wrong $a u $."
    exports = "$c t $. H $a t $. T $a t $."
    seed = (axioms + " H $p t $= good $. T $p t $= H $.").encode()

    def open_workspace(data: bytes) -> ProofWorkspace:
        return ProofWorkspace(
            data,
            verified_sha256=hashlib.sha256(data).hexdigest(),
            helpers={"H": set(), "T": set()},
        )

    original = open_workspace(seed)
    assert (
        original.verify_full(
            knife=native_knife, approved_axioms=axioms, expected_exports=exports
        )
        == seed
    )
    cache = LocalProofCache(1)
    warm = original.session("T").start_attempt().check(cache=cache)
    assert (warm.status, warm.checked_steps) == ("accepted_locally", 1)

    # Inject a faulty helper body at the snapshot boundary. Its digest identifies
    # the new bytes; the digest alone provides no verification evidence.
    damaged = open_workspace(seed.replace(b"$= good", b"$= wrong"))
    assert damaged.session("H").anchors == original.session("H").anchors
    assert damaged.session("H").proof_hash != original.session("H").proof_hash
    hit = damaged.session("T").start_attempt().check(cache=cache, max_checked_steps=0)
    assert (hit.status, hit.checked_steps, hit.reused_steps) == (
        "accepted_locally",
        0,
        1,
    )
    assert hit.snapshot_digest != warm.snapshot_digest
    record = tmp_path / "release.json"
    with pytest.raises(ValueError) as failure:
        damaged.verify_full(
            knife=native_knife,
            approved_axioms=axioms,
            expected_exports=exports,
            record_path=record,
        )
    for verifier in ("mmverify", "knife"):
        assert re.search(rf"^{verifier}\s+FAIL  rc=1$", str(failure.value), re.M)
    assert not record.exists()


def test_wrong_saved_formula_is_replayed_as_an_encoding_failure(
    tmp_path: Path, native_knife: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from skfd.proof import workspace

    axioms = (
        "$c t u $. a $a t $. b $a u $. "
        "${ ft $e t $. f $a t $. $} ${ gu $e u $. g $a u $. $} "
        "${ h1 $e t $. h2 $e t $. h3 $e u $. h4 $e u $. join $a t $. $}"
    )
    source = (axioms + " th $p t $= a f a f b g b g join $.").encode()
    ws = ProofWorkspace(
        source, verified_sha256=hashlib.sha256(source).hexdigest(), helpers={}
    )
    exports = "$c t $. th $a t $."
    clean = ws.verify_full(
        knife=native_knife,
        approved_axioms=axioms,
        expected_exports=exports,
        compressed=True,
    )
    # Five explicit labels, then saved results F (t) and G (u). Change only
    # the second recall to the other existing slot: join now consumes t for u.
    assert clean.count(b"ACZFBDZGE") == 1
    damaged = clean.replace(b"ACZFBDZGE", b"ACZFBDZFE")
    monkeypatch.setattr(workspace, "compress_committed", lambda _: damaged)
    record = tmp_path / "release.json"
    with pytest.raises(workspace.WorkspaceVerificationFailure) as failure:
        ws.verify_full(
            knife=native_knife,
            approved_axioms=axioms,
            expected_exports=exports,
            compressed=True,
            evidence_dir=tmp_path,
            record_path=record,
        )
    for verifier in ("mmverify", "knife"):
        assert re.search(rf"^{verifier}\s+FAIL  rc=1$", str(failure.value), re.M)
    report = failure.value.report
    assert (report.theorem, report.kind) == ("th", "encoding")
    assert report.sha256 == hashlib.sha256(damaged).hexdigest()
    assert Path(report.evidence).read_bytes() == damaged
    replay = Path(report.evidence).with_name("normal.dev.mm").read_text()
    assert replay.count("$p") == 1 and "th $p t $= a f a f b g b g join $." in replay
    assert not record.exists()
