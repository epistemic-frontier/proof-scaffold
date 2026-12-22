"""R23. Ordered units, recoverable contexts and existing session semantics."""

from __future__ import annotations

import gc
import json
import os
import subprocess
import sys
import weakref
from contextlib import ExitStack, closing
from dataclasses import replace
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from struct import pack_into

import pytest

from benchmarks.project033.mm_frontend import Plan, backend, capture
from benchmarks.project033.mm_frontend.unit import NONE, OPS, kernel, native, ordered
from benchmarks.project033.mm_frontend.unit_image import Reader
from benchmarks.project033.mm_frontend.unit_store import Store, attach
from skfd.builder_v2 import MMBuilderV2
from skfd.core import lir
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR, UnitKind
from skfd.interop.mm import read_unit
from skfd.linker.passes import stage2_contracts, stage3_disjoint
from skfd.names import NameResolver
from skfd.proof.agent_handoff import Handoff
from skfd.proof.session import ProofSession
from skfd.proof.slice import TheoremSlice


@pytest.fixture(scope="module", autouse=True)
def require_unit() -> None:
    try:
        if hasattr(kernel(), "native_unit"):
            return
    except ModuleNotFoundError as exc:
        if exc.name != "skfd_analysis_baseline":
            raise
    if os.getenv("SKFD_R23_STRICT") == "1":
        pytest.fail("build the private unit feature")
    pytest.skip("build the R23 benchmark wheel")


def source(folder: Path, text: str, stem: str = "book") -> Plan:
    path = folder / f"{stem}.mm"
    path.write_bytes(text.encode())
    return capture(backend(), folder, path, audit=False)[0]


def read(
    plan: Plan,
    symbols: SymbolInterner,
    origins: OriginTable,
    name: str = "book",
    kind: UnitKind = "library",
    imports: dict[str, dict[str, int]] | None = None,
) -> ProofUnitIR:
    return read_unit(
        plan.paths[0],
        name=name,
        kind=kind,
        interner=symbols,
        origins=origins,
        dependencies=imports or {},
        root=plan.root,
    )


def verify(plan: Plan) -> str:
    subprocess.run(
        [sys.executable, "-m", "skfd.verifier.mmverify", plan.paths[0]],
        check=True,
        capture_output=True,
    )
    assert plan.paths[0].read_bytes() == plan.contents[0]
    return sha256(plan.contents[0]).hexdigest()


def named_rows(r: Reader) -> list[tuple[object, ...]]:
    result: list[tuple[object, ...]] = []
    for i in range(r.rows):
        s = r.row(i)
        result.append(
            (
                OPS[s.op],
                "" if s.label == NONE else r.name(s.label),
                r.formula(s),
                r.references(s),
                r.text(s.text, s.limit),
                r.contract(i) if s.op in (7, 8) else None,
            )
        )
    return result


def test_builder_order_and_native_lir_converge_before_emission(tmp_path: Path) -> None:
    origins, symbols = OriginTable(), SymbolInterner()
    builder = MMBuilderV2(
        interner=symbols,
        origin_table=origins,
        names=NameResolver(),
        unit_id="book",
        origin_module_id="book",
    )
    t = builder.sym.const("T")
    x, y, z = (builder.sym.var(k) for k in "xyz")
    fy, h, fx = (builder.sym.label(k) for k in ("fy", "goal.1", "fx"))
    builder.f(fx, tc=t, var=x)
    with builder.block():
        builder.e(h, tc=t, expr=[x])
        builder.f(fy, tc=t, var=y)
        builder.f(builder.sym.label("fz"), tc=t, var=z)
        builder.d(z, x, y)
        a = builder.a(builder.sym.label("a"), tc=t, expr=[y])
        goal = builder.p(
            builder.sym.label("goal"), tc=t, expr=[y], proof=[fx, h, fy, a]
        )
        builder.export(goal)
    unit = builder.finish()
    from_builder = Reader(ordered([unit], symbols))
    assert from_builder.units[0].exports == (goal,)
    assert from_builder.units[0].source == unit.origin_ref
    for i, stmt in enumerate(unit.lir_stmts):
        row = from_builder.row(i)
        assert (row.source, row.ordinal) == (stmt.origin_ref, stmt.stmt_id)
    plan = source(
        tmp_path,
        "$c T $. $v x y z $. fx $f T x $. ${ goal.1 $e T x $. fy $f T y $. "
        "fz $f T z $. $d z x y $. a $a T y $. goal $p T y $= fx goal.1 fy a $. $}",
    )
    direct = Reader(native(plan))
    other = SymbolInterner()
    parsed = read(plan, other, origins)
    imported = Reader(ordered([parsed], other))
    assert named_rows(imported) == named_rows(direct)
    # Builder supplies implicit interner vocabulary, so the first two declarations differ.
    assert named_rows(from_builder) == named_rows(direct)[2:]
    frame = direct.contract(direct.find("goal"))
    assert [h.label for h in frame.hypotheses] == ["fx", "goal.1", "fy"]
    assert frame.disjoint == {("x", "y")}
    assert TheoremSlice.from_verified(
        plan.contents[0], "goal", verified_sha256=verify(plan)
    ).anchors == frame.anchors("goal")


