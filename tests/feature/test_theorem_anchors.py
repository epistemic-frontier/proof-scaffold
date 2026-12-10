from __future__ import annotations

import hashlib
import os
import subprocess
import sys

import pytest

from skfd.proof.session import ProofSession
from skfd.proof.slice import TheoremSlice


BASE = """$c t $. $v x y z $.
fx $f t x $. fy $f t y $. fz $f t z $.
$d x y $. $d y z $.
${ hx $e t x $. hy $e t y $. target $p t x $= hx $. $}
consumer $p t x $= fx $.
"""


def session(source: str) -> ProofSession:
    data = source.encode()
    env = TheoremSlice.from_verified(
        data, "target", verified_sha256=hashlib.sha256(data).hexdigest()
    )
    return ProofSession(env)


def test_target_anchors_ignore_proof_local_names_and_optional_frame() -> None:
    target = session(BASE)
    pins = target.anchors
    source = BASE.replace(" x", " p").replace(" y", " q").replace("hx", "hypX")
    source = (
        source.replace("$= hypX", "$= fx")
        .replace("fz $f t z $.", "")
        .replace("$d q z $.", "")
    )
    assert session(source).anchors == pins
    attempt = session(source).start_attempt(
        expected_statement_hash=pins.statement_hash,
        expected_contract_digest=pins.contract_digest,
    )
    assert attempt.check().status == "accepted_locally"


def test_floating_order_drifts_only_the_calling_contract() -> None:
    pins = session(BASE).anchors
    reordered = session(
        BASE.replace("fx $f t x $. fy $f t y $.", "fy $f t y $. fx $f t x $.")
    )
    assert reordered.anchors.statement_hash == pins.statement_hash
    assert (
        reordered.start_attempt(expected_statement_hash=pins.statement_hash)
        .check()
        .status
        == "accepted_locally"
    )
    with pytest.raises(ValueError, match="target: contract_digest mismatch"):
        reordered.start_attempt(expected_contract_digest=pins.contract_digest)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("$d x y $.", ""),
        ("target $p t x $= hx", "target $p t y $= hy"),
        ("hx $e t x $. hy $e t y $.", "hy $e t y $. hx $e t x $."),
        ("fy $f t y $.", "fy $f u y $."),
    ],
)
def test_public_statement_drift_rejects_pinned_attempt(before: str, after: str) -> None:
    source = BASE.replace("$c t $.", "$c t u $.")
    pins = session(source).anchors
    changed = session(source.replace(before, after))
    assert changed.anchors.contract_digest != pins.contract_digest
    with pytest.raises(ValueError, match="target: statement_hash mismatch"):
        changed.start_attempt(expected_statement_hash=pins.statement_hash)


def test_cross_process_hash_vector() -> None:
    code = """import hashlib, sys
from skfd.proof.slice import TheoremSlice
data = sys.stdin.buffer.read()
s = TheoremSlice.from_verified(data, 'target', verified_sha256=hashlib.sha256(data).hexdigest())
print(s.anchors.statement_hash, s.anchors.contract_digest)
"""
    for seed in ("1", "382"):
        result = subprocess.run(
            [sys.executable, "-c", code],
            input=BASE,
            text=True,
            capture_output=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
            check=True,
        )
        assert (
            result.stdout.strip()
            == "ee8b21819d873356d2cc73ed0b68a701b3c70d54d8fbc3105d5be904860a69e2 5a9f180bc5d7ca3b1d9b7c40b3e174308087c4262c2b66fae727795be5c2dec3"
        )


def test_imported_contract_has_same_digest_as_the_named_target() -> None:
    data = BASE.replace(
        "consumer $p t x $= fx", "consumer $p t x $= fx fy fx fy target"
    ).encode()
    env = TheoremSlice.from_verified(
        data, "consumer", verified_sha256=hashlib.sha256(data).hexdigest()
    )
    assert ProofSession(env).start_attempt().check().status == "accepted_locally"
    assert env.imports["target"].anchors("target") == session(BASE).anchors
    assert env.imports["target"].anchors("other") != session(BASE).anchors
