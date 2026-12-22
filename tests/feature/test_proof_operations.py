"""R25 differential tests. Execution needs the private operations wheel."""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from importlib import import_module
from pathlib import Path

import pytest

from benchmarks.project033.mm_frontend import Plan, backend, capture
from benchmarks.project033.mm_frontend.operations import (
    Binding,
    OperationAttempt,
    decode,
    replay,
    selected,
)
from skfd.analysis import Fact, Unavailable, analyze
from skfd.analysis._calls import Batch, Input, call_backend
from skfd.analysis.snapshot import CallRow
from skfd.cli import main
from skfd.proof.session import (
    Attempt,
    Hole,
    LocalProofCache,
    ProofSession,
    ProofStepLimit,
    Step,
    attempt_backend,
)
from tests.feature.test_incremental_attempt import SOURCE, environment
from tests.feature.test_lint_packages import (
    AVOID,
    DB,
    PACK,
    PLAIN,
    USE,
    install,
    project,
)


@pytest.fixture(autouse=True)
def kernel() -> None:
    try:
        module = import_module("skfd_analysis_baseline")
    except ModuleNotFoundError as exc:
        if exc.name != "skfd_analysis_baseline" or os.getenv("SKFD_R25_STRICT") == "1":
            raise
        pytest.skip("build the private operations wheel")
    if not hasattr(module, "EditMachine"):
        if os.getenv("SKFD_R25_STRICT") == "1":
            pytest.fail("missing R25 operations")
        pytest.skip("build with operations,python")


def book(root: Path, source: str) -> Plan:
    path = root / "entry.mm"
    path.write_bytes(source.encode())
    return capture(backend(), root, path, audit=False)[0]


BASE = "$c T $. a $a T $. ${ x $e T $. y $e T $. join $a T $. $} spare $a T $. "


@pytest.mark.parametrize(
    ("proof", "calls", "saves"),
    [
        ("( a join spare ) AZ $( gap $) D B", 1, 1),
        ("( a join ) AZCB", 1, 1),
        ("( a join ) AAB", 2, 0),
        ("a a join", 2, 0),
    ],
)
def test_projection_is_written_slots_and_named_uses(
    tmp_path: Path, proof: str, calls: int, saves: int
) -> None:
    plan = book(tmp_path, BASE + f"p $p T $= {proof} $.")
    counts, raw = replay(plan, audit=True)
    assert replay(plan) == (counts, b"")
    assert counts == (1, calls + 1, calls + 1, saves, saves, 2, saves)
    parsed = json.loads(raw)
    assert parsed == [
        "P",
        "p",
        proof.startswith("("),
        proof.split()[1 : proof.split().index(")")] if "(" in proof else proof.split(),
        [["a", calls], ["join", 1]],
    ]
    with selected():
        facts = analyze(tmp_path / "entry.mm")
        assert list(facts.direct_calls("p").items()) == [("a", calls), ("join", 1)]


@pytest.mark.parametrize(
    ("proof", "marker", "offset", "reason"),
    [
        ("( a join ) A $( α $)\r\nB", "B", 1, "stack_underflow"),
        ("a $( α $)\r\njoin", "join", 1, "stack_underflow"),
        ("( a join ) A Z\r\nD", "D", 2, "unknown compressed proof reference"),
        ("( " + "a " * 20 + "join ) A\r\nU A", "U", 1, "stack_underflow"),
    ],
)
def test_first_failure_uses_original_file_and_bytes(
    tmp_path: Path, proof: str, marker: str, offset: int, reason: str
) -> None:
    raw = f"$( 字 $)\r\np $p T $= {proof} $.".encode()
    child = tmp_path / "child.mm"
    child.write_bytes(raw)
    plan = book(tmp_path, BASE + "ok $p T $= a $. $[ child.mm $]")
    child.write_text("changed")
    with pytest.raises(ValueError) as error:
        replay(plan, audit=True)
    assert error.value.args[:4] == ("rejected", "p", reason, offset)
    i = raw.rindex(marker.encode())
    assert error.value.args[-1] == (1, i, i + len(marker), 3)


