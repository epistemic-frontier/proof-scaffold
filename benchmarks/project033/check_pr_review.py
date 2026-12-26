"""Independent, read-only control for RV009 on a standalone, verified database.

python benchmarks/project033/check_pr_review.py /path/to/set.mm /path/to/metamath
No includes. Never overwrite an input. Never publish a proposed rewrite.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from itertools import combinations
from pathlib import Path


def oracle(source: Path, dest: Path) -> Counter[tuple[int, tuple[str, ...]]]:
    """Explicit pair sets, independent of ProofScaffold's group-cover algorithm."""
    stack: list[set[tuple[str, str]]] = [set()]
    covered: Counter[tuple[int, tuple[str, ...]]] = Counter()
    comment = False
    group: list[str] | None = None
    start = 0
    buffer: list[str] = []
    with source.open(encoding="utf-8") as src:
        for number, line in enumerate(src, 1):
            if "$" not in line and group is None:
                buffer.append(line)
                continue
            keep = 0
            for token in re.finditer(r"\S+", line):
                word = token.group()
                if comment:
                    comment = word != "$)"
                    continue
                if word == "$(":
                    if group is not None:
                        raise ValueError(
                            "Embedded comment in $d is outside this control"
                        )
                    comment = True
                elif word == "$[":
                    raise ValueError("Use a linked standalone database")
                elif word == "${":
                    stack.append(set())
                elif word == "$}":
                    stack.pop()
                elif word == "$d":
                    assert group is None
                    group = []
                    start = number
                    buffer.append(line[keep : token.start()])
                    marker = len(buffer)
                    keep = token.start()
                elif group is not None:
                    if word != "$.":
                        group.append(word)
                        continue
                    end = token.end()
                    pairs = set(combinations(sorted(group), 2))
                    assert pairs
                    if all(any(p in scope for scope in stack) for p in pairs):
                        covered[start, tuple(group)] += 1
                        # Maintain physical line numbers. Never add a removed
                        # edge to the oracle's running set.
                        del buffer[marker:]
                        buffer.append(" " + "\n" * (number - start))
                    else:
                        stack[-1].update(pairs)
                        buffer.append(line[keep:end])
                    group = None
                    keep = end
            buffer.append(line[keep:])
    assert len(stack) == 1 and group is None and not comment
    with dest.open("w", encoding="utf-8") as out:
        out.writelines(buffer)
    return covered


def lint(path: Path) -> Counter[tuple[int, tuple[str, ...]]]:
    command = [
        sys.executable,
        "-m",
        "skfd.cli",
        "lint",
        "--review-rule",
        "RV009",
        "--json",
        str(path),
    ]
    result = json.loads(subprocess.check_output(command))
    (review,) = result["review"]
    assert result["ok"] and not review["skipped"]
    return Counter(
        (f["line"], tuple(f["evidence"]["variables"]))
        for f in review["findings"]
        if f["code"] == "RV009"
    )


def check(source: Path, metamath: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "candidate.mm"
        found = lint(source)
        expected = oracle(source, candidate)
        assert expected == found, (expected - found, found - expected)
        assert not lint(candidate)
        for path in (source, candidate):
            if path == source:
                (Path(tmp) / "initial.mm").write_bytes(source.read_bytes())
            name = "initial.mm" if path == source else candidate.name
            log = subprocess.check_output(
                [
                    str(metamath),
                    "set scroll continuous",
                    "read " + name,
                    "verify proof *",
                    "exit",
                ],
                text=True,
                cwd=tmp,
                stderr=subprocess.STDOUT,
                timeout=240,
            )
            assert (
                "All proofs in the database were verified" in log and "?" not in log
            ), log[-1200:]
            proof_count = re.search(r"and (\d+) are \$p", log)
            assert proof_count
            print(source.name, name, proof_count[1], "proofs passed", flush=True)
        print(
            source.name,
            found.total(),
            "covered groups. Exact agreement. Zero remaining.",
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run controls with assertions enabled")
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
