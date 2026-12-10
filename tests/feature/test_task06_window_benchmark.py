from importlib import import_module
from pathlib import Path

import pytest


def test_middle_window_tie_and_deletion_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030")
    )
    bench = import_module("task06_handoff")
    proof = ("x", "pm3.2i", "y", "pm3.2i")
    assert bench.edit_offset(proof, "suffix") == 3
    assert bench.edit_offset(proof, "middle") == 1
    data = b"A $p t $= x pm3.2i y pm3.2i $.\nB $p t $= x pm3.2i y pm3.2i $.\n"
    assert bench.deletion_control(data, "B", proof, 1) == data.replace(
        b"B $p t $= x pm3.2i", b"B $p t $= x "
    )
    with pytest.raises(ValueError, match="pinned normal proof"):
        bench.deletion_control(data, "B", proof[:-1], 1)
