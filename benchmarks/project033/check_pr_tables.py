"""Replay set.mm annotations and changes-set.txt over 1,000 first-parent steps.

Use a local repository including REV~1000. Each JSON line describes one step.
Only set.mm and changes-set.txt participate. No network or working tree writes.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from skfd.analysis import ChangeLog, Snapshot, analyze
from skfd.lint import plan

REV = "633dcff125972c61cb066e9ffc226895db38858c"
CODES = ("RV022", "RV023", "RV024", "RV025", "RV027", "RV028", "RV029")
TABLE = "changes-set.txt"


@dataclass(frozen=True)
class Step:
    base: str
    head: str
    database: bool
    table: bool


def replay(chunk: tuple[Path, list[Step]]) -> list[str]:
    repo, steps = chunk
    lines = []
    requires = plan(select=CODES).requires
    with tempfile.TemporaryDirectory() as work:

        def extract(rev: str, name: str) -> Path:
            path = Path(work, rev + "-" + name)
            with path.open("wb") as dest:
                subprocess.run(
                    ["git", "-C", str(repo), "show", f"{rev}:{name}"],
                    check=True,
                    stdout=dest,
                )
            return path

        def snapshot(rev: str) -> Snapshot:
            path = extract(rev, "set.mm")
            facts = analyze(path, requested=requires)
            path.unlink()
            return facts

        prior = snapshot(steps[0].base)
        for step in steps:
            new = snapshot(step.head) if step.database else prior
            if step.table:
                old_table = extract(step.base, TABLE)
                table = extract(step.head, TABLE)
                log = ChangeLog.compare(old_table, table)
                old_table.unlink()
                table.unlink()
            else:
                # Identical table blobs cancel, including duplicate rows.
                log = ChangeLog("old-" + TABLE, "new-" + TABLE, ())
            findings = []
            if step.table or step.database:
                result = plan(select=CODES, changes=log).run(new, base=prior)
                assert not result.skipped, result.skipped
                findings = [asdict(f) for f in result.findings]
            # Always expose the two logical versions, even when a snapshot
            # was reused from an earlier revision with the same database.
            data = json.dumps(
                {
                    "merge": step.head,
                    "database_changed": step.database,
                    "table_changed": step.table,
                    "added": len(log.added),
                    "collective": len(log.groups),
                    "maps": sum(bool(r.new and not r.same) for r in log.added),
                    "findings": findings,
                },
                sort_keys=True,
            )
            if prior is new:
                data = data.replace(prior.entry, "unchanged-set.mm")
            else:
                data = data.replace(prior.entry, "old-set.mm").replace(
                    new.entry, "new-set.mm"
                )
            data = data.replace(log.base, "old-" + TABLE).replace(
                log.head, "new-" + TABLE
            )
            assert work not in data
            lines.append(data)
            prior = new
    return lines


def main(repo: Path, jobs: int) -> None:
    def revisions(*args: str) -> list[str]:
        return subprocess.check_output(
            ["git", "-C", str(repo), "rev-list", "--first-parent", *args],
            text=True,
        ).splitlines()

    chain = revisions("--max-count=1001", REV)
    assert len(chain) == 1001
    interval = f"{chain[-1]}..{REV}"
    db = set(revisions(interval, "--", "set.mm"))
    tables = set(revisions(interval, "--", TABLE))
    assert (len(db), len(tables), len(db & tables)) == (805, 236, 230)
    steps = [
        Step(a, b, b in db, b in tables)
        for a, b in zip(reversed(chain[1:]), reversed(chain[:-1]), strict=True)
    ]
    # Consecutive revisions share one parsed snapshot. Only chunk boundaries
    # repeat the analysis. The caller chooses parallelism to suit memory.
    chunks = [(repo, steps[i : i + 40]) for i in range(0, len(steps), 40)]
    with ProcessPoolExecutor(max_workers=jobs) as workers:
        for lines in workers.map(replay, chunks):
            print("\n".join(lines), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    main(Path(sys.argv[1]).resolve(), int(sys.argv[2]) if len(sys.argv) > 2 else 1)
