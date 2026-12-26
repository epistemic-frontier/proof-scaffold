"""Exercise patch review against pinned first-parent merges in a local set.mm clone."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

MERGES = {
    4950: "c09e9955cddcbabe51b006f71540f94200104ff1",
    5436: "ae2cf96cbda80a9e65ac2390e8dfab9fadb74453",
    5542: "d61b62021b2f027b0c3381e5876420a75e8ecd62",
}
FILES = ("set.mm", "changes-set.txt")


def check(repo: Path, root: Path, pr: int) -> None:
    head = MERGES[pr]
    base = head + "^1"

    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(repo), *args])

    def patch(left: str, right: str) -> bytes:
        return git(
            "diff",
            "--no-ext-diff",
            "--no-renames",
            "--full-index",
            left,
            right,
            "--",
            *FILES,
        )

    def load(rev: str) -> None:
        for name in FILES:
            (root / name).write_bytes(git("show", rev + ":" + name))

    def review(
        raw: bytes | None, *args: str, gate: int = 0
    ) -> list[tuple[str, str, int]]:
        mode = (
            ["--review", "set.mm"]
            if raw is None
            else ["--review-patch", "-", "--fail-on-new"]
        )
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "skfd.cli",
                "--root",
                str(root),
                "lint",
                "--json",
                *mode,
                *args,
            ],
            input=raw,
            stdout=subprocess.PIPE,
            check=False,
        )
        data = json.loads(proc.stdout)
        assert not data["diagnostics"] and proc.returncode == gate, data["diagnostics"]
        (report,) = data["review"]
        assert not report["skipped"] and data["ok"] == (gate == 0)
        findings = report["findings"]
        if pr == 5542:
            assert len(findings) == 105
            assert all(
                f["code"] == "RV010" and not f["evidence"]["added"] for f in findings
            )
            assert sum(not f["evidence"]["body_changed"] for f in findings) == 90
        print(
            pr, mode, args, len(findings), "findings, exit", proc.returncode, flush=True
        )
        return [(f["code"], f["label"], f["line"]) for f in findings]

    diff = patch(base, head)
    load(head)
    if pr == 4950:
        usage = [x for n in range(22, 27) for x in ("--review-rule", f"RV{n:03d}")]
        full = review(None, *usage)
        assert len(full) == 9 and all(code == "RV022" for code, _, _ in full)
        assert not review(diff, "--patch-head", *usage)
        (restored,) = review(patch(head, base), *usage, gate=1)
        assert restored[:2] == ("RV026", "vtoclgft"), restored
        actual = review(diff, "--patch-head", gate=1)
        assert [(c, k) for c, k, _ in actual] == [
            ("RV004", "spcimgfi1OLD"),
            ("RV029", "spcimgftOLD"),
        ]
        load(base)
        assert review(diff, gate=1) == actual
    elif pr == 5436:
        assert not review(diff, "--patch-head")
    else:
        review(diff, "--patch-head", "--review-rule", "RV010", gate=1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clone", type=Path)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        for number in MERGES:
            check(options.clone, Path(temp), number)
