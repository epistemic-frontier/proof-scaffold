"""Opt-in differential checks for the Task 06 PyO3 prototype."""

import os
from importlib import import_module
from pathlib import Path

import pytest

from skfd.proof.session import Hole, ProofSession
from tests.feature.test_incremental_attempt import SOURCE, environment


def test_native_closed_replay_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    directory = Path(__file__).resolve().parents[2] / "benchmarks/project030/native"
    monkeypatch.syspath_prepend(str(directory))
    check = import_module("worker").native_checker(Path(extension))
    with pytest.raises(ValueError, match="DV"):
        check(ProofSession(environment()).start_attempt(), None)
    env = environment(SOURCE.replace("$d x z $.", ""))
    for proof in (
        env.proof,
        (),
        ("later",),
        ("join",),
        ("fx", "fy", "widen"),
        ("fx",),
        ("fx", "fy"),
        ("fx", "fx", "widen", "fy", "join"),
    ):
        a, b = [ProofSession(env).start_attempt() for _ in range(2)]
        for attempt in (a, b):
            attempt.replace_steps(0, len(env.proof), proof, revision=0)
        assert check(a, None) == b.check()
    attempt = ProofSession(env).start_attempt()
    with pytest.raises(ValueError, match="unbudgeted"):
        check(attempt, 1)
    attempt.replace_steps(0, 1, (Hole("h", 0, env.conclusion),), revision=0)
    with pytest.raises(TypeError):
        check(attempt, None)


def test_packed_seed_and_private_patch_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import mmap

    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    directory = Path(__file__).resolve().parents[2] / "benchmarks/project030/native"
    monkeypatch.syspath_prepend(str(directory))
    adapter = import_module("shared_worker")
    env = environment(SOURCE.replace("$d x z $.", ""))

    def outcomes():
        parent = ProofSession(env).start_attempt(reuse_suffix=True)
        assert parent.check().status == "accepted_locally"
        results = []
        for start, stop, replacement in (
            (0, 0, ()),
            (0, 7, ()),
            (2, 3, ("later",)),
            (0, 7, ("widen",)),
            (0, 7, ("fx",)),
            (0, 7, ("fx", "fy", "widen")),
            (len(env.proof), len(env.proof), ("fx",)),
            (0, 7, ("fx", "fx", "widen", "fy", "join")),
        ):
            child = parent.fork(revision=0)
            child.replace_steps(start, stop, replacement, revision=0)
            results.append(child.check())
            child.rollback()
        return results

    expected = outcomes()
    with adapter.checkpoint_image(ProofSession(env)) as (fd, digest):
        with pytest.raises(OSError):
            os.pwrite(fd, b"?", 0)
        with pytest.raises((OSError, PermissionError)):
            mmap.mmap(fd, 0, access=mmap.ACCESS_WRITE)
        with pytest.raises(ValueError, match="binding"):
            adapter.attach(Path(extension), fd, "00" * 32, ProofSession(env), False)
        changed = environment(SOURCE.replace("$d x z $.", "") + " $( changed seed $)")
        with pytest.raises(ValueError, match="binding"):
            adapter.attach(Path(extension), fd, digest, ProofSession(changed), False)
        for private in (False, True):
            with adapter.shared_replay(
                Path(extension), {env.target: (fd, digest)}, private
            ):
                assert outcomes() == expected
    with pytest.raises(ValueError, match="DV"):
        with adapter.checkpoint_image(ProofSession(environment())):
            pytest.fail("unexpected image")


def test_packed_replay_at_shifted_checkpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    seed = " ".join(["fx"] + ["a", "b"] * 96)
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= "
        + seed
        + " $."
    )

    def replay():
        parent = ProofSession(env).start_attempt(reuse_suffix=True)
        parent.check()
        outcomes = []
        for offset in (62, 63, 64, 65, 127, 128):
            for edit in ((), ("a", "b"), ("missing",)):
                child = parent.fork(revision=0)
                child.replace_steps(offset, offset + 1, edit, revision=0)
                outcomes.append(child.check())
        return outcomes

    expected = replay()
    with adapter.checkpoint_image(ProofSession(env)) as image:
        with adapter.shared_replay(Path(extension), {env.target: image}):
            assert replay() == expected