def test_ordered_hypotheses_and_active_dv(tmp_path: Path) -> None:
    prefix = "$c T $. $v x y $. fx $f T x $. "
    interleaved = (
        prefix
        + "${ h $e T x $. fy $f T y $. $d x y $. a $a T y $. p $p T y $= ( a ) ABCD $. $}"
    )
    assert replay(book(tmp_path, interleaved))[0].calls == 1
    pair = prefix + "fy $f T y $. ${ $d x y $. pair $a T x y $. $} "
    proof = "p $p T x y $= ( pair ) ABC $."
    assert replay(book(tmp_path, pair + "$d x y $. " + proof))[0].calls == 1
    with pytest.raises(ValueError) as error:
        replay(book(tmp_path, pair + proof))
    assert error.value.args[2:7] == (
        "disjoint_violation",
        2,
        "pair",
        ["x", "y"],
        ["x", "y"],
    )


def test_clean_lint_does_not_accept_a_wrong_conclusion(tmp_path: Path) -> None:
    plan = book(tmp_path, "$c T W $. a $a T $. p $p W $= ( a ) A $.")
    path = tmp_path / "entry.mm"
    with selected():
        assert analyze(path).direct_calls("p") == {"a": 1}
    assert main(["lint", str(path), "--json", "--review"]) == 0
    with pytest.raises(ValueError) as error:
        replay(plan)
    assert error.value.args[2:7] == ("conclusion_mismatch", 1, "p", ["W"], ["T"])
    cmds = [[sys.executable, "-m", "skfd.verifier.mmverify"]]
    knife = os.getenv("METAMATH_KNIFE")
    if knife:
        cmds.append([knife, "--verify", "--split"])
    for cmd in cmds:
        proc = subprocess.run([*cmd, str(path)], capture_output=True)
        assert proc.returncode == 1
        expected = (
            b"wrong typecode"
            if "--verify" in cmd
            else b"assertion proved doesn't match"
        )
        assert expected in proc.stdout + proc.stderr


@pytest.mark.parametrize("bad", ["AZZ", "Z", "AU", "Aé", "YY", "AZX", "A@"])
def test_bad_calls_keep_the_first_python_error(tmp_path: Path, bad: str) -> None:
    path = tmp_path / "main.mm"
    path.write_text(
        BASE
        + "ok $p T $= a $. fail $p T $= ( "
        + "a " * 21
        + f") {bad} $. later $p T $= missing $."
    )
    reference = analyze(path)
    assert "fail:" in reference.unavailable[Fact.CALLS]
    with selected():
        actual = analyze(path)
        assert actual.unavailable == reference.unavailable
        with pytest.raises(Unavailable):
            actual.direct_calls("ok")
    assert Batch.current() is None


def test_batches_and_order(tmp_path: Path) -> None:
    path = tmp_path / "batch.mm"
    path.write_text(
        BASE + "".join(f"p{i} $p T $= ( a a spare ) CABCA $. " for i in range(257))
    )
    reference = analyze(path)
    sizes = []

    def record(inputs: list[Input]) -> list[CallRow]:
        sizes.append(len(inputs))
        return decode(inputs)

    with call_backend(record):
        result = analyze(path)
    assert sizes == [128, 128, 1]
    assert result == reference
    assert list(result.direct_calls("p256").items()) == [("spare", 2), ("a", 3)]


def test_rule_selection_provider_and_conflict_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SKFD_PATH", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    install(project("p", DB, PACK + AVOID))
    install(project("q", "$c Q $. other $a Q $.", PLAIN))
    project(
        "book",
        USE + " via $p T $= ( p::old ) A $. skip $p T $= ( old fresh ) B $.",
        deps=("p", "q"),
    )
    capsys.readouterr()
    seen = []

    def record(inputs: list[Input]) -> list[CallRow]:
        seen.extend(inputs)
        return decode(inputs)

    for extra in (
        [],
        ["--ignore-inherited", "q::fmt"],
        ["--review-target", "via"],
        ["--review-rule", "RV008", "--review-target", "via"],
        *(["--review-rule", f"RV00{i}"] for i in range(1, 8)),
    ):
        args = ["lint", "--review", "--json", "book", *extra]
        code = main(args)
        expect = capsys.readouterr()
        assert code == 0, expect
        with selected(), call_backend(record):
            assert main(args) == code
            assert capsys.readouterr() == expect
        if not extra:
            report = json.loads(expect.out)["review"][0]
            assert report["inherited"]["p::fmt"]["status"] == "conflict"
            assert [
                f["label"] for f in report["findings"] if f["code"] == "p::legacy"
            ] == ["goal", "via"]
    assert (["p::old"], ["A"]) in seen and (["old", "fresh"], ["B"]) in seen


