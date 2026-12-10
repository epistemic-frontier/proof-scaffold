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


def test_replay_work_at_first_change_and_end_of_proof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030")
    )
    split = import_module("candidates").replay_work
    assert split(2562, 2560, 67) == (2, 65)
    assert split(64, 64, 1) == (0, 1)
    assert split(70, 64, 6) == (6, 0)  # trailing deletion, final stack check only
    with pytest.raises(ValueError):
        split(5, 6, 1)
    with pytest.raises(ValueError):
        split(7, 5, 1)