def test_slot_permutations_preserve_v1_distinctions(tmp_path: Path) -> None:
    statements = set()
    contracts = set()
    for sequence in permutations(["fy $f T y $.", "fz $f T z $.", "h $e T x $."]):
        plan = source(
            tmp_path,
            "$c T $. $v x y z $. fx $f T x $. ${ "
            + " ".join(sequence)
            + " $d y x z $. $d x y $. a $a T z y $. $}",
        )
        symbols = SymbolInterner()
        unit = read(plan, symbols, OriginTable())
        table = symbols.symbol_table()
        old = stage2_contracts.run([unit], table)
        stage3_disjoint.run([unit], table, old)
        new = Reader(ordered([unit], symbols))
        index = new.find("a")
        row = new.row(index)
        slots = new.ids(row.slots, row.pairs)
        expected = old.contracts[row.label]
        mandatory = set(expected.mandatory_vars) | set(expected.mandatory_hyps)
        assert [new.row(i).label for i in slots] == [
            h.label
            for h in unit.lir_stmts
            if isinstance(h, lir.FloatingHyp | lir.EssentialHyp)
            and h.label in mandatory
        ]
        frame = new.contract(index)
        assert frame.disjoint == {("x", "y"), ("x", "z"), ("y", "z")}
        assert frame == Reader(native(plan)).contract(index)
        anchor = frame.anchors("a")
        statements.add(anchor.statement_hash)
        contracts.add(anchor.contract_digest)
    assert len(statements) == 1 and len(contracts) == 6


def test_cross_file_scope_and_sibling_bindings(tmp_path: Path) -> None:
    source(tmp_path, "$v x $. f $f T x $. a $a T x $. $}", "part")
    plan = source(
        tmp_path,
        "$c T $. ${ $[ part.mm $] $[ part.mm $] ${ $v x $. g $f T x $. b $a T x $. $}",
    )
    r = Reader(native(plan))
    a, b = (r.find(k) for k in ("a", "b"))
    assert r.row(a).source == 1 and r.row(b).source == 0
    assert list(r.active(a)) == [0, 2, 3] and list(r.active(b)) == [0, 7, 8]
    assert r.ids(r.row(2).body, r.row(2).refs) == r.ids(r.row(7).body, r.row(7).refs)
    assert r.contract(a).hypotheses[0].label == "f"
    assert r.contract(b).hypotheses[0].label == "g"
    symbols = SymbolInterner()
    assert named_rows(
        Reader(ordered([read(plan, symbols, OriginTable())], symbols))
    ) == named_rows(r)