def run(attempt: Attempt, budget: int | None) -> object:
    try:
        return attempt.check(max_checked_steps=budget)
    except ProofStepLimit as exc:
        return exc.checked_steps, exc.next_offset


@pytest.mark.parametrize("reuse", [False, True])
def test_edit_differential_with_holes_and_budgets(reuse: bool) -> None:
    env = environment()
    rng = random.Random(25)
    candidates: tuple[Step, ...] = (
        "fx",
        "fy",
        "join",
        "widen",
        "later",
        Hole("typed", 0, ("wff", "x")),
        Hole("pending", 0, None),
        Hole("bad", 1, ("wff", "ghost")),
    )
    session = ProofSession(env)
    with attempt_backend(Attempt):
        old = session.start_attempt(reuse_prefix=reuse, reuse_suffix=reuse)
    with selected():
        new = session.start_attempt(reuse_prefix=reuse, reuse_suffix=reuse)
    assert type(old) is Attempt and isinstance(new, OperationAttempt)
    assert old.check() == new.check()
    steps: tuple[Step, ...] = env.proof
    for rev in range(160):
        start = rng.randrange(len(steps) + 1)
        stop = rng.randrange(start, len(steps) + 1)
        patch = tuple(rng.choices(candidates, k=rng.randrange(4)))
        if rev % 8 == 7:
            start, stop, patch = 0, len(steps), env.proof
        steps = steps[:start] + patch + steps[stop:]
        for a in old, new:
            a.replace_steps(start, stop, patch, revision=rev)
        for limit in (0, 1, rng.randrange(5), None):
            assert run(old, limit) == run(new, limit)
            assert old._points == new._points and old._suffix == new._suffix
            assert old.proof_hash == new.proof_hash
            assert new.last_check_backend == "native"
    peer = new.fork(revision=160)
    assert peer.check().status == "accepted_locally"
    new.commit(revision=160)
    assert new._binding is None
    with pytest.raises(ValueError, match="stale"):
        peer.commit(revision=0)
    old.rollback()
    with pytest.raises(ValueError):
        old.check()


def test_shifted_suffix_and_open_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    source = (
        "$c T $. $v x $. fx $f T x $. id $a T x $. alt $a T x $. theorem $p T x $= fx "
        + "id " * 256
        + "alt $."
    )
    session = ProofSession(environment(source))
    with selected():
        a = session.start_attempt(reuse_suffix=True)
    assert isinstance(a, OperationAttempt)
    assert a.check().checked_steps == 258
    spans: list[tuple[int, int]] = []
    window = Binding.window

    def observe(
        b: Binding, proof: tuple[Step, ...], start: int, end: int
    ) -> tuple[list[int], dict[int, list[int] | None]]:
        spans.append((start, end))
        return window(b, proof, start, end)

    monkeypatch.setattr(Binding, "window", observe)
    a.replace_steps(2, 3, ("alt", "id"), revision=0)
    result = a.check()
    assert (result.checked_steps, result.reused_steps) == (65, 194)
    assert spans == [(0, 65)]
    a.replace_steps(0, 1, (Hole("h", 0, ("T", "x")),), revision=1)
    assert run(a, 70) == (70, 70)
    assert spans[1:] == [(0, 64), (64, 70)]
    with pytest.raises(ValueError):
        a.commit(revision=2)
    result = a.check()
    assert result.status == "open" and result.checked_steps == 189
    with pytest.raises(ValueError):
        a.commit(revision=2)
    a.rollback()
    assert a._binding is None
    with pytest.raises(ValueError):
        a.check()


def test_cache_miss_when_only_active_dv_changes() -> None:
    cache = LocalProofCache(2)
    source = SOURCE.replace(
        "${ $d x y $. theorem", "${ fzz $f wff z $. $d x y $. theorem"
    )
    with selected():
        first = ProofSession(environment(source)).start_attempt()
        same = ProofSession(environment(source)).start_attempt()
        other = ProofSession(
            environment(source.replace("$d x y $.", "$d x y z $."))
        ).start_attempt()
        assert first.proof_hash == other.proof_hash
        assert first.check(cache=cache).checked_steps == 7
        assert (
            same.check(cache=cache, max_checked_steps=0).checked_steps == 0
            and same.last_check_backend == "cache"
        )
        assert (
            other.check(cache=cache).checked_steps == 7
            and other.last_check_backend == "native"
        )
