"""Replay the reviewed files and merge outputs, with no network or checkout.

The pre-merge object IDs are GitHub original_commit_id values from the
selected inline reviews. See the project033 README for the exact sources.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from skfd.analysis import ChangeLog, analyze
from skfd.lint import plan
from skfd.lint.model import Observation

# PR, reviewed revision, merge, file, rule, previously observed labels.
CASES = (
    (
        5392,
        "5a7c801cf8322f170acbbedc918d76ea91379e99",
        "b4ab23f6410cc3b34a665673b078e990bf58e8ac",
        "set.mm",
        "RV022",
        ("dfnul2", "dfnul3"),
    ),
    (
        5392,
        "5a7c801cf8322f170acbbedc918d76ea91379e99",
        "b4ab23f6410cc3b34a665673b078e990bf58e8ac",
        "iset.mm",
        "RV022",
        ("dfnul2", "dfnul3"),
    ),
    (
        5253,
        "4bb249a26e243e222df3bbd62e35eaf05bcb824d",
        "e4871f91bcf449f886157c097afb640b1a606f64",
        "set.mm",
        "RV022",
        ("axprlem1OLD",),
    ),
    (
        4711,
        "26986708bf2cd812079d106226e6039ee4f6fa84",
        "cd01848c803f11430169b05d7ed8752e45ff894a",
        "set.mm",
        "RV022",
        ("rabbida",),
    ),
    (
        4559,
        "7884aba02015f63a813e926834ecf0f249ccfbf2",
        "e885b9623b178fff0bd18f7b61abbbb40582d25a",
        "set.mm",
        "RV022",
        ("1sdom2ALT",),
    ),
    (
        4521,
        "5da33dde83c51759d66d16f71fd91dd8cfb4b943",
        "e12e02706d7fc1332155dacef18dc9dbbd058278",
        "set.mm",
        "RV023",
        ("exel",),
    ),
    (
        5011,
        "57eb39fb6b0e1418c3d9555b8c63d0568d490fa6",
        "55a82d35025878d406e3676ceec909468520ccbe",
        "set.mm",
        "RV025",
        ("trwf",),
    ),
    (
        5011,
        "8de728b9db9f139473ba9a09a0b1413b16b1b351",
        "55a82d35025878d406e3676ceec909468520ccbe",
        "set.mm",
        "RV024",
        ("trwf",),
    ),
)


def extract(repo: Path, rev: str, name: str, dest: Path) -> Path:
    spec = rev + ":" + name
    git = ["git", "-C", str(repo)]
    with dest.open("wb") as out:
        subprocess.run([*git, "show", spec], stdout=out, check=True)
    blob = subprocess.check_output([*git, "rev-parse", spec])
    assert blob == subprocess.check_output(
        [*git, "hash-object", "--no-filters", str(dest)]
    )
    return dest


def check(repo: Path, root: Path) -> None:
    for pr, before, after, name, code, labels in CASES:
        checks = plan(select=[code])
        for rev in (before, after):
            path = extract(repo, rev, name, root / name)
            result = checks.run(analyze(path, requested=checks.requires))
            path.unlink()
            assert not result.skipped
            found = Counter(
                f.related.label if code == "RV022" and f.related else f.label
                for f in result.findings
            )
            hits = {k: found[k] for k in labels}
            print(pr, name, rev[:8], code, hits, flush=True)
            assert all(n == int(rev == before) for n in hits.values()), hits

    # Only the table is needed for RV027. Supply a fixed, empty database.
    entry = root / "empty.mm"
    entry.write_text("")
    empty = analyze(entry, requested=set())
    table = "changes-set.txt"
    base = extract(
        repo, "2bb8073484f4742089b77031dc3afa63a91b27ca", table, root / "base.txt"
    )
    review = "db16c1eeac9e12d7b50ed9e2bdb2d4d0e4dae917"
    for rev in (review, "f31bdaab8a658a66868b96aa7fc40fa80b08eff4"):
        changed = extract(repo, rev, table, root / "head.txt")
        log = ChangeLog.compare(base, changed)
        result = plan(select=["RV027"], changes=log).run(empty, base=empty)
        assert not result.skipped
        groups = {}
        for issue in result.findings:
            assert isinstance(issue, Observation)
            targets = issue.evidence["targets"]
            assert isinstance(targets, list)
            groups[issue.label] = len(targets)
        print(5220, table, rev[:8], "RV027", groups, flush=True)
        assert groups == (
            {"rightpos": 7, "lltropt": 11, "nulssgt": 3, "nnsnod": 2}
            if rev == review
            else {}
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    with tempfile.TemporaryDirectory() as d:
        check(Path(sys.argv[1]).resolve(), Path(d))
