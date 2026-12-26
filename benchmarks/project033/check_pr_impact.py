"""Compare the #5542 delta and a reviewer's explicit bound with Metamath C.

Pass a local set.mm git checkout with the two commits and a Metamath C binary.
Only the database is read from the checkout. Neither revision is checked out.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

BASE = "dba07d786ac86dc8ca23d4d9f7da776140d3320a"
HEAD = "d61b62021b2f027b0c3381e5876420a75e8ecd62"
BOUND = "nmounbseqiALT=@nmounbseqi,-ax-cc,+ax-reg,+ax-ac2"


def trace(metamath: Path, source: Path, labels: set[str]) -> dict[str, set[str]]:
    assert all(re.fullmatch(r"[a-zA-Z0-9_.-]+", k) for k in labels)
    log = subprocess.check_output(
        [
            str(metamath),
            "set scroll continuous",
            "read " + source.name,
            *(f"show trace_back {k} /axioms /match ax-*" for k in sorted(labels)),
            "exit",
        ],
        cwd=source.parent,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=240,
    )
    assert "?" not in log, log[-1000:]
    out: dict[str, set[str]] = {}
    for block in log.split("MM> show trace_back ")[1:]:
        name = block.split()[0]
        members = block.split("statements):", 1)[1].split("MM>", 1)[0].split()
        assert name not in out and all(k.startswith("ax-") for k in members)
        out[name] = set(members)
    assert out.keys() == labels
    return out


def check(repo: Path, metamath: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        base, head = (Path(folder, name + ".mm") for name in ("base", "head"))
        for sha, path in ((BASE, base), (HEAD, head)):
            with path.open("wb") as dest:
                subprocess.run(
                    ["git", "-C", str(repo), "show", sha + ":set.mm"],
                    check=True,
                    stdout=dest,
                )
        data = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "skfd.cli",
                    "lint",
                    "--json",
                    "--review-base",
                    str(base),
                    "--review-axiom-bound",
                    BOUND,
                    str(head),
                ]
            )
        )
        (review,) = data["review"]
        assert data["ok"] and not review["skipped"]
        assert review["comparison"]["common_theorems"] == 48082
        assert len(review["comparison"]["changed_bodies"]) == 19
        delta = {
            f["label"]: f["evidence"]
            for f in review["findings"]
            if f["code"] == "RV010"
        }
        assert len(delta) == 105
        labels = set(delta) | {"nmounbseqi", "nmounbseqiALT"}
        old, new = trace(metamath, base, labels), trace(metamath, head, labels)
        for k, row in delta.items():
            assert row["removed"] == sorted(old[k] - new[k]), k
            assert row["added"] == sorted(new[k] - old[k]) == [], k
            assert set(row["removed_via"]) == set(row["removed"]), k
        counts = Counter(
            (r["body_changed"], tuple(r["removed"])) for r in delta.values()
        )
        assert counts == {
            (True, ("ax-reg",)): 5,
            (True, ("ax-inf2", "ax-reg")): 10,
            (False, ("ax-reg",)): 76,
            (False, ("ax-inf2", "ax-reg")): 14,
        }
        bound = review["axiom_bounds"]["nmounbseqiALT"]
        allowed = new["nmounbseqi"] - {"ax-cc"} | {"ax-reg", "ax-ac2"}
        assert set(bound["allowed"]) == allowed
        assert set(bound["actual"]) == new["nmounbseqiALT"] <= allowed
        assert not bound["excess"]
        print("105 reported deltas and the explicit bound agree with Metamath C.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run controls with assertions enabled")
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
