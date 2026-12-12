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


@pytest.mark.parametrize("segmented", [False, True])
def test_packed_disjoint_substitutions(
    monkeypatch: pytest.MonkeyPatch, segmented: bool
) -> None:
    from hashlib import sha256

    from skfd.proof.workspace import ProofWorkspace

    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    # a and b are mandatory at the provider but out of scope at the caller.
    data = b"""
    $c t + $. $v x y z $. fx $f t x $. fy $f t y $. fz $f t z $.
    ground $a t + $.
    ${ $v a b $. fa $f t a $. fb $f t b $. pair $a t a + b $.
       $d a b $. sep $a t a + b $. $}
    ${ $d x y $. theorem $p t x + y $= fx fy sep $. $}
    """
    session = ProofWorkspace(
        data,
        verified_sha256=sha256(data).hexdigest(),
        helpers={"theorem": {"ground", "pair"}},
    ).session("theorem")
    cases = [
        (("fx", "fy", "sep"), None),
        (("fy", "fx", "sep"), "conclusion_mismatch"),
        (("fx", "fx", "sep"), "disjoint_violation"),
        (("fy", "fx", "pair", "fz", "sep"), "disjoint_violation"),
        (("ground", "ground", "sep"), "conclusion_mismatch"),
    ]

    def results():
        attempt = session.start_attempt(reuse_suffix=True)
        length = len(session.proof_tokens)
        out = []
        for revision, (tokens, code) in enumerate(cases):
            attempt.replace_steps(0, length, tokens, revision=revision)
            result = attempt.check()
            assert (result.diagnostic.code if result.diagnostic else None) == code
            out.append((result.status, result.diagnostic))
            length = len(tokens)
        return out

    expected = results()
    assert expected[3][1].expected == ("a", "b")
    assert expected[3][1].actual == ("x", "z")
    with adapter.checkpoint_image(session) as image, adapter.shared_replay(
        Path(extension),
        {"theorem": image},
        revisions="resume",
        segmented_payload=segmented,
    ):
        assert results() == expected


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


def test_shared_worker_only_materializes_at_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextvars import Context
    from hashlib import sha256

    from skfd.proof.scheduler import CandidateQueue
    from skfd.proof.session import Step, _ProofSplice
    from skfd.proof.workspace import ProofWorkspace

    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    seed = b"$c t $. left $a t $. right $a t $. A $p t $= left $. B $p t $= A $."
    workspace = ProofWorkspace(
        seed, verified_sha256=sha256(seed).hexdigest(), helpers={"A": {"right", "B"}}
    )
    session = workspace.session("A")
    materialized: list[_ProofSplice] = []
    original = _ProofSplice.materialize

    def observe(edit: _ProofSplice) -> tuple[Step, ...]:
        materialized.append(edit)
        return original(edit)

    default_backend = type(session.start_attempt())
    monkeypatch.setattr(_ProofSplice, "materialize", observe)
    with adapter.checkpoint_image(session) as image:
        with adapter.shared_replay(Path(extension), {"A": image}):
            assert type(Context().run(session.start_attempt)) is default_backend
            parent = session.start_attempt(reuse_suffix=True)
            assert parent.check().status == "accepted_locally"
            queue = CandidateQueue(parent, revision=0, max_pending=1, cache_size=0)
            for label, expected in (
                ("right", None),
                ("missing", "invisible_reference"),
                ("B", "dependency_cycle"),
            ):
                queue.submit(0, 1, (label,))
                scheduled = queue.run_next()
                assert scheduled is not None
                result = scheduled.result
                if expected is None:
                    assert result.status == "accepted_locally"
                else:
                    assert result.status == "rejected"
                    assert result.diagnostic is not None
                    assert (
                        result.diagnostic.code,
                        result.diagnostic.rule,
                        result.diagnostic.offset,
                    ) == (expected, label, 0)
            edit = parent.fork(revision=0)
            revision = edit.replace_steps(0, 1, ("right",), revision=0)
            assert edit.check().status == "accepted_locally"
            assert edit._dependencies == {"right"}
            assert not materialized
            edit.commit(revision=revision)
            assert len(materialized) == 1
            assert session.proof_tokens == ("right",)
            assert b"A $p t $= right $." in workspace.emit_full()
            with pytest.raises(ValueError, match="stale"):
                parent.commit(revision=0)
    assert type(session.start_attempt()) is default_backend


