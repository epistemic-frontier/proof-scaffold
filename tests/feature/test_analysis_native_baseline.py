"""The R18 audit transport must preserve the public Python query semantics."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.project033.native.bulk import restore
from benchmarks.project033.native.delta import difference
from benchmarks.project033.native.facts import rows
from skfd.analysis import Snapshot, analyze
from skfd.lint import plan
from tests.golden.test_project033_review import _SOURCE


def audit(facts: Snapshot) -> bytes:
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows(facts))


def test_audit_transfer_preserves_queries_and_all_rules(tmp_path: Path) -> None:
    entry = tmp_path / "local.mm"
    entry.write_text(_SOURCE)
    original = analyze(entry)
    payload = audit(original)
    copy = restore(str(entry), payload)
    assert payload == audit(copy)
    assert copy.references("backup").labels == ("result", "spare")
    assert not copy.callers("spare")
    assert copy.direct_calls("result")["step"] == 2
    assert copy.closure("backup") == original.closure("backup")
    for targets in ((), ("backup",), ("step", "result"), ("not-local",)):
        selection = plan(targets=targets)
        report = selection.run(copy)
        assert report.to_dict() == selection.run(original).to_dict()
        if targets == ("backup",):
            assert {f.code for f in report.findings} == {
                f"RV{i:03d}" for i in range(1, 9)
            }


def test_audit_rejects_unknown_rows_or_incomplete_relations(tmp_path: Path) -> None:
    entry = tmp_path / "local.mm"
    entry.write_text("a $a T $. t $p T $= ( a ) B $.")
    with pytest.raises(ValueError, match="Need all local facts"):
        audit(analyze(entry))
    with pytest.raises(ValueError, match="Unknown audit row"):
        restore(str(entry), b'["unknown"]\n')


def test_position_owner_and_body_are_independent(tmp_path: Path) -> None:
    for key, header in (
        ("before", ""),
        ("after", "\n$( #*#* Mathbox for Ada #*#* $)\n"),
    ):
        entry = tmp_path / f"{key}.mm"
        entry.write_text(f"a $a T $.\n{header}$( Note. $) t $p T $= a $.")
        (tmp_path / key).write_bytes(audit(analyze(entry)))
    change = difference(tmp_path, tmp_path / "before", tmp_path / "after")
    assert change["content_changes"] == {"declaration": ["t"], "label_owner": ["t"]}
    assert change["offsets"] == {"note": {2: 1}}