def test_ordered_units_isolate_hypotheses_and_preserve_qualified_ids(
    tmp_path: Path,
) -> None:
    origins, symbols = OriginTable(), SymbolInterner()
    imports: dict[str, dict[str, int]] = {}
    units = []
    for name, kind, text in [
        ("F", "foundation", "$c T $. $v x $. fx $f T x $. ax $a T x $."),
        ("A", "library", "h $e T x $. same $a T x $."),
        ("B", "library", "spare $a T x $."),
        ("U", "application", "goal $p T x $= ( ax B::spare ax ) AB $."),
    ]:
        role: UnitKind = (
            "foundation"
            if kind == "foundation"
            else ("application" if kind == "application" else "library")
        )
        unit = read(source(tmp_path, text, name), symbols, origins, name, role, imports)
        table = symbols.symbol_table()
        imports[name] = {table[s].local_name: s for s in unit.exports}
        units.append(unit)
    r = Reader(ordered(units, symbols))
    t = r.row(r.find("goal", 3))
    slots = r.ids(t.slots, t.pairs)
    assert [r.name(r.row(i).label) for i in slots] == ["fx"]
    assert r.ids(t.refs, t.slots) == (
        imports["F"]["ax"],
        imports["B"]["spare"],
        imports["F"]["ax"],
    )
    assert r.text(t.text, t.limit) == "AB"
    assert r.symbol(imports["B"]["spare"])[:3] == ("B", "spare", "Label")
    assert r.row(r.find("same", 1)).pairs - r.row(r.find("same", 1)).slots == 2
    with pytest.raises(ValueError, match="relocat"):
        r.contract(r.find("goal", 3))
    with pytest.raises(ValueError):
        ordered(units[::-1], symbols)
    with pytest.raises(ValueError, match="unexported"):
        ordered([*units[:2], replace(units[2], exports=[]), units[3]], symbols)
    with pytest.raises(ValueError, match="hypothesis"):
        ordered(
            [units[0], replace(units[1], exports=[r.row(r.find("h", 1)).label])],
            symbols,
        )
    # Equal local names in separate origins are distinct. Retain both keys.
    aliased = SymbolInterner()
    twins = [
        read(source(tmp_path, "$c T $. a $a T $.", n), aliased, origins, n)
        for n in ("L", "R")
    ]
    view = Reader(ordered(twins, aliased))
    assert view.row(view.find("a", 0)).label != view.row(view.find("a", 1)).label


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("$v x $. q $a T x $.", "missing active"),
        ("${ $v x $. $} f $f T x $.", "inactive math"),
        ("${ h $e T $. $} q $p T $= ( h ) A $.", "inactive proof"),
        ("a $a T $. a $a T $.", "duplicate"),
        ("q $p T $= ( q ) A $.", "unknown proof"),
        ("q $p T $= ( ) ? $.", "malformed"),
        ("$v x $. $d x x $.", "invalid"),
        ("${", "unclosed"),
        ("$}", "unexpected"),
    ],
)
def test_scope_diagnostics_preserve_input_site(
    tmp_path: Path, text: str, problem: str
) -> None:
    with pytest.raises(ValueError, match=problem):
        native(source(tmp_path, "$c T $.\n" + text))


def test_foundation_and_truncated_images_fail_closed(tmp_path: Path) -> None:
    plan = source(tmp_path, "$c T $. h $e T $. a $a T $.")
    with pytest.raises(ValueError, match="foundation"):
        native(plan, kind="foundation")
    raw = native(plan)
    for broken in (raw[:-1], raw[:10], raw + b"x"):
        with pytest.raises(ValueError):
            Reader(broken)
    # A chain that refers to itself would never reach the root.
    buf = bytearray(raw)
    reader = Reader(raw)
    pack_into("<I", buf, reader._rows + 2 * 64 + 12, 2)
    with pytest.raises(ValueError, match="invalid unit row"):
        Reader(bytes(buf)).row(2)


memfd = pytest.mark.skipif(
    not hasattr(os, "memfd_create"), reason="Linux sealed unit projection"
)


@memfd
def test_hidden_disjointness_survives_a_public_projection(tmp_path: Path) -> None:
    plan = source(
        tmp_path,
        "$c T $. $v x y z $. fx $f T x $. fy $f T y $. fz $f T z $. "
        "${ h $e T y $. $d x y $. drop $a T x $. $} "
        "${ $d x z $. goal $p T x $= fx fz fz drop $. $}",
    )
    pin = verify(plan)
    with closing(Store()) as store, attach(
        store.publish(plan, expected=0).handle
    ) as view:
        with pytest.raises(ValueError, match="digest"):
            view.sessions("0" * 64)
        sessions = view.sessions(pin)
        goal = sessions.open("goal", authoring=False)
        assert goal.environment == TheoremSlice.from_verified(
            plan.contents[0], "goal", verified_sha256=pin
        )
        assert goal.environment.disjoint == {("x", "z")}
        assert not view.reader.contract(view.reader.find("goal")).disjoint
        assert goal.start_attempt().check().status == "accepted_locally"
        missing = ProofSession(replace(goal.environment, disjoint=frozenset()))
        assert (
            missing.anchors == goal.anchors
            and missing.environment_hash != goal.environment_hash
        )
        assert missing.start_attempt().check().status == "rejected"


