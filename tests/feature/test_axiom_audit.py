from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from skfd.verifier.axiom_audit import AuditError, audit, audit_release

FOUNDATION = """
$c wff |- $.
$v x y $.
fx $f wff x $.
fy $f wff y $.
${ $d x y $. h $e |- y $. ax $a |- x $. $}
"""


def test_audit_preserves_frame_and_ignores_optional_float() -> None:
    renamed = FOUNDATION.replace(" x", " a").replace(" y", " b").replace("fx ", "f1 ")
    renamed = renamed.replace("f1 $f", "$v aux $. f0 $f wff aux $. f1 $f")
    candidate = renamed + " result $p wff a $= f1 $. "
    assert audit(candidate, FOUNDATION) == 1


@pytest.mark.parametrize(
    "before,after",
    [
        ("$d x y $.", ""),
        ("h $e |- y $.", ""),
        ("|- x $.", "|- y $."),
        ("fy $f wff", "fy $f |-"),
        ("h $e |- y", "h $e |- x"),
        ("fx $f wff x $.\nfy $f wff y", "fy $f wff y $.\nfx $f wff x"),
        ("ax $a", "other $a"),
        ("ax $a", "extra $a |- x $. ax $a"),
        ("h $e", "dup $f wff y $. h $e"),
        ("h $e |- y", "h $e |- undeclared"),
        ("fy $f wff y $.", ""),
        ("$}", ""),
        ("$}", "$} $}"),
        ("ax $a |- x $.", ""),
        ("$}", "$} $[ extra.mm $]"),
        ("$}", "$} $( DEV_STUBBED $)"),
        ("$}", "$} t $p |- x $= ( ax ) A? $."),
    ],
)
def test_audit_rejects_changed_or_malformed_frames(before: str, after: str) -> None:
    with pytest.raises(AuditError):
        audit(FOUNDATION.replace(before, after), FOUNDATION)


def test_scope_exit_and_comments() -> None:
    text = FOUNDATION + "${ $v z $. fz $f wff z $. $} $( rogue $a |- x $. $)"
    assert audit(text, FOUNDATION) == 1
    with pytest.raises(AuditError):
        audit(text + " h2 $e |- z $. ", FOUNDATION)


def test_float_needed_only_by_essential_keeps_its_position() -> None:
    reference = FOUNDATION.replace("fy $f wff y $.", "first $e |- x $. fy $f wff y $.")
    optional = reference.replace(
        "first $e", "$v z $. fz $f wff z $. $d z x $. first $e"
    )
    assert audit(optional, reference) == 1
    reordered = reference.replace(
        "first $e |- x $. fy $f wff y $.", "fy $f wff y $. first $e |- x $."
    )
    with pytest.raises(AuditError, match="changed axiom frame: ax"):
        audit(reordered, reference)


def test_scope_allows_reuse_of_variable_with_new_float() -> None:
    text = FOUNDATION + "${ $v z $. f1 $f wff z $. $} ${ $v z $. f2 $f |- z $. $}"
    assert audit(text, FOUNDATION) == 1


@pytest.mark.parametrize(
    "addition", ["$( open", "$)", "$d x x $.", "$c wff $.", "fx $e |- x $."]
)
def test_malformed_declarations_fail_closed(addition: str) -> None:
    with pytest.raises(AuditError):
        audit(FOUNDATION + addition, FOUNDATION)


def test_policy_is_an_independent_declaration_file() -> None:
    with pytest.raises(AuditError):
        audit(FOUNDATION, FOUNDATION + "t $p wff x $= fx $.")


EXPORT = """
$c t u $.
$v x y $.
fx $f t x $.
fy $f t y $.
${ $d x y $. first $e t x $. second $e t y $. public $a t x $. $}
"""


@pytest.mark.parametrize("proof", ["fx", "( ) A"])
def test_export_audit_accepts_equivalent_frame_and_extra_helpers(proof: str) -> None:
    actual = EXPORT.replace("public $a t x $.", f"public $p t x $= {proof} $.")
    actual = actual.replace(" x", " a").replace(" y", " b").replace("first ", "h1 ")
    actual = actual.replace("fx ", "float-a ")
    actual += "helper $p t b $= fy $."
    counts = audit_release(actual, "", expected_exports=EXPORT)
    assert (counts.axioms, counts.exports) == (0, 1)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("public $p", "renamed $p", "missing theorem export"),
        ("public $p t x", "public $p t y", "changed theorem export frame"),
        ("$d x y $.", "", "changed theorem export frame"),
        ("first $e t x $.", "", "changed theorem export frame"),
        (
            "first $e t x $. second $e t y",
            "second $e t y $. first $e t x",
            "changed theorem export frame",
        ),
        ("fx $f t x", "fx $f u x", "changed theorem export frame"),
        ("public $p t x $= fx", "public $a t x", "unapproved axiom"),
    ],
)
def test_export_audit_detects_drift(old: str, new: str, error: str) -> None:
    source = EXPORT.replace("public $a t x", "public $p t x $= fx")
    with pytest.raises(AuditError, match=error):
        audit_release(source.replace(old, new), "", expected_exports=EXPORT)


def test_approved_axiom_cannot_satisfy_required_theorem() -> None:
    with pytest.raises(AuditError, match="missing theorem export: public"):
        audit_release(EXPORT, EXPORT, expected_exports=EXPORT)
    # The export policy grants no additional axiom approvals.
    with pytest.raises(AuditError, match="unapproved axiom: public"):
        audit_release(EXPORT, "", expected_exports=EXPORT)


