"""Ex post differences between two accepted single files. Never a reuse certificate."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path

from skfd.interop.mm import IncludeGraph, iter_statements


def records(path: Path, stream: Path) -> Iterator[tuple[str, str, int, bytes]]:
    # Compare labels only within this known edit pair. Include the conclusion in the contract.
    conclusion: list[str] = []
    label = ""
    with stream.open("rb") as f:
        for line in f:
            row = json.loads(line)
            kind = row[0]
            if kind == "D":
                _, number, label, op, conclusion, owner = row
                yield (
                    "declaration",
                    label,
                    number,
                    json.dumps([op, conclusion, owner]).encode(),
                )
                yield "formula", label, 0, json.dumps([op, conclusion]).encode()
                if owner is not None:
                    yield "label_owner", label, 0, owner.encode()
            elif kind == "C":
                yield "constant_owner", row[1], row[3], row[2].encode()
            elif row[1] != label:
                raise ValueError("Unordered local facts")
            elif kind == "N":
                yield "note", label, row[2], row[3].encode()
            elif kind == "F":
                yield (
                    "contract",
                    label,
                    0,
                    json.dumps([conclusion, row[2], row[3]]).encode(),
                )
                if row[4] is not None:
                    yield "earlier", label, 0, row[4].encode()
            elif kind == "P":
                yield "references", label, 0, json.dumps(row[2:4]).encode()
                yield "direct_calls", label, 0, json.dumps(row[4]).encode()
            else:
                raise ValueError(f"Unknown relation {kind}")
    # Stored reference lists intentionally omit the compressed body. Check that separately.
    for _, _, name, op, body in iter_statements(path, IncludeGraph(path.parent)):
        if op == "$p":
            yield (
                "proof_tokens",
                name,
                0,
                " ".join(body[body.index("$=") + 1 :]).encode(),
            )


def difference(corpus: Path, old: Path, new: Path) -> dict[str, object]:
    before: dict[tuple[str, str], tuple[int, bytes]] = {}
    totals: dict[str, Counter[str]] = defaultdict(Counter)
    changed: dict[str, list[str]] = defaultdict(list)
    offsets: dict[str, Counter[int]] = defaultdict(Counter)
    for kind, label, line, value in records(corpus / "before.mm", old):
        before[kind, label] = (line, sha256(value).digest())
        totals[kind]["before"] += 1
    for kind, label, line, value in records(corpus / "after.mm", new):
        prior = before.pop((kind, label), None)
        totals[kind]["after"] += 1
        if prior is None:
            result = "added"
        elif prior[1] != sha256(value).digest():
            result = "changed"
        elif prior[0] != line:
            result = "moved"
            offsets[kind][line - prior[0]] += 1
        else:
            result = "unchanged"
        totals[kind][result] += 1
        if result in ("added", "changed"):
            changed[kind].append(label)
    for kind, label in before:
        totals[kind]["removed"] += 1
        changed[kind].append(label)
    for counts in totals.values():
        common = counts["changed"] + counts["moved"] + counts["unchanged"]
        if (
            common + counts["removed"] != counts["before"]
            or common + counts["added"] != counts["after"]
        ):
            raise ValueError("Duplicate row")
    return dict(counts=totals, content_changes=changed, offsets=offsets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("corpus", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        paths = [Path(folder) / f"{key}.rows" for key in ("before", "after")]
        for rows in paths:
            with rows.open("wb") as out:
                subprocess.run(
                    [str(args.exe), str(args.corpus / (rows.stem + ".mm")), "--facts"],
                    stdout=out,
                    check=True,
                )
        print(json.dumps(difference(args.corpus.resolve(), *paths), sort_keys=True))