def test_revision_replay_uses_only_unchanged_certified_prefixes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skfd.proof.session import LocalResult, Step

    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    seed = " ".join(["fx"] + ["a", "b"] * 256)
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= "
        + seed
        + " $."
    )
    # Forward edits, a rejected revision, its repair, an edit before the
    # certificate, and two changes with no intervening check.
    batches = [
        [(63, 64, ("b", "b"))],
        [(385, 386, ("missing",))],
        [(385, 386, ("a",))],
        [(1, 2, ("missing",))],
        [(450, 451, ("a",))],
        [(1, 2, ("b",)), (100, 102, ())],
        [(88, 88, ("a",)), (88, 89, ())],
        [(0, 1, ())],
        [(0, 0, ("fx",))],
        [
            (0, len(env.proof) - 1, env.proof)
        ],  # Return the entire candidate to seed bytes.
        [(385, 386, ("missing",))],
        [(385, 386, (env.proof[385],))],
    ]

    def run(
        session: ProofSession, *, reuse: bool, trim: bool = False
    ) -> list[LocalResult]:
        proof: tuple[Step, ...] = env.proof
        attempt = session.start_attempt(reuse_prefix=reuse, reuse_suffix=reuse)
        assert attempt.check().status == "accepted_locally"
        revision = 0
        results = []
        for edits in batches:
            for start, stop, steps in edits:
                revision = attempt.replace_steps(start, stop, steps, revision=revision)
                proof = proof[:start] + steps + proof[stop:]
            results.append(attempt.check())
            assert tuple(attempt._proof_data) == proof
            if trim and proof == env.proof:
                assert getattr(attempt, "edit").steps == ()
            if trim and len(results) == len(batches) - 1:
                # A fresh edit after full restoration encodes just one label.
                assert getattr(attempt, "edit").steps == ("missing",)
        with pytest.raises(ValueError, match="stale"):
            attempt.replace_steps(0, 1, (), revision=revision - 1)
        attempt.commit(revision=revision)
        assert session.proof_tokens == proof
        return results

    expected = run(ProofSession(env), reuse=False)
    with adapter.checkpoint_image(ProofSession(env)) as image:
        rows = []
        for mode, size, tail, prefix in (
            ("seed", 1, False, False),
            ("resume", 1, False, False),
            ("resume", 4, False, False),
            ("resume", 8, False, False),
            ("seed", 1, True, False),
            ("resume", 8, True, False),
            ("resume", 8, True, True),
            ("seed", 1, False, True),
        ):
            with adapter.shared_replay(
                Path(extension),
                {env.target: image},
                revisions=mode,
                history_size=size,
                trim_restored_tail=tail,
                trim_restored_prefix=prefix,
            ):
                rows.append(run(ProofSession(env), reuse=True, trim=tail or prefix))
        with adapter.shared_replay(
            Path(extension),
            {env.target: image},
            revisions="resume",
            history_size=8,
            trim_restored_tail=True,
            trim_restored_prefix=True,
            segmented_payload=True,
        ):
            rows.append(run(ProofSession(env), reuse=True, trim=True))
        kernel, _, _ = adapter.attach(Path(extension), *image, ProofSession(env), False)
        for invalid in (
            [(3, 5, []), (4, 5, [])],
            [(4, 2, [])],
            [(0, len(env.proof) + 1, [])],
        ):
            with pytest.raises(ValueError, match="seed segment"):
                kernel.check_segments(invalid, True, True, None)
        for results in rows:
            assert [(r.status, r.diagnostic, r.revision) for r in results] == [
                (r.status, r.diagnostic, r.revision) for r in expected
            ]
        assert rows[1][1].checked_steps < rows[0][1].checked_steps
        assert rows[1][2].checked_steps < rows[0][2].checked_steps
        # A backward edit invalidated the certificate. The later edit still
        # reports the earlier missing label.
        assert rows[1][4].diagnostic == rows[1][3].diagnostic


