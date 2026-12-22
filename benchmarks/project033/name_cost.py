"""Compare membership maintenance to direct lookups on the same completed snapshot."""

from __future__ import annotations

import argparse
import json
import tempfile
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import process_time_ns
from unittest.mock import patch

from skfd.analysis import AnalysisCache, Snapshot, analyze
from skfd.lint import plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--runs", type=int, default=15)
    args = parser.parse_args()
    assert args.runs > 0
    rules = plan(select=["RV003"])
    requests: list[frozenset[str]] = []
    query = Snapshot.absent_names

    def observe(q: Snapshot, names: frozenset[str]) -> frozenset[str]:
        requests.append(names)
        return query(q, names)

    with tempfile.TemporaryDirectory() as folder:
        cache = AnalysisCache(Path(folder))
        q = analyze(args.database, requested=rules.requires, cache=cache)
        with patch.object(Snapshot, "absent_names", observe):
            rules.run(q)
        (names,) = requests
        direct: list[float] = []
        reused: list[float] = []
        reference = frozenset(t for t in names if not q.has_assertion(t))
        before = asdict(cache.stats)
        for i in range(args.runs):
            for cached in (bool(i % 2), not i % 2):
                start = process_time_ns()
                actual = (
                    q.absent_names(names)
                    if cached
                    else frozenset(t for t in names if not q.has_assertion(t))
                )
                elapsed = (process_time_ns() - start) / 1_000_000
                assert actual == reference
                (reused if cached else direct).append(round(elapsed, 4))
        assert before["targets_checked"] == cache.stats.targets_checked
        assert cache.stats.targets_reused == args.runs * len(names)
        assert not cache.stats.errors
        print(
            json.dumps(
                dict(
                    input_sha256=sha256(args.database.read_bytes()).hexdigest(),
                    names=len(names),
                    direct_cpu_ms=direct,
                    maintenance_cpu_ms=reused,
                    direct_median_ms=median(direct),
                    maintenance_median_ms=median(reused),
                )
            )
        )


if __name__ == "__main__":
    main()
