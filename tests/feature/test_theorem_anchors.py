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
from skfd.proof.session import ProofSession
print(s.anchors.statement_hash, s.anchors.contract_digest, ProofSession(s).proof_hash, s.environment_hash)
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
            == "ee8b21819d873356d2cc73ed0b68a701b3c70d54d8fbc3105d5be904860a69e2 5a9f180bc5d7ca3b1d9b7c40b3e174308087c4262c2b66fae727795be5c2dec3 "
            "9e24f730518ae87e4a41a50ffb164ca292a560d3ea754c53f5fe40f0bd04a4e7 ba743529fd77a6a6f008b358ee33c7878bd93e7cb8896348ed28a2e9cbf2dbf1"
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


def test_committed_and_candidate_proof_pins() -> None:
    from skfd.proof.session import AnchorMismatch, Hole

    target = session(BASE)
    proof = target.proof_hash
    environment = target.environment_hash
    attempt = target.start_attempt(
        expected_proof_hash=proof, expected_environment_hash=environment
    )
    assert attempt.proof_hash == proof
    pins = {proof}
    for hole in (
        Hole("h", 0, ("t", "x")),
        Hole("h", 1, ("t", "x")),
        Hole("i", 1, ("t", "x")),
        Hole("i", 1, None),
    ):
        child = attempt.fork(revision=0)
        child.replace_steps(0, 1, (hole,), revision=0)
        assert child.proof_hash not in pins
        pins.add(child.proof_hash)
        child.rollback()
    attempt.replace_steps(0, 1, ("fx",), revision=0)
    edited = attempt.proof_hash
    assert edited not in pins and target.proof_hash == proof
    assert attempt.check().status == "accepted_locally"
    attempt.commit(revision=1)
    assert target.proof_hash == edited and target.environment_hash == environment
    with pytest.raises(AnchorMismatch) as failure:
        target.start_attempt(expected_proof_hash=proof)
    assert failure.value.field == "proof_hash" and failure.value.actual == edited


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("$d y z $.", ""),
        ("fz $f t z $.", ""),
        ("$c t $.", "$c t u $."),
        ("$v x y z $.", "$v x y z spare $."),
        ("hx", "other"),
    ],
)
def test_full_active_environment_pin(old: str, new: str) -> None:
    from skfd.proof.session import AnchorMismatch

    original = session(BASE)
    changed = session(BASE.replace(old, new))
    assert changed.anchors == original.anchors
    with pytest.raises(AnchorMismatch) as failure:
        changed.start_attempt(expected_environment_hash=original.environment_hash)
    assert failure.value.field == "environment_hash"


def test_admitted_imports_bind_contracts_across_snapshots() -> None:
    from skfd.proof.workspace import ProofWorkspace

    source = (
        "$c t u $. ax $a t $. alt $a t $. b $a u $. H $p t $= ax $. T $p t $= ax $."
    )

    def open_session(text: str, *extra: str) -> ProofSession:
        data = text.encode()
        return ProofWorkspace(
            data,
            verified_sha256=hashlib.sha256(data).hexdigest(),
            helpers={"T": set(extra)},
        ).session("T")

    original = open_session(source, "H")
    pin = original.environment_hash
    same = open_session(source.replace("H $p t $= ax", "H $p t $= alt"), "H")
    assert (
        same.start_attempt(expected_environment_hash=pin).check().status
        == "accepted_locally"
    )
    for changed in (
        open_session(source),
        open_session(source.replace("H $p t $= ax", "H $p u $= b"), "H"),
    ):
        assert changed.proof_hash == original.proof_hash
        with pytest.raises(ValueError, match="environment_hash mismatch"):
            changed.start_attempt(expected_environment_hash=pin)