@memfd
def test_compressed_authoring_with_cache_lifetime_and_visibility(
    tmp_path: Path,
) -> None:
    plan = source(
        tmp_path, "$c T $. a $a T $. b $a T $. p $p T $= ( a ) A $. q $p T $= a $."
    )
    pin = verify(plan)
    with closing(Store()) as store, attach(
        store.publish(plan, expected=0).handle
    ) as view:
        sessions = view.sessions(pin)
        first = sessions.open("p", references=["a"])
        second = sessions.open("p", references=["a", "a"])
        assert first is not second and first.environment is second.environment
        assert first.environment == TheoremSlice.for_authoring(
            plan.contents[0], "p", verified_sha256=pin, references=["a"]
        )
        assert (
            first.environment_hash
            != sessions.open("p", references=["b"]).environment_hash
        )
        with pytest.raises(ValueError, match="ordinary RPN"):
            sessions.open("p", authoring=False)
        for extra in ("p", "q", "missing"):
            with pytest.raises(ValueError, match="reference"):
                sessions.open("p", references=[extra])
        ref = weakref.ref(first.environment)
        attempt = first.start_attempt()
        rev = attempt.replace_steps(0, 0, ("a",), revision=0)
        assert attempt.check().status == "accepted_locally"
        attempt.commit(revision=rev)
        assert first.proof_tokens == ("a",) and second.proof_tokens == ()
        del attempt, first, second
        gc.collect()
        assert ref() is None


@memfd
def test_retirement_old_readers_and_failed_generation(tmp_path: Path) -> None:
    a = source(tmp_path, "$c t $. a $a t $. p $p t $= a $.")
    b = source(tmp_path, "$c t $. b $a t $. p $p t $= b $.")
    bad = source(tmp_path, "$c t $. p $p t $= gone $.")
    for capacity in (1, 2):
        with ExitStack() as held:
            with closing(Store(capacity)) as store:
                seed = store.publish(a, expected=0)
                old = held.enter_context(attach(seed.handle)).reader
                edit = store.publish(b, expected=1)
                assert not edit.reused
                with pytest.raises(ValueError, match="binding"), attach(
                    replace(edit.handle, plan=seed.handle.plan)
                ):
                    pytest.fail("wrong source plan accepted")
                with pytest.raises(ValueError, match="unknown proof"):
                    store.publish(bad, expected=2)
                with attach(edit.handle) as fresh:
                    assert fresh.reader.references(
                        fresh.reader.row(fresh.reader.find("p"))
                    ) == ("b",)
                undo = store.publish(a, expected=2)
                assert undo.reused == (capacity == 2)
                assert seed.handle.digest == undo.handle.digest and undo.serial == 3
                with pytest.raises(ValueError, match="stale generation"):
                    store.publish(a, expected=1)
            assert old.references(old.row(old.find("p"))) == ("a",)


@memfd
def test_session_input_rejects_an_include_closure_or_stub(tmp_path: Path) -> None:
    source(tmp_path, "$c t $. a $a t $.", "part")
    for text in ("$[ part.mm $] p $p t $= a $.", "$( DEV_STUBBED $) $c t $. a $a t $."):
        plan = source(tmp_path, text)
        with closing(Store()) as store, attach(
            store.publish(plan, expected=0).handle
        ) as view:
            with pytest.raises(ValueError, match="digest"):
                view.sessions(sha256(plan.contents[0]).hexdigest())


