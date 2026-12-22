"""R24 differential fixtures. The research wheel remains opt-in."""

from __future__ import annotations

import os
import sys
import subprocess
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from importlib import import_module
from itertools import permutations
from pathlib import Path
from collections.abc import Callable
from struct import pack_into

import pytest

from benchmarks.project033.mm_frontend import backend, capture
from benchmarks.project033.mm_frontend.link import Result, attach, link, native, publish
from benchmarks.project033.mm_frontend.unit import NONE
from benchmarks.project033.mm_frontend.unit_store import Store, attach as attach_unit
from skfd.builder_v2 import MMBuilderV2
from skfd.names import NameResolver
from skfd.verifier.axiom_audit import AuditError, audit_release
from skfd.core import lir
from skfd.core.diag import LinkerDiagError
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR, UnitKind
from skfd.interop.mm import read_unit
from skfd.linker.api import LinkerV1, prepare
from skfd.verifier.mmverify import MMError
from skfd.web.theorem_browser import build_theorem_graph, build_mm_context_bundle


@pytest.fixture(autouse=True)
def kernel() -> None:
    try:
        m = import_module("skfd_analysis_baseline")
    except ModuleNotFoundError as exc:
        if exc.name != "skfd_analysis_baseline" or os.getenv("SKFD_R24_STRICT") == "1":
            raise
        pytest.skip("requires private link feature")
    if not hasattr(m, "link_units"):
        if os.getenv("SKFD_R24_STRICT") == "1":
            pytest.fail("missing link feature")
        pytest.skip("requires private link feature")


class Book:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.origins = OriginTable()
        self.symbols = SymbolInterner()
        self.deps: dict[str, dict[str, int]] = {}

    def add(
        self, name: str, text: str, kind: UnitKind = "library", *, imports: bool = True
    ) -> ProofUnitIR:
        p = self.root / f"{name}.mm"
        p.write_bytes(text.encode())
        u = read_unit(
            p,
            name=name,
            kind=kind,
            interner=self.symbols,
            origins=self.origins,
            dependencies=self.deps if imports else {},
        )
        symbols = self.symbols.symbol_table()
        self.deps[name] = {symbols[i].local_name: i for i in u.exports}
        return u

    def compare(self, units: list[ProofUnitIR], compressed: bool = False) -> Result:
        r = link(units, self.origins, self.symbols, compressed=compressed)
        ref = LinkerV1.link(
            units=units,
            origin_table=self.origins,
            interner=self.symbols,
            compressed=compressed,
            conformance_level=1,
        )
        prepared = prepare(units, self.origins, self.symbols, 1)
        assert [units[i] for i in r.order] == prepared.units
        assert r.artifact() == ref.mm_text.encode()
        assert {i: r.name(i) for i in range(r.symbols)} == prepared.relocation
        assert [(s.line, s.origin) for s in r.sites() if s.origin != NONE] == [
            (e.line, e.origin) for e in ref.source_map.entries
        ]
        assert {
            r.name(s.assertion): s.line for s in r.sites() if s.assertion != NONE
        } == ref.label_lines
        g = build_theorem_graph(
            units=units,
            origin_table=self.origins,
            interner=self.symbols,
            conformance_level=1,
        )
        assert {k: list(v) for k, v in r.graph()} == g.edges
        assert all(r.name(n.sid) == n.label for n in g.nodes)
        return r

    def verify(self, r: Result, *, ok: bool = True) -> Path:
        path = self.root / "out.mm"
        path.write_bytes(r.artifact())
        cmd = [sys.executable, "-m", "skfd.verifier.mmverify", str(path)]
        mm = subprocess.run(cmd, capture_output=True)
        assert (mm.returncode == 0) == ok, mm.stderr
        if knife := os.getenv("METAMATH_KNIFE"):
            run = subprocess.run([knife, "--verify", str(path)], capture_output=True)
            assert run.returncode == int(not ok), run
            if ok:
                assert b"0 diagnostics issued" in run.stdout + run.stderr
        elif os.getenv("SKFD_R24_STRICT") == "1":
            pytest.fail("missing independent verifier")
        assert sha256(path.read_bytes()).hexdigest() == r.digest()
        return path


def test_vocabulary_only_import_can_precede_provider(tmp_path: Path) -> None:
    b = Book(tmp_path)
    d = b.add("D", "$c t $.")
    u = b.add("U", "a $a t $.")
    b.verify(b.compare([u, d]))
    # Scope in the declaring unit still matters.
    bad = replace(d, lir_stmts=[*u.lir_stmts, *d.lir_stmts])
    with pytest.raises(ValueError, match="inactive math token"):
        link([bad], b.origins, b.symbols)