@pytest.mark.parametrize(
    ("transport", "profile"), [("adaptive", False), ("adaptive", True), (False, True)]
)
def test_adaptive_dispatch_switches_on_saved_labels_and_preserves_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
    transport: str | bool,
    profile: bool,
) -> None:
    from itertools import count
    from unittest.mock import Mock

    from skfd.proof.session import Attempt, attempt_backend

    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= fx "
        + "a " * 1200
        + "b $."
    )
    session = ProofSession(env)
    oracle = ProofSession(env)
    proof = env.proof
    timings = adapter.ReplayTimings()
    clock = Mock(side_effect=count())
    monkeypatch.setattr(adapter, "perf_counter_ns", clock)
    with adapter.checkpoint_image(session) as image, adapter.shared_replay(
        Path(extension),
        {env.target: image},
        revisions="resume",
        history_size=8,
        trim_restored_tail=True,
        trim_restored_prefix=True,
        segmented_payload=transport,
        timings=timings if profile else None,
    ):
        kernel, labels, symbols = adapter.attach(
            Path(extension), *image, session, False
        )
        calls = Mock(wraps=kernel)
        monkeypatch.setattr(adapter, "attach", lambda *_: (calls, labels, symbols))
        attempt = session.start_attempt(reuse_suffix=True)
        assert attempt.check().status == "accepted_locally"
        revision = 0
        for start, stop, steps, segmented in (
            (10, 10, ("b",), False),
            (522, 522, ("missing",), False),  # 511 seed labels between insertions.
            (522, 523, (), False),
            (523, 523, ("missing",), True),  # Exactly 512 saved IDs.
            (523, 524, ("b",), True),
            (523, 524, (), False),
            (10, 11, (), False),  # Restore the seed.
            (10, 10, ("b",) * 600, False),  # Wide payload, zero seed gap.
        ):
            proof = proof[:start] + steps + proof[stop:]
            with attempt_backend(Attempt):
                cold = oracle.start_attempt(reuse_prefix=False)
            cold.replace_steps(0, len(env.proof), proof, revision=0)
            expected = cold.check()
            calls.reset_mock()
            revision = attempt.replace_steps(start, stop, steps, revision=revision)
            observed = attempt.check()
            assert (observed.status, observed.diagnostic) == (
                expected.status,
                expected.diagnostic,
            )
            segmented = segmented and transport == "adaptive"
            assert calls.check_segments.call_count == int(segmented)
            assert calls.check_revision.call_count == int(not segmented)
            if profile:
                assert timings == adapter.ReplayTimings(
                    splice_ns=revision,
                    index_ns=revision if transport else 0,
                    select_ns=revision,
                    encode_ns=revision,
                    kernel_ns=revision,
                )
            else:
                clock.assert_not_called()
            cold.rollback()
        attempt.commit(revision=revision)
        assert session.proof_tokens == proof


def test_segment_lookup_preserves_a_late_fault_after_length_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. theorem $p t x $= fx "
        + "a " * 512
        + "$."
    )
    session = ProofSession(env)
    with adapter.checkpoint_image(session) as image:
        kernel, labels, _ = adapter.attach(Path(extension), *image, session, False)
        # Insert two steps, drop one, then introduce an unknown label beyond
        # several checkpoints where the stack already agrees with the seed.
        unknown = len(labels)
        parts = [(5, 5, [labels["a"]] * 2), (91, 92, []), (399, 400, [unknown])]
        begin, end = parts[0][0], parts[-1][1]
        dense = [labels[label] for label in env.proof[begin:end]]
        for left, right, words in reversed(parts):
            dense[left - begin : right - begin] = words
        for warm in (False, True):
            for suffix in (False, True):
                expected = kernel.check_revision(begin, end, dense, warm, suffix, None)
                assert expected[2] is not None and expected[2][1] == 400
                assert kernel.check_segments(parts, warm, suffix, None) == expected


def test_bounded_history_reuses_older_seed_ranges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    seed = " ".join(["fx"] + ["a", "b"] * 512)
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= "
        + seed
        + " $."
    )
    with adapter.checkpoint_image(ProofSession(env)) as image:
        for limit in (1, 4, 8):
            with adapter.shared_replay(
                Path(extension),
                {env.target: image},
                revisions="resume",
                history_size=limit,
            ):
                session = ProofSession(env)
                attempt = session.start_attempt(reuse_suffix=True)
                sibling = attempt.fork(revision=0)
                attempt.check()
                revision = 0
                for i in range(65, 834, 128):
                    revision = attempt.replace_steps(
                        i, i + 1, ("b",), revision=revision
                    )
                    assert attempt.check().status == "accepted_locally"
                starts = [t.begin for t in getattr(attempt, "verified_tails")]
                assert starts == list(range(128, 897, 128))[-limit:]
                assert not getattr(sibling, "verified_tails")
                if limit > 1:
                    # Checking the same revision again must not evict useful history.
                    attempt.check()
                    assert starts == [
                        t.begin for t in getattr(attempt, "verified_tails")
                    ]
                revision = attempt.replace_steps(
                    810, 811, ("missing",), revision=revision
                )
                result = attempt.check()
                assert result.diagnostic is not None
                assert (result.diagnostic.rule, result.diagnostic.offset) == (
                    "missing",
                    810,
                )
                assert result.reused_steps == (64 if limit == 1 else 768)
                # Both edits invalidate immediately, including one made before a check.
                revision = attempt.replace_steps(2, 3, ("missing",), revision=revision)
                attempt.replace_steps(810, 811, ("a",), revision=revision)
                assert not getattr(attempt, "verified_tails")
                result = attempt.check()
                assert result.diagnostic is not None and result.diagnostic.offset == 2
                assert sibling.check().status == "accepted_locally"
    for invalid in (0, -1, True):
        with pytest.raises(ValueError, match="positive integer"), adapter.shared_replay(
            Path(extension), {}, revisions="resume", history_size=invalid
        ):
            pytest.fail("accepted invalid capacity")


