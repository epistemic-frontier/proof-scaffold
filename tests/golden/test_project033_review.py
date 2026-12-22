"""Project 033. A verified input can trigger every R3 advisory."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skfd.cli import main

# The same caller uses step twice. spare is listed in backup's table but
# never invoked. Moving the unmatched backtick must move the reported site.
_SOURCE = r"""$c |- ( ) -> /\ P A B D $.
$( #*#* Mathbox for Ada #*#* $)
$c K $.
$( Premise. $) prem $a |- ( P -> A ) $.
$( #*#* Mathbox for Bob #*#* $)
${ h $e |- ( P -> A ) $.
   $( Local law. $) law $a |- ( P -> ( ( A /\ B ) -> D ) ) $.
   $( Helper. $) step $p |- ( P -> ( ( A /\ B ) -> D ) ) $= h law $.
$}
${ j $e |- ( P -> ( ( A /\ B ) -> D ) ) $.
   k $e |- ( P -> ( ( A /\ B ) -> D ) ) $.
   $( Combine. $) pair $a |- D $.
$}
spare $a |- K $.
$( See ~ absent . Formula ` D $)
result $p |- D $= ( prem step pair ) ABABC $.
$( Second proof. $)
backup $p |- D $= ( result spare ) A $.
"""
_GOLDEN = Path(__file__).with_name("project033-review.json")


def test_review_r2_golden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SKFD_PATH", raising=False)
    entry = tmp_path / "review.mm"
    entry.write_bytes(_SOURCE.encode())
    expected = json.loads(_GOLDEN.read_text(encoding="utf-8"))
    (review,) = expected["review"]
    assert sorted(f["code"] for f in review["findings"]) == [
        f"RV{i:03d}" for i in range(1, 9)
    ]

    assert main(["lint", "--review-target", "backup", entry.name, "--json"]) == 0
    # Keep key order, array order, text, line numbers and all other bytes.
    output = capsys.readouterr().out.replace(
        json.dumps(str(entry.resolve())), json.dumps(entry.name)
    )
    assert output == json.dumps(expected) + "\n"
    for hits in (0, 2):
        assert (
            main(
                [
                    "lint",
                    "--review-cache",
                    "cache",
                    "--review-cache-stats",
                    "--review-target",
                    "backup",
                    entry.name,
                    "--json",
                ]
            )
            == 0
        )
        checked = capsys.readouterr()
        assert (
            checked.out.replace(
                json.dumps(str(entry.resolve())), json.dumps(entry.name)
            )
            == output
        )
        assert json.loads(checked.err)["hits"] == hits
    assert entry.read_bytes() == _SOURCE.encode()
    assert main(["verify", entry.name, "--level", "1"]) == 0
