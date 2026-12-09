from __future__ import annotations

import hashlib
import os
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


def test_integrated_database_passes_both_verifiers() -> None:
    knife = os.environ.get("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not knife:
        pytest.skip("set METAMATH_KNIFE to run independent native verification")
    ws = edited()
    assert (
        ws.verify_full(
            knife=Path(knife), approved_axioms=AXIOMS, expected_exports=EXPORTS
        )
        == ws.emit_full()
    )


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
