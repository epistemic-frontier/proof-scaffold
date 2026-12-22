"""R21. Compare views of the same input without treating analysis as verification."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from hashlib import sha256
from importlib import import_module
from itertools import permutations
from pathlib import Path

import pytest
from skfd.analysis import Fact, Snapshot, Unavailable, analyze
from skfd.builder_v2 import MMBuilderV2
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR, UnitKind
from skfd.interop.mm import read_unit
from skfd.linker.api import LinkerV1
from skfd.names import NameResolver
from skfd.proof._native_attempt import NativeAttempt, extension
from skfd.proof.session import Attempt, ProofSession, attempt_backend
from skfd.proof.slice import Contract, TheoremSlice
from skfd.verifier.mmverify import MMError

from benchmarks.project033.native.facts import rows
from benchmarks.project033.semantic_contract import (
    census,
    link_after_ordering,
    local_view,
    visibility_order,
)

ORDER = """$c T $. $v x y z $. fx $f T x $.
${ h $e T x $. fy $f T y $. fz $f T z $. $d z x y $.
   a $a T y $. goal $p T y $= fx h fy a $. $}
"""
SAVE = """$c T $. a $a T $. spare $a T $.
${ h1 $e T $. h2 $e T $. join $a T $. $}
goal $p T $= ( a join spare ) AZDB $.
"""
DUMMY = """$c T $. $v x y z $. fx $f T x $. fy $f T y $. fz $f T z $.
${ h $e T y $. $d x y $. drop $a T x $. $}
${ $d x z $. goal $p T x $= fx fz fz drop $. $}
"""
FOUNDATION = "$c T $. $v x $. fx $f T x $. ax $a T x $.\n"


@pytest.fixture(scope="module", autouse=True)
def require_optional_backends() -> None:
    if os.getenv("SKFD_R21_STRICT") == "1":
        assert extension() is not None
        assert os.environ["SKFD_R21_NATIVE"] and os.environ["SKFD_R21_KNIFE"]


def write(root: Path, text: str, stem: str = "book") -> Path:
    entry = root / f"{stem}.mm"
    entry.write_bytes(text.encode())
    return entry


def verify(entry: Path, error: str | None = None) -> None:
    mm = subprocess.run(
        [sys.executable, "-m", "skfd.verifier.mmverify", entry],
        text=True,
        capture_output=True,
    )
    if error is None:
        assert mm.returncode == 0, mm.stderr
    else:
        assert mm.returncode != 0 and error in mm.stderr, mm.stderr
    if knife := os.getenv("SKFD_R21_KNIFE"):
        verdict = subprocess.run(
            [knife, "--verify", entry], text=True, capture_output=True
        )
        assert verdict.returncode == int(error is not None), verdict
        if error is None:
            assert "0 diagnostics issued" in verdict.stdout + verdict.stderr


def verified_slice(entry: Path) -> TheoremSlice:
    data = entry.read_bytes()
    verify(entry)
    assert entry.read_bytes() == data
    return TheoremSlice.from_verified(
        data, "goal", verified_sha256=sha256(data).hexdigest()
    )


def audit(entry: Path) -> Snapshot:
    snapshot = analyze(entry)
    assert not snapshot.unavailable
    if native := os.getenv("SKFD_R21_NATIVE"):
        rust = subprocess.check_output([native, entry, "--facts"])
        assert rust == b"".join(
            json.dumps(row).encode() + b"\n" for row in rows(snapshot)
        )
    return snapshot


def test_ordered_frame_includes_essential_only_variables(tmp_path: Path) -> None:
    entry = write(tmp_path, ORDER)
    env = verified_slice(entry)
    link = local_view(entry, "goal")
    facts = audit(entry)
    frame = Contract.from_active(
        tuple(env.hypotheses.values()), env.conclusion, env.variables, env.disjoint
    )
    assert frame == link.frame == facts.contract("goal")
    assert [h.label for h in frame.hypotheses] == ["fx", "h", "fy"]
    assert frame.conclusion == ("T", "y")
    assert frame.disjoint == {("x", "y")}
    assert len(env.disjoint) == 3
    assert link.executed_names == {"fx", "h", "fy", "a"}
    assert facts.direct_calls("goal") == {"a": 1}
    assert frame.anchors("goal") == env.anchors


def test_statement_identity_does_not_fix_slot_order(tmp_path: Path) -> None:
    left = verified_slice(write(tmp_path, ORDER))
    reordered = ORDER.replace("h $e T x $. fy $f T y $.", "fy $f T y $. h $e T x $.")
    right = verified_slice(write(tmp_path, reordered.replace("fx h fy", "fx fy h")))
    assert left.anchors.statement_hash == right.anchors.statement_hash
    assert left.anchors.contract_digest != right.anchors.contract_digest


def test_proof_only_dv_changes_verdict_at_fixed_public_frame(tmp_path: Path) -> None:
    entry = write(tmp_path, DUMMY)
    env = verified_slice(entry)
    good = audit(entry)
    frame = good.contract("goal")
    assert not frame.disjoint and ("x", "z") in env.disjoint
    assert [h.label for h in frame.hypotheses] == ["fx"]
    assert frame == local_view(entry, "goal").frame
    broken = write(tmp_path, DUMMY.replace("$d x z $.", ""))
    bad = audit(broken)
    assert bad.contract("goal") == local_view(broken, "goal").frame == frame
    assert good.direct_calls("goal") == bad.direct_calls("goal") == {"drop": 1}
    verify(broken, "disjoint violation")


@pytest.mark.parametrize(("code", "calls"), [("AZDB", 1), ("AAB", 2)])
def test_saved_result_is_not_another_call(
    tmp_path: Path, code: str, calls: int
) -> None:
    entry = write(tmp_path, SAVE.replace("AZDB", code))
    verify(entry)
    facts = audit(entry)
    link = local_view(entry, "goal")
    assert link.written == facts.references("goal").labels == ("a", "join", "spare")
    assert link.executed_names == {"a", "join"}
    assert list(facts.direct_calls("goal").items()) == [("a", calls), ("join", 1)]
    assert not facts.callers("spare")


def test_unavailable_is_not_an_empty_relation(tmp_path: Path) -> None:
    entry = write(tmp_path, FOUNDATION + "goal $p T x $= ( ) A $.\n")
    verify(entry)
    assert audit(entry).direct_calls("goal") == {}
    entry = write(tmp_path, SAVE.replace("AZDB", "D"))
    facts = analyze(entry)
    assert Fact.CALLS in facts.unavailable
    assert facts.references("goal").labels == ("a", "join", "spare")
    with pytest.raises(Unavailable):
        facts.direct_calls("goal")
    verify(entry, "unknown compressed proof reference")


@pytest.mark.parametrize(
    ("steps", "code", "error"),
    [
        ("fx h fy a", None, None),
        ("fx fy fy a", "essential_mismatch", "doesn't match hypothesis"),
        ("fx h fx a", "disjoint_violation", "disjoint violation"),
        ("fx fy fx a", "essential_mismatch", "disjoint violation"),
    ],
)
def test_local_and_full_verdicts(
    tmp_path: Path, steps: str, code: str | None, error: str | None
) -> None:
    env = verified_slice(write(tmp_path, ORDER))
    candidate = write(tmp_path, ORDER.replace("fx h fy a", steps), "candidate")
    assert audit(candidate).direct_calls("goal") == {"a": 1}
    verify(candidate, error)
    results = []
    for cls, backend in [(Attempt, "python"), (NativeAttempt, "native")]:
        if cls is NativeAttempt and extension() is None:
            continue
        with attempt_backend(cls):
            attempt = ProofSession(env).start_attempt()
        attempt.replace_steps(0, len(env.proof), tuple(steps.split()), revision=0)
        result = attempt.check()
        assert attempt.last_check_backend == backend
        assert result.status == ("rejected" if code else "accepted_locally")
        if code:
            assert result.diagnostic is not None
            diag = result.diagnostic
            assert (diag.code, diag.offset, diag.rule) == (code, 3, "a")
        results.append((result.status, result.diagnostic))
    assert all(result == results[0] for result in results)


def read_units(
    root: Path, proof: str, *, extra: bool = False
) -> tuple[list[ProofUnitIR], OriginTable, SymbolInterner]:
    origins, symbols = OriginTable(), SymbolInterner()
    imports: dict[str, dict[str, int]] = {}
    units: list[ProofUnitIR] = []

    def add(stem: str, kind: UnitKind, text: str) -> None:
        unit = read_unit(
            write(root, text, stem),
            name=stem,
            kind=kind,
            interner=symbols,
            origins=origins,
            dependencies=imports,
        )
        table = symbols.symbol_table()
        imports[stem] = {table[i].local_name: i for i in unit.exports}
        units.append(unit)

    add("F", "foundation", FOUNDATION)
    if extra:
        add("D", "library", "spare $a T x $.\n")
    add("U", "library", f"goal $p T x $= {proof} $.\n")
    return units, origins, symbols


@pytest.mark.parametrize("proof", ["fx ax", "( ax ) AB", "( ) A", "( ax spare ) AB"])
def test_order_before_decoding(tmp_path: Path, proof: str) -> None:
    units, origins, symbols = read_units(tmp_path, proof, extra="spare" in proof)
    expected = LinkerV1.link(
        units=units, origin_table=origins, interner=symbols, conformance_level=1
    )
    verify(write(tmp_path, expected.mm_text, "linked"))
    rejected = 0
    for order in permutations(units):
        # Measure the installed linker too. Allow the known defect to disappear.
        try:
            control = LinkerV1.link(
                units=list(order),
                origin_table=origins,
                interner=symbols,
                conformance_level=1,
            )
        except MMError as exc:
            assert proof in {"( ax ) AB", "( ) A"} and order[0] == units[-1]
            assert str(exc) == "unknown compressed proof reference"
            rejected += 1
        else:
            assert control.mm_text == expected.mm_text
            assert control.source_map == expected.source_map
        # The unused spare is the only edge from U to D.
        assert visibility_order(list(order)) == units
        actual = link_after_ordering(list(order), origins, symbols)
        assert actual.mm_text == expected.mm_text
        assert actual.source_map == expected.source_map
    print(f"{proof} — current linker rejected {rejected}, ordered control rejected 0")


def test_invalid_slot_still_fails_after_sorting(tmp_path: Path) -> None:
    units, origins, symbols = read_units(tmp_path, "( ax ) AC")
    for order in permutations(units):
        with pytest.raises(MMError, match="unknown compressed proof reference"):
            link_after_ordering(list(order), origins, symbols)


def test_foundation_is_a_stricter_profile(tmp_path: Path) -> None:
    entry = write(
        tmp_path, FOUNDATION + "$v y $. fy $f T y $. $d x y $. goal $p T x $= fx $."
    )
    verify(entry)
    assert not audit(entry).contract("goal").disjoint
    with pytest.raises(ValueError, match="before exporting a foundation"):
        local_view(entry, "goal")


def test_include_resolution_is_an_explicit_capability(tmp_path: Path) -> None:
    write(tmp_path, FOUNDATION, "base")
    entry = write(
        tmp_path,
        "$( $[ ignored.mm $] $) $[ base.mm $] $[ base.mm $] goal $p T x $= fx ax $.",
    )
    assert (
        analyze(entry, root=tmp_path).contract("goal")
        == local_view(entry, "goal").frame
    )
    if extension() is not None:
        native = import_module("proof_scaffold_native")
        for lint in (native.lint, native.Resident().lint):
            with pytest.raises(ValueError, match="includes"):
                lint(str(entry), [])
    write(tmp_path, "$[ book.mm $]", "base")
    with pytest.raises(ValueError, match="Cyclic include"):
        analyze(entry, root=tmp_path)


def review(entry: Path, expected: int) -> bytes:
    cmd = [
        sys.executable,
        "-m",
        "skfd.cli",
        "--root",
        str(entry.parent),
        "lint",
        "--review",
        "--json",
        str(entry),
    ]
    report = subprocess.run(cmd, capture_output=True)
    assert report.returncode == expected, report.stderr
    if extension() is not None:
        native = import_module("proof_scaffold_native")
        for lint in (native.lint, native.Resident().lint):
            status, payload, _ = lint(str(entry), [])
            assert (status, payload) == (expected, report.stdout)
    return report.stdout


def test_static_review_does_not_prove_the_conclusion(tmp_path: Path) -> None:
    entry = write(tmp_path, "$c T U $. a $a T $. goal $p U $= a $.\n")
    assert audit(entry).direct_calls("goal") == {"a": 1}
    assert json.loads(review(entry, 0))["ok"]
    verify(entry, "assertion proved doesn't match")


def test_builder_and_native_source_converge_after_emission(tmp_path: Path) -> None:
    origins, symbols = OriginTable(), SymbolInterner()
    mm = MMBuilderV2(
        interner=symbols,
        origin_table=origins,
        names=NameResolver(),
        unit_id="book",
        origin_module_id="book",
    )
    t = mm.sym.const("T")
    x, y, z = (mm.sym.var(v) for v in ("x", "y", "z"))
    # Give the three mandatory slots the reverse numeric order.
    fy, h, fx = (mm.sym.label(k) for k in ("fy", "goal.1", "fx"))
    mm.f(fx, tc=t, var=x)
    with mm.block():
        mm.e(h, tc=t, expr=[x])
        mm.f(fy, tc=t, var=y)
        mm.f(mm.sym.label("fz"), tc=t, var=z)
        mm.d(z, x, y)
        a = mm.a(mm.sym.label("a"), tc=t, expr=[y])
        goal = mm.p(mm.sym.label("goal"), tc=t, expr=[y], proof=[fx, h, fy, a])
        mm.export(goal)
    result = link_after_ordering([mm.finish()], origins, symbols)
    entry = write(tmp_path, result.mm_text)
    verify(entry)
    assert (
        audit(entry).contract("goal")
        == local_view(
            write(tmp_path, ORDER.replace(" h ", " goal.1 "), "source"), "goal"
        ).frame
    )


def test_unused_header_still_needs_a_binding(tmp_path: Path) -> None:
    entry = write(tmp_path, SAVE.replace("join spare )", "join missing )"))
    diagnostics = json.loads(review(entry, 1))["diagnostics"]
    assert [diag["code"] for diag in diagnostics] == ["MM005"]
    with pytest.raises(ValueError, match="missing"):
        local_view(entry, "goal")


def test_census_counts_exceptions_and_checks_its_pin(tmp_path: Path) -> None:
    for text, ordinary, interleaved, unused in [(ORDER, 1, 2, 0), (SAVE, 0, 0, 1)]:
        data = [
            json.dumps(r).encode() + b"\n" for r in rows(analyze(write(tmp_path, text)))
        ]
        digest = sha256(b"".join(data)).hexdigest()
        counts = census(data, digest)
        assert counts["ordinary"] == ordinary
        assert counts["floating_after_essential"] == interleaved
        assert counts["unused_header_assertion"] == unused
        with pytest.raises(ValueError, match="digest"):
            census(data[:-1], digest)
