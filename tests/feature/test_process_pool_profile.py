from __future__ import annotations

import hashlib
from importlib import import_module
from pathlib import Path

import pytest

from tests.feature.test_incremental_attempt import SOURCE


def test_spawn_matches_inline_in_both_submission_orders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Use the same module name as the standalone benchmark in child processes.
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030")
    )
    bench = import_module("process_pool")
    edit = import_module("candidates").Edit
    fixture = tmp_path / "base.mm"
    fixture.write_bytes(SOURCE.encode())
    digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
    candidates = [edit("valid", 0, 0, (), True), edit("broken", 6, 7, (), False)]
    inline = bench.profile(fixture, digest, "theorem", candidates, 0, batches=2)
    spawned = bench.profile(fixture, digest, "theorem", candidates, 2, batches=2)
    assert (
        inline["verdicts"]
        == spawned["verdicts"]
        == {"valid": "accepted_locally", "broken": "rejected"}
    )
    assert inline["receipt_sha256"] == spawned["receipt_sha256"]
    assert spawned["start_method"] == "spawn"
    assert len(spawned["batch_ms"]) == 2