def test_trim_seed_tail_preserves_splice_coordinates() -> None:
    from itertools import product

    from skfd.proof.session import _ProofSplice

    words = [seq for size in range(4) for seq in product(("a", "b"), repeat=size)]
    for base in words:
        for start in range(len(base) + 1):
            for stop in range(start, len(base) + 1):
                for steps in words:
                    edit = _ProofSplice(base, start, stop, steps)
                    trimmed = edit.trim_seed_tail()
                    assert trimmed.start == start and start <= trimmed.stop <= stop
                    assert trimmed.materialize() == base[:start] + steps + base[stop:]
                    assert len(trimmed) == len(edit)
                    assert len(steps) - len(trimmed.steps) == stop - trimmed.stop
                    if trimmed.steps and trimmed.stop > start:
                        assert trimmed.steps[-1] != base[trimmed.stop - 1]
                    assert trimmed.trim_seed_tail() is trimmed


@pytest.mark.parametrize("restored", [0, 1, 127, 128, 129, 255, 256, 257, 8192])
def test_tail_blocks_stop_at_changed_hole(restored: int) -> None:
    from skfd.proof.session import Hole, _ProofSplice

    original = Hole("goal", 1, ("t",))
    updated = Hole("goal", 2, ("t",))
    # Independently allocated, equal holes must match across a full block.
    tail = (original,) * restored
    seed = ("outside", original, *tail, "end")
    steps = ("inserted", updated) + (Hole("goal", 1, ("t",)),) * restored
    edit = _ProofSplice(seed, 1, len(seed) - 1, steps)
    trimmed = edit.trim_seed_tail()
    assert trimmed == _ProofSplice(seed, 1, 2, ("inserted", updated))
    assert trimmed.materialize() == edit.materialize()

    # Each coordinate can run out first, even if the adjacent seed labels match.
    seed = (original,) * (restored + 3)
    for width in (restored, restored + 1, restored + 2):
        edit = _ProofSplice(seed, 1, restored + 2, (original,) * width)
        matched = min(restored + 1, width)
        assert edit.trim_seed_tail() == _ProofSplice(
            seed, 1, restored + 2 - matched, (original,) * (width - matched)
        )


def test_trim_seed_prefix_preserves_current_coordinates() -> None:
    from itertools import product

    from skfd.proof.session import _ProofSplice

    words = [seq for size in range(4) for seq in product(("a", "b"), repeat=size)]
    for seed in words:
        for start in range(len(seed) + 1):
            for stop in range(start, len(seed) + 1):
                for steps in words:
                    edit = _ProofSplice(seed, start, stop, steps)
                    for before in (edit, edit.trim_seed_tail()):
                        after = before.trim_seed_prefix()
                        assert before.start <= after.start <= after.stop == before.stop
                        assert after.materialize() == seed[:start] + steps + seed[stop:]
                        assert len(after) == len(edit)
                        assert (
                            len(before.steps) - len(after.steps)
                            == after.start - before.start
                        )
                        if after.steps and after.start < after.stop:
                            assert seed[after.start] != after.steps[0]
                        assert after.trim_seed_prefix() is after