@memfd
def test_real_handoff_uses_compatible_environments_and_private_edits() -> None:
    root = Path(__file__).resolve().parents[2] / "examples/agent_team"
    handoff = Handoff.load(root / "task.json")
    task = json.loads((root / "task.json").read_text())
    plan, _ = capture(backend(), root, root / task["base"], audit=False)
    assert verify(plan) == task["base_sha256"]
    with closing(Store()) as store, attach(
        store.publish(plan, expected=0).handle
    ) as view:
        factory = view.sessions(task["base_sha256"])
        for label in handoff.order:
            current = handoff.workspace.session(label)
            local = factory.open(
                label, authoring=False, references=task["targets"][label]
            )
            assert local.environment == current.environment
            assert local.environment_hash == current.environment_hash
            attempt = local.start_attempt()
            reply = json.loads(
                (root / "replay" / "responses" / f"{label}.json").read_text()
            )
            revision = attempt.replace_steps(
                0, len(local.proof_tokens), tuple(reply["proof"]), revision=0
            )
            assert attempt.check().status == "accepted_locally"
            attempt.rollback()
            assert revision == 1 and local.proof_tokens == current.proof_tokens
            handoff.apply(reply, commit=True)
            assert current.proof_tokens == tuple(reply["proof"])
        assert (
            sha256(handoff.workspace.emit_full()).hexdigest()
            == json.loads((root / "replay/verification.json").read_text())[
                "artifact_sha256"
            ]
        )


def test_colliding_math_spellings_need_relocation() -> None:
    symbols = SymbolInterner()
    t, u = [
        symbols.intern(
            origin_module_id=name, local_name="T", kind="Const", origin_ref=0
        )
        for name in ("F", "G")
    ]
    a = symbols.intern(origin_module_id="U", local_name="a", kind="Label", origin_ref=0)
    unit = ProofUnitIR(
        "U", 0, "U", [lir.Comment(7, 0, "labels"), lir.Axiom(9, 0, a, t, [u])], [a]
    )
    r = Reader(ordered([unit], symbols))
    assert r.text(r.row(0).text, r.row(0).limit) == "labels"
    assert r.ids(r.row(1).body, r.row(1).refs) == (t, u)
    with pytest.raises(ValueError, match="relocate"):
        r.contract(1)


@memfd
def test_unbound_reader_cannot_supply_a_session(tmp_path: Path) -> None:
    from benchmarks.project033.mm_frontend.unit_store import View

    plan = source(tmp_path, "$c T $. a $a T $. p $p T $= a $.")
    raw = Reader(native(plan))
    forged = View(raw, "f" * 64)
    with pytest.raises(ValueError, match="binding"):
        forged.sessions("f" * 64)
    with closing(Store()) as store, attach(
        store.publish(plan, expected=0).handle
    ) as view:
        with pytest.raises(ValueError, match="binding"):
            replace(view, artifact="0" * 64).sessions("0" * 64)


def test_named_disjoint_pairs_use_spelling_after_qualified_projection(
    tmp_path: Path,
) -> None:
    symbols = SymbolInterner()
    t = symbols.intern(origin_module_id="T", local_name="T", kind="Const", origin_ref=0)
    x, y = [
        symbols.intern(origin_module_id=m, local_name=n, kind="Var", origin_ref=0)
        for m, n in (("Z", "x"), ("A", "y"))
    ]
    fx, fy, a = [
        symbols.intern(origin_module_id="U", local_name=n, kind="Label", origin_ref=0)
        for n in ("fx", "fy", "a")
    ]
    unit = ProofUnitIR(
        "U",
        0,
        "U",
        [
            lir.FloatingHyp(0, 0, fx, t, x),
            lir.FloatingHyp(1, 0, fy, t, y),
            lir.DisjointVar(2, 0, [x, y]),
            lir.Axiom(3, 0, a, t, [x, y]),
        ],
        [a],
    )
    direct = Reader(
        native(
            source(
                tmp_path,
                "$c T $. $v x y $. fx $f T x $. fy $f T y $. $d x y $. a $a T x y $.",
            )
        )
    )
    expected = direct.contract(direct.find("a"))
    r = Reader(ordered([unit], symbols))
    actual = r.contract(r.find("a"))
    # v1 canonicalizes both orientations, so hashes alone cannot detect this.
    assert expected.anchors("a") == actual.anchors("a")
    assert actual == expected
