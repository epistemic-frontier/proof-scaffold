from __future__ import annotations

from io import StringIO

import pytest

from skfd.core.lir import EssentialHyp, FloatingHyp, Theorem
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner, SymbolKey
from skfd.core.unit import ProofUnitIR
from skfd.linker.api import LinkerV1
from skfd.linker.emit.compressed import _index, compress
from skfd.verifier import mmverify


@pytest.mark.parametrize(
    ("n", "encoded"), [(1, "A"), (20, "T"), (21, "UA"), (120, "YT"), (121, "UUA")]
)
def test_index_boundaries(n: int, encoded: str) -> None:
    assert _index(n) == encoded


def test_nested_sharing_uses_emitted_frequency_and_stable_identity() -> None:
    # g(f(a)) occurs twice. f(a) is used only inside g, so only g needs Z.
    names = ["a", "f", "g", "join"]
    for ids in [(7, 3, 4, 1), (1, 5, 3, 8)]:
        a, f, g, join = ids
        by_id = dict(zip(ids, names, strict=True))

        def key(sid: int) -> SymbolKey:
            return "pkg", by_id[sid], "Label"

        table, encoded = compress(
            [a, f, g, a, f, g, join], [], {a: 0, f: 1, g: 1, join: 2}, key
        )
        assert [by_id[i] for i in table] == names
        assert encoded == "ABCZED"


def test_deep_proof_and_malformed_stacks() -> None:
    def key(i: int) -> SymbolKey:
        return "pkg", str(i), "Label"

    arity = {0: 0, 1: 1}
    assert compress([0] + [1] * 6000, [0], arity, key) == ([1], "A" + "B" * 6000)
    for proof in ([], [0, 0], [1], [42]):
        with pytest.raises(ValueError):
            compress(proof, [], arity, key)


def test_linker_preserves_interleaved_frame_and_maps() -> None:
    ot = OriginTable()
    symbols = SymbolInterner()
    tc = symbols.intern(
        origin_module_id="m", local_name="t", kind="Const", origin_ref=0
    )
    var = symbols.intern(origin_module_id="m", local_name="x", kind="Var", origin_ref=0)
    h, fx, th = [
        symbols.intern(
            origin_module_id="m", local_name=name, kind="Label", origin_ref=0
        )
        for name in ("h", "fx", "th")
    ]
    unit = ProofUnitIR(
        "m",
        0,
        "m",
        [
            EssentialHyp(1, 1, h, tc, []),
            FloatingHyp(2, 2, fx, tc, var),
            Theorem(3, 3, th, tc, [var], [fx]),
        ],
    )
    for compressed, body in [(False, "fx"), (True, "( ) B")]:
        result = LinkerV1.link(
            units=[unit], origin_table=ot, interner=symbols, compressed=compressed
        )
        assert f"th $p t x $= {body} $." in " ".join(result.mm_text.split())
        line = next(
            entry.line for entry in result.source_map.entries if entry.origin == 3
        )
        assert result.mm_text.splitlines()[line - 1].startswith("th $p")
        mmverify.MM().read(mmverify.toks(StringIO(result.mm_text)))