@pytest.mark.parametrize(
    "proof",
    ["fx ax", "( ax ) AB", "( ) A", "( ax spare ) AB", "( ax ax ) AC", "( ax ) A"],
)
def test_slots_order_and_written_visibility(tmp_path: Path, proof: str) -> None:
    b = Book(tmp_path)
    units = [b.add("F", "$c T $. $v x $. fx $f T x $. ax $a T x $.", "foundation")]
    if "spare" in proof:
        units.append(b.add("D", "spare $a T x $."))
    units.append(b.add("U", f"goal $p T x $= {proof} $."))
    for compressed in (False, True):
        pins = set()
        for pair in permutations(units):
            r = b.compare(list(pair), compressed)
            assert list(dict(r.graph()).values()) == [
                (b.deps["F"]["ax"],) if proof != "( ) A" and proof != "( ax ) A" else ()
            ]
            pins.add(r.digest())
        assert len(pins) == 1
        b.verify(r)


def test_relocate_and_preserve_duplicate_tables(tmp_path: Path) -> None:
    b = Book(tmp_path)
    a, b2 = [
        b.add(k, "$c t $. a $a t $. b $p t $= ( a a ) B $.", imports=False)
        for k in ("L", "R")
    ]
    c = b.add("U", "c $p R::t $= R::b $.")
    for compress in (True, False):
        r = b.compare([c, a, b2], compress)
        assert b"( a0 a0 ) B" in b" ".join(r.artifact().split())
        assert b"c $p t0" in r.artifact()
        b.verify(r)
    bundle = build_mm_context_bundle(
        units=[c, a, b2], origin_table=b.origins, interner=b.symbols
    )
    assert bundle.mm_lines[bundle.label_to_line["b0"] - 1].startswith("b0 $p t0")


def test_bad_recall_after_ordering(tmp_path: Path) -> None:
    b = Book(tmp_path)
    f = b.add("F", "$c T $. $v x $. fx $f T x $. ax $a T x $.", "foundation")
    u = b.add("U", "q $p T x $= ( ax ) AC $.")
    for pair in permutations([u, f]):
        for build in (
            lambda: link(list(pair), b.origins, b.symbols),
            lambda: prepare(list(pair), b.origins, b.symbols, 1),
        ):
            with pytest.raises(MMError, match="unknown compressed proof reference"):
                build()


def test_saves_recalls_interleaving_and_wrapping(tmp_path: Path) -> None:
    b = Book(tmp_path)
    name = "f" * 79
    u = b.add(
        "U",
        f"$c T $. $v x y $. fx $f T x $. ${{ h $e T x $. fy $f T y $. $d x y $. a $a T y $. p $p T y $= fx h fy a $. $}} {name} $a T x $. ${{ l $e T x $. r $e T x $. combine $a T x $. $}} repeated $p T x $= fx fx {name} fx {name} combine $. long $p T x $= fx "
        + (name + " ") * 85
        + "$.",
    )
    u = replace(
        u, lir_stmts=[lir.Comment(0, 0, "hello\r\nline 2\nline 3"), *u.lir_stmts]
    )
    for compress in (False, True):
        r = b.compare([u], compress)
        if compress:
            assert b"Z" in r.artifact()
            assert b"( a ) ABCD" in b" ".join(r.artifact().split())
        b.verify(r)


def test_link_does_not_grant_acceptance(tmp_path: Path) -> None:
    b = Book(tmp_path)
    unit = b.add("U", "$c T W $. a $a T $. goal $p W $= a $.")
    for compressed in (False, True):
        b.verify(b.compare([unit], compressed), ok=False)


def diagnostics(
    b: Book, units: list[ProofUnitIR], code: str, *, compressed: bool = False
) -> None:
    build: Callable[[], object]

    def py() -> object:
        return LinkerV1.link(
            units=units,
            origin_table=b.origins,
            interner=b.symbols,
            compressed=compressed,
            conformance_level=1,
        )

    def rust() -> object:
        return link(units, b.origins, b.symbols, compressed=compressed)

    errors = []
    for build in [py, rust]:
        with pytest.raises(LinkerDiagError) as caught:
            build()
        assert caught.value.diag.error_code == code
        errors.append(caught.value.diag.to_json())
    assert errors[0] == errors[1]