def test_long_restored_prefix_is_absent_from_native_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= "
        + " ".join(["fx"] + ["a"] * 512 + ["b"])
        + " $."
    )
    session = ProofSession(env)
    with adapter.checkpoint_image(session) as image, adapter.shared_replay(
        Path(extension),
        {env.target: image},
        revisions="resume",
        history_size=8,
        trim_restored_tail=True,
        trim_restored_prefix=True,
    ):
        for width in (127, 128, 129, 255, 256, 257):
            attempt = session.start_attempt(reuse_suffix=True)
            attempt.check()
            revision = attempt.replace_steps(1, 2, ("b",), revision=0)
            end = width + 1
            revision = attempt.replace_steps(
                end, end + 1, ("unknown",), revision=revision
            )
            revision = attempt.replace_steps(1, 2, ("a",), revision=revision)
            edit = getattr(attempt, "edit")
            assert (edit.start, edit.stop, edit.steps) == (end, end + 1, ("unknown",))
            diagnostic = attempt.check().diagnostic
            assert diagnostic and (diagnostic.rule, diagnostic.offset) == (
                "unknown",
                end,
            )
            attempt.replace_steps(end, end + 1, ("b",), revision=revision)
            assert attempt.check().status == "accepted_locally"
            attempt.rollback()


def test_segment_composition_reconstructs_each_current_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from random import Random

    pytest.importorskip("fcntl")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    compose = import_module("shared_worker").replace_segments
    for seed in ((), tuple("abacaba" * 13)):
        for trim in (False, True):
            rng = Random(1703)
            parts = ()
            proof = seed
            for _ in range(600):
                start = rng.randrange(len(proof) + 1)
                stop = rng.randrange(start, min(len(proof), start + 14) + 1)
                labels = tuple(rng.choices("abc", k=rng.randrange(10)))
                parts = compose(
                    seed, parts, start, stop, labels, trim_tail=trim, trim_prefix=trim
                )
                proof = proof[:start] + labels + proof[stop:]
                restored = seed
                previous_end = 0
                for part in parts:
                    assert previous_end <= part.start <= part.stop <= len(seed)
                    previous_end = part.stop
                for part in reversed(parts):
                    restored = (
                        restored[: part.start] + part.steps + restored[part.stop :]
                    )
                assert restored == proof


@pytest.mark.parametrize("segments", [False, True, "adaptive"])
@pytest.mark.parametrize("budget", [2, 3])
@pytest.mark.parametrize(
    ("placement", "boundary"),
    [("last", 208), ("middle", 112), ("three_quarters", 160), ("rolling", 208)],
)
def test_edited_prefix_is_bounded_and_invalidated_on_every_edit(
    monkeypatch: pytest.MonkeyPatch,
    segments: bool | str,
    budget: int,
    placement: str,
    boundary: int,
) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= fx "
        + "a " * 1500
        + "b $."
    )
    session = ProofSession(env)
    with adapter.checkpoint_image(session) as image, adapter.shared_replay(
        Path(extension),
        {env.target: image},
        revisions="resume",
        history_size=8,
        segmented_payload=segments,
        trim_restored_tail=True,
        trim_restored_prefix=True,
        edited_prefix_words=budget,
        edited_prefix_placement=placement,
    ):
        attempt = session.start_attempt(reuse_suffix=True)
        assert attempt.check().status == "accepted_locally"
        sibling = attempt.fork(revision=0)
        rev = attempt.replace_steps(16, 16, ("b",) * 193, revision=0)
        assert attempt.check().status == "accepted_locally"
        cache = getattr(attempt, "edited_prefix")
        assert cache.allocated_words <= budget
        assert cache.position == (boundary if budget == 3 else None)

        # An edit exactly at the saved boundary has an identical input stack.
        rev = attempt.replace_steps(boundary, boundary + 1, ("missing",), revision=rev)
        result = attempt.check()
        assert result.diagnostic and result.diagnostic.offset == boundary
        assert (result.checked_steps == 1) == (budget == 3)
        assert cache.restores == int(budget == 3)
        rev = attempt.replace_steps(boundary, boundary + 1, ("b",), revision=rev)
        assert attempt.check().status == "accepted_locally"

        # Two writes before checking must retain the more restrictive boundary.
        rev = attempt.replace_steps(1, 2, ("missing",), revision=rev)
        attempt.replace_steps(1100, 1100, ("b",), revision=rev)
        result = attempt.check()
        assert result.diagnostic and result.diagnostic.offset == 1
        assert cache.position is None
        attempt.rollback()
        assert getattr(attempt, "edited_prefix") is None

        assert getattr(sibling, "edited_prefix") is None
        rev = sibling.replace_steps(16, 16, ("missing",) + ("b",) * 191, revision=0)
        assert sibling.check().status == "rejected"
        assert getattr(sibling, "edited_prefix").position is None
        rev = sibling.replace_steps(16, 17, ("b",), revision=rev)
        assert sibling.check().status == "accepted_locally"
        sibling.commit(revision=rev)
        assert getattr(sibling, "edited_prefix") is None

        first, *_ = adapter.attach(Path(extension), *image, ProofSession(env), False)
        other, *_ = adapter.attach(Path(extension), *image, ProofSession(env), False)
        with pytest.raises(ValueError, match="another kernel"):
            other.check_segments([], True, True, None, first.new_prefix_cache(budget))


