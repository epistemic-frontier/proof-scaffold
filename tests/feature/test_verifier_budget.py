from __future__ import annotations

import sys
from pathlib import Path

import pytest

from benchmarks.project030.verifier_budget import Budget, measure

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="Linux verifier budgets"
)


@pytest.mark.parametrize(
    ("script", "budget", "negative", "outcome"),
    [
        ("pass", Budget(2, 96 * 1024, 512 * 1024**2), False, "pass"),
        ("pass", Budget(2, 96 * 1024, 512 * 1024**2), True, "missing_rejection"),
        (
            "raise SystemExit('budget-invalid')",
            Budget(2, 96 * 1024, 512 * 1024**2),
            True,
            "missing_rejection",
        ),
        (
            "import time; time.sleep(10)",
            Budget(0.1, 96 * 1024, 512 * 1024**2),
            False,
            "time_limit",
        ),
        ("pass", Budget(2, 1, 512 * 1024**2), False, "rss_out_of_bounds"),
        (
            "bytearray(256 * 1024**2)",
            Budget(2, 96 * 1024, 128 * 1024**2),
            False,
            "verifier_failed",
        ),
    ],
)
def test_resource_outcomes(
    tmp_path: Path, script: str, budget: Budget, negative: bool, outcome: str
) -> None:
    result = measure(
        [sys.executable, "-c", script],
        tmp_path / "sample.mm",
        budget,
        expect_rejection=negative,
    )
    assert result["outcome"] == outcome


def test_wrong_workload_digest_is_refused(tmp_path: Path) -> None:
    from benchmarks.project030.verifier_budget import check_budgets

    source = tmp_path / "substitute.mm"
    source.write_text("$c t $.")
    with pytest.raises(ValueError, match="unexpected project-normal workload digest"):
        check_budgets(source, "0" * 64, source, source, Path(sys.executable))
