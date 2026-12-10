from importlib import import_module
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("abc", "axc", (1, 1)),
        ("aaa", "aaaa", (3, 1)),
        ("abxc", "abc", (2, 1)),
        ("ab", "ab", (2, 0)),
        ("", "xyz", (0, 3)),
        ("abcde", "axcye", (1, 3)),
    ],
)
def test_trimmed_contiguous_patch_width(
    monkeypatch: pytest.MonkeyPatch, old: str, new: str, expected: tuple[int, int]
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030")
    )
    assert import_module("candidates").changed_span(tuple(old), tuple(new)) == expected