def test_valid_proof_can_change_public_contract() -> None:
    from io import StringIO

    from skfd.verifier import mmverify

    source = EXPORT.replace("public $a t x", "public $p t x $= fx")
    drifted = source.replace("public $p", "extra $e t y $. public $p")
    for text in (source, drifted):
        mmverify.MM().read(mmverify.toks(StringIO(text)))
        assert audit(text, "") == 0
    assert audit_release(source, "", expected_exports=EXPORT).exports == 1
    with pytest.raises(AuditError, match="changed theorem export frame: public"):
        audit_release(drifted, "", expected_exports=EXPORT)


def test_cli_checks_export_manifest(tmp_path: Path) -> None:
    db, axioms, exports = (
        tmp_path / name for name in ("db.mm", "axioms.policy", "exports.policy")
    )
    db.write_text(EXPORT.replace("public $a t x", "public $p t x $= fx"))
    axioms.write_text("")
    exports.write_text(EXPORT)
    cmd = [
        sys.executable,
        "-m",
        "skfd.verifier.axiom_audit",
        str(db),
        "--approved",
        str(axioms),
        "--expected-exports",
        str(exports),
    ]
    success = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert "Audited 1 public theorem frames" in success.stdout
    db.write_text(db.read_text().replace("public $p", "private $p"))
    missing = subprocess.run(cmd, capture_output=True, text=True)
    assert missing.returncode == 1
    assert "missing theorem export: public" in missing.stderr


@pytest.mark.parametrize(
    ("used", "unused"),
    [
        ("bad", "good"),
        ("( bad good ) A", "( bad good ) B"),
    ],
)
def test_artifact_audits_executed_proof_edges(used: str, unused: str) -> None:
    policy = "$c t $. bad $a t $. good $a t $."
    source = policy + " helper $p t $= PROOF $. result $p t $= helper $."
    forbidden = {"result": {"bad"}}
    audit_release(
        source.replace("PROOF", unused), policy, forbidden_dependencies=forbidden
    )
    with pytest.raises(AuditError, match="result -> helper -> bad"):
        audit_release(
            source.replace("PROOF", used), policy, forbidden_dependencies=forbidden
        )


def test_artifact_distinguishes_optional_hypotheses_and_saved_formula_calls() -> None:
    policy = "$c t $. $v x y $. fx $f t x $. fy $f t y $. a $a t x $. join $a t x y $. bad $a t $."
    # Mandatory fx, then a, join, unused optional fy and unused bad. Slot 6 recalls the saved formula.
    db = policy + " th $p t x x $= ( a join fy bad ) ABZFC $."
    audit_release(db, policy, forbidden_dependencies={"th": {"bad"}})
    with pytest.raises(AuditError, match="th -> a"):
        audit_release(db, policy, forbidden_dependencies={"th": {"a"}})


def test_artifact_multichar_index_split_over_lines() -> None:
    labels = [f"a{i}" for i in range(21)]
    policy = "$c t $. " + " ".join(f"{name} $a t $." for name in labels)
    db = policy + " th $p t $= ( " + " ".join(labels) + " ) U\nA $."
    with pytest.raises(AuditError, match="th -> a20"):
        audit_release(db, policy, forbidden_dependencies={"th": {"a20"}})
    audit_release(db, policy, forbidden_dependencies={"th": {"a0"}})


@pytest.mark.parametrize(
    "stream", ["( ax", "( ax )", "( ax ) Z", "( ax ) AAX", "( ax ) B"]
)
def test_artifact_dependency_audit_rejects_invalid_stream(stream: str) -> None:
    policy = "$c t $. ax $a t $."
    with pytest.raises(AuditError):
        audit_release(
            policy + f" th $p t $= {stream} $.",
            policy,
            forbidden_dependencies={"th": set()},
        )


@pytest.mark.parametrize("compressed", [False, True])
def test_workspace_checks_policy_on_actual_emitted_artifact(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, compressed: bool
) -> None:
    import hashlib

    from skfd.proof import workspace

    policy = "$c t $. good $a t $. bad $a t $."
    base = (policy + " h $p t $= good $. T $p t $= h $.").encode()
    ws = workspace.ProofWorkspace(
        base,
        verified_sha256=hashlib.sha256(base).hexdigest(),
        helpers={},
        forbidden_dependencies={"T": {"bad"}},
    )
    if compressed:
        packed = ws.emit_full(compressed=True)
        monkeypatch.setattr(
            workspace,
            "compress_committed",
            lambda _: packed.replace(b"( good )", b"( bad )"),
        )
    else:
        monkeypatch.setattr(
            workspace, "emit_committed", lambda *_: base.replace(b"$= good", b"$= bad")
        )
    with pytest.raises(AuditError, match="T -> h -> bad"):
        ws.verify_full(
            knife=tmp_path / "missing",
            approved_axioms=policy,
            expected_exports="",
            compressed=compressed,
        )


def test_standalone_forbid_flag(tmp_path: Path) -> None:
    policy = "$c t $. ax $a t $. other $a t $."
    approved = tmp_path / "axioms.mm"
    approved.write_text(policy)
    database = tmp_path / "full.mm"
    database.write_text(policy + " T $p t $= ( ax other ) A $.")
    cmd = [
        sys.executable,
        "-m",
        "skfd.verifier.axiom_audit",
        str(database),
        "--approved",
        str(approved),
        "--forbid",
        "T",
        "other",
    ]
    subprocess.run(cmd, check=True)
    refused = subprocess.run(
        cmd + ["--forbid", "T", "ax"], capture_output=True, text=True
    )
    assert refused.returncode == 1 and "T -> ax" in refused.stderr