def test_diagnostics_precedence_and_unused_slots(tmp_path: Path) -> None:
    b = Book(tmp_path)
    a = b.add("A", "$c T $. a $a T $.")
    z = b.add("Z", "z $p T $= ( a ) A $.")
    diagnostics(
        b,
        [a, replace(z, exports=[*z.exports, a.exports[-1]])],
        "E_FOREIGN_LABEL_EXPORT",
    )
    diagnostics(b, [z, replace(a, exports=[a.exports[0]])], "E_SYMBOL_NOT_EXPORTED")
    diagnostics(b, [replace(z, kind="foundation"), a], "E_FOUNDATION_DEPENDENCY")
    diagnostics(b, [a, replace(z, unit_id="A")], "E_DUPLICATE_UNIT")
    diagnostics(
        b,
        [replace(a, kind="foundation"), replace(z, kind="foundation")],
        "E_MULTIPLE_FOUNDATIONS",
    )
    cycle = replace(
        a,
        lir_stmts=[
            a.lir_stmts[0],
            lir.Theorem(
                1,
                0,
                b.deps["A"]["a"],
                a.exports[0],
                [],
                [],
                lir.CompressedProof(z.exports, "B"),
            ),
        ],
    )
    for order in permutations([cycle, z]):
        diagnostics(b, list(order), "E_DEPENDENCY_CYCLE")
    tc, ax = a.exports
    double = replace(z, lir_stmts=[lir.Theorem(0, 3, z.exports[0], tc, [], [ax, ax])])
    diagnostics(b, [a, double], "E_COMPRESSED_PROOF", compressed=True)
    hypotheses: list[lir.LIRStmt] = [
        lir.EssentialHyp(5, 0, ax, tc, []),
        lir.FloatingHyp(
            5,
            0,
            ax,
            tc,
            b.symbols.intern(
                origin_module_id="A", local_name="x", kind="Var", origin_ref=0
            ),
        ),
    ]
    for h in hypotheses:
        diagnostics(b, [z, replace(a, lir_stmts=[h])], "E_HYPOTHESIS_LEAKAGE")


def test_native_include_raw_sites_and_reader_checks(tmp_path: Path) -> None:
    b = Book(tmp_path)
    (tmp_path / "part.mm").write_bytes(b"a $a T $.\r\n")
    u = b.add("book", "$c T $. $[ part.mm $] $[ part.mm $]\r\np $p T $= a $.")
    plan, _ = capture(backend(), tmp_path, tmp_path / "book.mm", audit=False)
    for flag in (True, False):
        r = native(plan, compressed=flag)
        assert r.artifact() == b.compare([u], flag).artifact()
        labels = [s for s in r.sites() if s.assertion != NONE]
        assert [(s.origin, s.source_line) for s in labels] == [(1, 1), (0, 2)]
        for s in labels:
            assert plan.contents[s.origin][s.start : s.end].startswith(
                r.name(s.assertion).encode()
            )
        b.verify(r)
        for data in (r.data[:12], r.data[:-1], bytes(r.data) + b"x"):
            with pytest.raises(ValueError):
                Result(data)
        broken = bytearray(r.data)
        pack_into("<I", broken, r._calls + 8, 2**32 - 1)
        with pytest.raises(ValueError, match="invalid edge range"):
            list(Result(bytes(broken)).graph())


@pytest.mark.skipif(not hasattr(os, "memfd_create"), reason="Linux memfd")
def test_worker_mapping_and_new_proof_pin(tmp_path: Path) -> None:
    b = Book(tmp_path)
    u = b.add("Q", "$c T $. a $a T $. p $p T $= a $.")
    r = b.compare([u])
    path = b.verify(r)
    key = b"Q-v1"
    with publish(r, binding=key) as h:
        with pytest.raises(ValueError, match="mismatch"), attach(h, binding=b"Q-v2"):
            pytest.fail("stale binding")
        child = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import sys
from benchmarks.project033.mm_frontend.link import Handle,attach
with attach(Handle(int(sys.argv[1]),sys.argv[2]),binding=b"Q-v1") as result:
    assert list(result.graph()) == [(2,(1,))]
    print(result.digest())
