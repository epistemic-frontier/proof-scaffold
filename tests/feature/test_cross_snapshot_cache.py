from __future__ import annotations

import hashlib

import pytest

from skfd.proof.dependency_policy import ForbiddenDependency
from skfd.proof.session import Attempt, Hole, LocalProofCache, Step
from skfd.proof.workspace import ProofWorkspace


BASE = "$c t u $. ax $a t $. alt $a t $. b $a u $. T $p t $= ax $. H $p t $= ax $."


def candidate(
    base: str = BASE, steps: tuple[Step, ...] = ("H",), *, forbidden: bool = False
) -> Attempt:
    data = base.encode()
    ws = ProofWorkspace(
        data,
        verified_sha256=hashlib.sha256(data).hexdigest(),
        helpers={"T": {"H", "alt"}},
        forbidden_dependencies={"T": {"H"}} if forbidden else None,
    )
    attempt = ws.session("T").start_attempt()
    attempt.replace_steps(0, 1, steps, revision=0)
    return attempt


def test_cross_snapshot_hit_rebinds_and_rechecks_graph_and_policy() -> None:
    cache = LocalProofCache(4)
    first = candidate().check(cache=cache)
    assert first.status == "accepted_locally" and first.checked_steps == 1
    changed = BASE.replace("H $p t $= ax", "H $p t $= alt")
    hit = candidate(changed)
    result = hit.check(cache=cache)
    assert result.status == "accepted_locally" and result.checked_steps == 0
    assert result.snapshot_digest == hashlib.sha256(changed.encode()).hexdigest()
    assert result.snapshot_digest != first.snapshot_digest
    hit.commit(revision=1)

    cyclic = candidate(BASE.replace("H $p t $= ax", "H $p t $= T"))
    cycle = cyclic.check(cache=cache)
    assert cycle.checked_steps == 0 and cycle.status == "rejected"
    assert cycle.diagnostic and cycle.diagnostic.code == "dependency_cycle"
    with pytest.raises(ValueError):
        cyclic.commit(revision=1)

    restricted = candidate(forbidden=True)
    assert restricted.check(cache=cache).checked_steps == 0
    with pytest.raises(ForbiddenDependency):
        restricted.commit(revision=1)


def test_changed_import_and_open_or_invalid_candidates_are_rechecked() -> None:
    cache = LocalProofCache(2)
    assert candidate().check(cache=cache).status == "accepted_locally"
    changed = BASE.replace("H $p t $= ax", "H $p u $= b")
    for _ in range(2):
        result = candidate(changed).check(cache=cache)
        assert result.status == "rejected" and result.checked_steps == 1
        opened = candidate(steps=(Hole("h", 0, ("t",)),)).check(cache=cache)
        assert opened.status == "open" and opened.checked_steps == 1
    scope = BASE.replace("T $p", "$v dummy $. dummy.f $f t dummy $. T $p")
    assert candidate(scope).check(cache=cache).checked_steps == 1


def test_shared_cache_evicts_least_recently_used_closed_proof() -> None:
    with pytest.raises(ValueError):
        LocalProofCache(0)
    cache = LocalProofCache(2)
    for label, checked in [("H", 1), ("ax", 1), ("H", 0), ("alt", 1), ("ax", 1)]:
        assert candidate(steps=(label,)).check(cache=cache).checked_steps == checked