@pytest.mark.parametrize(
    ("budget", "position", "saves", "words"), [(3, 64, 1, 3), (6, 128, 2, 9)]
)
def test_rolling_prefix_keeps_the_last_stack_that_fits(
    monkeypatch: pytest.MonkeyPatch, budget: int, position: int, saves: int, words: int
) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= fx a b $."
    )
    session = ProofSession(env)
    with adapter.checkpoint_image(session) as image, adapter.shared_replay(
        Path(extension),
        {env.target: image},
        revisions="resume",
        edited_prefix_words=budget,
        edited_prefix_placement="rolling",
    ):
        attempt = session.start_attempt(reuse_suffix=True)
        assert attempt.check().status == "accepted_locally"
        # The stack holds one formula at 64 and two at 128. The last label fails.
        bad = ("fx",) + ("b",) * 69 + ("fx",) + ("b",) * 69 + ("missing",)
        revision = attempt.replace_steps(0, len(env.proof), bad, revision=0)
        error = attempt.check().diagnostic
        assert error and error.code == "invisible_reference" and error.offset == 140
        cache = getattr(attempt, "edited_prefix")
        assert (cache.position, cache.saves, cache.copied_words) == (
            position,
            saves,
            words,
        )
        assert cache.allocated_words <= budget

        # This edit restores a single-formula proof. It preserves position 64 but invalidates 128.
        attempt.replace_steps(70, len(bad), ("b",), revision=revision)
        result = attempt.check()
        assert result.status == "accepted_locally"
        assert result.reused_steps == (64 if budget == 3 else 0)
        assert cache.restores == int(budget == 3)
        assert cache.copied_words == words


@pytest.mark.parametrize("segments", [False, True])
@pytest.mark.parametrize(
    "change",
    [
        "repair",
        "insert",
        "delete",
        "noop",
        "different",
        "shifted_tail",
        "truncate",
        "two_writes",
    ],
)
def test_saved_stack_tracks_exact_prefix_of_each_revision(
    monkeypatch: pytest.MonkeyPatch, segments: bool, change: str
) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030/native")
    )
    adapter = import_module("shared_worker")
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= fx a b $."
    )
    failed = ("fx",) + ("b",) * 188 + ("missing",) + ("b",) * 10
    if change == "shifted_tail":
        failed = failed[:145] + ("a",) + failed[146:]
    edits = {
        "repair": [(32, 190, failed[32:189] + ("a",))],
        "insert": [(64, 64, ("b",))],
        "delete": [(64, 66, ())],
        "noop": [(10, 11, ("b",))],
        "different": [(149, 150, ("missing",))],
        "shifted_tail": [(64, 64, ("b",))],
        "truncate": [(10, 190, ())],
        "two_writes": [(3, 4, ("missing",)), (3, 4, ("b",))],
    }[change]
    expected = failed
    for start, stop, labels in edits:
        expected = expected[:start] + labels + expected[stop:]
    cold = ProofSession(env).start_attempt(reuse_prefix=False)
    cold.replace_steps(0, len(env.proof), expected, revision=0)
    oracle = cold.check()

    session = ProofSession(env)
    with adapter.checkpoint_image(session) as image, adapter.shared_replay(
        Path(extension),
        {env.target: image},
        revisions="resume",
        segmented_payload=segments,
        edited_prefix_words=1024,
        edited_prefix_placement="three_quarters",
        compare_edited_prefix=True,
    ):
        attempt = session.start_attempt(reuse_suffix=True)
        assert attempt.check().status == "accepted_locally"
        revision = attempt.replace_steps(0, len(env.proof), failed, revision=0)
        assert attempt.check().status == "rejected"
        cache = getattr(attempt, "edited_prefix")
        assert cache.position == 150
        for start, stop, labels in edits:
            revision = attempt.replace_steps(start, stop, labels, revision=revision)
        keep = change in {"repair", "insert", "delete", "noop"}
        assert cache.position == (150 if keep else None)
        result = attempt.check()
        assert (result.status, result.diagnostic) == (oracle.status, oracle.diagnostic)
        assert cache.restores == int(keep)