""",
                str(h.fd),
                h.digest,
            ],
            pass_fds=[h.fd],
            capture_output=True,
            text=True,
            check=True,
        )
        assert child.stdout.strip() == r.digest()
    plan, _ = capture(backend(), tmp_path, path, audit=False)
    with closing(Store()) as store, attach_unit(
        store.publish(plan, expected=0).handle
    ) as view:
        old = sha256((tmp_path / "Q.mm").read_bytes()).hexdigest()
        with pytest.raises(ValueError, match="digest"):
            view.sessions(old)
        s = view.sessions(r.digest()).open("p", authoring=False)
        attempt = s.start_attempt()
        assert attempt.check().status == "accepted_locally"
        attempt.rollback()


def test_builder_frames_and_export_audit(tmp_path: Path) -> None:
    b = Book(tmp_path)
    mm = MMBuilderV2(
        interner=b.symbols,
        origin_table=b.origins,
        names=NameResolver(),
        unit_id="U",
        origin_module_id="U",
    )
    t = mm.sym.const("T")
    x, y = (mm.sym.var(k) for k in "xy")
    fy, h, fx = (mm.sym.label(k) for k in ("fy", "p.1", "fx"))
    mm.f(fx, tc=t, var=x)
    with mm.block():
        mm.e(h, tc=t, expr=[x])
        mm.f(fy, tc=t, var=y)
        mm.d(x, y)
        a = mm.a(mm.sym.label("a"), tc=t, expr=[y])
        p = mm.p(mm.sym.label("p"), tc=t, expr=[y], proof=[fx, h, fy, a])
        mm.export(p)
    u = mm.finish()
    frame = "$c T $. $v x y $. fx $f T x $. p.1 $e T x $. fy $f T y $. $d x y $. "
    for flag in (False, True):
        text = b.verify(b.compare([u], flag)).read_text()
        approved = frame + "a $a T y $."
        expected = frame + "p $a T y $."
        audit_release(text, approved, expected_exports=expected)
        with pytest.raises(AuditError):
            audit_release(
                text, approved, expected_exports=expected.replace("$d x y $.", "")
            )


def test_resolved_nonstandard_foundation_ambient_dv(tmp_path: Path) -> None:
    b = Book(tmp_path)
    f = b.add(
        "F", "$c T $. $v x y $. fx $f T x $. fy $f T y $. a $a T x y $.", "foundation"
    )
    u = b.add("U", "p $p T x y $= fx fy a $.")
    dv = lir.DisjointVar(8, 0, [b.deps["F"][v] for v in "xy"])
    foundation = replace(f, lir_stmts=[*f.lir_stmts[:-1], dv, f.lir_stmts[-1]])
    b.verify(b.compare([u, foundation], True))


def test_unicode_comment_bytes_and_physical_lines(tmp_path: Path) -> None:
    b = Book(tmp_path)
    u = b.add("U", "$c T $. a $a T $. p $p T $= a $.")
    comment = "你好\r\nline 2\nline 3"
    u = replace(u, lir_stmts=[lir.Comment(0, 0, comment), *u.lir_stmts])
    r = b.compare([u])
    assert comment.encode() in r.artifact()
    for s in r.sites():
        if s.assertion != NONE:
            assert (
                r.artifact()
                .split(b"\n")[s.line - 1]
                .startswith(r.name(s.assertion).encode() + b" ")
            )


def test_all_four_unit_visibility_graphs(tmp_path: Path) -> None:
    """Exhaust the 12 possible directed edges without changing execution."""
    b = Book(tmp_path)
    f = b.add("F", "$c T $. ax $a T $.", "foundation")
    ax = b.deps["F"]["ax"]
    us = [b.add(f"U{i}", f"p{i} $p T $= ( ax ) A $.") for i in range(4)]
    edges = list(permutations(range(4), 2))
    dags = 0
    for mask in range(1 << len(edges)):
        tables = [[ax] for _ in us]
        for bit, (consumer, owner) in enumerate(edges):
            if mask & (1 << bit):
                tables[consumer].append(us[owner].exports[0])
        batch = []
        for u, table in zip(us, tables, strict=True):
            stmt = u.lir_stmts[0]
            assert isinstance(stmt, lir.Theorem)
            batch.append(
                replace(
                    u,
                    lir_stmts=[
                        replace(stmt, compressed=lir.CompressedProof(table, "A"))
                    ],
                )
            )
        batch.append(f)
        try:
            plan = prepare(batch, b.origins, b.symbols, 1)
        except LinkerDiagError as exc:
            assert exc.diag.error_code == "E_DEPENDENCY_CYCLE"
            with pytest.raises(LinkerDiagError) as caught:
                link(batch, b.origins, b.symbols)
            assert exc.diag.to_json() == caught.value.diag.to_json()
        else:
            dags += 1
            result = link(batch, b.origins, b.symbols)
            assert [batch[i] for i in result.order] == plan.units
            assert dict(result.graph()) == {u.exports[0]: (ax,) for u in us}
    assert dags == 543
