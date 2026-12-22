"""Compare R7 and R8 syntax, name reads and findings on complete entries."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

if TYPE_CHECKING:
    from skfd.analysis import Snapshot, Words
    from skfd.analysis.descriptions import Markup

_BASE = "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767"
_BEFORE = "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668"
_AFTER = "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002"


def encode(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def syntax(words: Words) -> tuple[str, int | None, list[tuple[int, str]]]:
    """Reference implementation. Keep absolute lines and raw occurrences."""
    opening = None
    links = []
    for i, (line, word) in enumerate(words):
        if word.count("`") % 2:
            opening = line if opening is None else None
        if opening is None and word.startswith("~") and not word.startswith("~~"):
            links.append(
                (line, word[1:] or (words[i + 1][1] if i + 1 < len(words) else ""))
            )
    return words[0][1] if words else "", opening, links


def observe(entry: Path, version: str) -> None:
    from skfd.analysis import AnalysisCache, Snapshot, analyze
    from skfd.lint import plan

    rules = plan(select=["RV001", "RV002", "RV003"])
    cache = AnalysisCache(Path("cache")) if version == "r8" else None
    q = analyze(entry, requested=rules.requires, cache=cache)
    reads: list[str] = []
    scans = raw_reads = 0
    sampled: set[str] = set()
    readers: list[str] = []
    lookup = Snapshot.has_assertion
    description = Snapshot.description

    def record(query: Snapshot, name: str) -> bool:
        reads.append(name)
        return lookup(query, name)

    def raw(query: Snapshot, name: str) -> Words:
        nonlocal raw_reads
        raw_reads += 1
        return description(query, name)

    with ExitStack() as stack:
        stack.enter_context(patch.object(Snapshot, "has_assertion", record))
        stack.enter_context(patch.object(Snapshot, "description", raw))
        if cache:
            from skfd.analysis import descriptions as docs

            scan = docs.scan

            def trace(words: Words) -> Markup:
                nonlocal scans
                scans += 1
                if scans <= 10:
                    sampled.add(sha256(encode(words)).hexdigest())
                return scan(words)

            stack.enter_context(patch.object(docs, "scan", trace))
        report = rules.run(q)
    assert not report.skipped
    index = docs.markup(q) if cache else {}
    tokens, extracted = sha256(), sha256()
    targets: Counter[str] = Counter()
    distinct: set[str] = set()
    labels = count = 0
    for name, decl in q.declarations.items():
        if decl.kind not in ("$a", "$p"):
            continue
        labels += 1
        words = q.description(name)
        count += len(words)
        tokens.update(encode((name, decl.site.line, words)))
        origin = words[0][0] if words else 0
        digest = sha256(encode([(i - origin, t) for i, t in words])).hexdigest()
        distinct.add(digest)
        if scans <= 10 and digest in sampled:
            readers.append(name)
        first, opening, links = syntax(words)
        extracted.update(encode((name, first, opening, links)))
        if cache:
            start, row = index[name]
            assert first == row.first
            assert opening == (None if row.opening is None else start + row.opening)
            assert links == [(i + start, t) for i, t in row.links]
        if first in ("", "$j", "$t") or first.startswith(
            ("####", "#*#*", "=-=-", "-.-.")
        ):
            continue
        targets.update(
            t
            for _, t in links
            if not t.startswith("mm") and re.fullmatch(r"[A-Za-z0-9_.-]+", t)
        )
    resolved = {t: q.has_assertion(t) for t in sorted(targets)}
    if cache:
        assert cache.stats.texts_scanned == scans
        assert cache.stats.targets_checked == len(reads) == len(set(reads))
        assert cache.stats.targets_reused + len(reads) == len(targets)
        assert not cache.stats.frames_built and not cache.stats.calls_built
        assert not cache.stats.errors and raw_reads == 0
    else:
        assert Counter(reads) == targets and raw_reads == 3 * labels
    facts = {
        "assertions": labels,
        "words": count,
        "texts": len(distinct),
        "occurrences": targets.total(),
        "names": len(targets),
        "unresolved": [t for t, found in resolved.items() if not found],
        "raw": tokens.hexdigest(),
        "markup": extracted.hexdigest(),
        "membership": sha256(encode(resolved)).hexdigest(),
        "report": sha256(
            encode(report.to_dict()).replace(encode(q.entry), b'"set.mm"')
        ).hexdigest(),
        "findings": dict(Counter(f.code for f in report.findings)),
        "rv003": len([f for f in report.findings if f.code == "RV003"]),
    }
    print(
        json.dumps(
            dict(
                facts=facts,
                raw_reads=raw_reads,
                scans=scans,
                rescanned_at=sorted(readers) if scans <= 10 else None,
                lookups=len(reads),
                checked=sorted(reads) if len(reads) < 10 else None,
                stats=asdict(cache.stats) if cache else None,
            )
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--r7-python", type=Path)
    parser.add_argument("--observe", choices=["r7", "r8"])
    args = parser.parse_args()
    if args.observe:
        observe(args.database, args.observe)
        return
    if not args.r7_python:
        parser.error("Specify the R7 baseline interpreter")
    data = args.database.read_bytes()
    assert sha256(data).hexdigest() == (_BEFORE if args.after else _BASE)
    env = dict(os.environ, PYTHONHASHSEED="7")
    for key in ("PYTHONPATH", "SKFD_PATH"):
        env.pop(key, None)
    with tempfile.TemporaryDirectory() as folder:
        entry = Path(folder).resolve() / "set.mm"

        def check(
            phase: str,
            scans: int | None = None,
            names: list[str] | None = None,
            missed: int | None = None,
        ) -> None:
            result = {}
            for rev, python in (
                ("r7", args.r7_python.absolute()),
                ("r8", sys.executable),
            ):
                result[rev] = json.loads(
                    subprocess.check_output(
                        [python, Path(__file__).resolve(), entry, "--observe", rev],
                        env=env,
                        cwd=folder,
                    )
                )
            r7, r8 = result["r7"], result["r8"]
            assert r7["facts"] == r8["facts"], result
            if phase == "initial":
                assert r8["scans"] == r7["facts"]["texts"]
                assert r8["lookups"] == r7["facts"]["names"]
            if phase in ("comment", "edit"):
                expected = (
                    ["idi"]
                    if phase == "comment"
                    else ["f1resfz0f1d", "f1resrcmplf1dlem"]
                )
                assert r8["rescanned_at"] == expected, result
            assert scans is None or scans == r8["scans"], result
            assert names is None or names == r8["checked"], result
            assert missed is None or missed == r8["facts"]["rv003"], result
            print(
                json.dumps(
                    dict(
                        phase=phase,
                        input_sha256=sha256(entry.read_bytes()).hexdigest(),
                        r7_raw=r7["raw_reads"],
                        r7_lookups=r7["lookups"],
                        **r8,
                    )
                ),
                flush=True,
            )

        entry.write_bytes(data)
        check("initial")
        if args.after:
            assert sha256(args.after.read_bytes()).hexdigest() == _AFTER
            shutil.copyfile(args.after, entry)
            check("edit", 2, [], 0)
            return
        check("warm", 0, [], 0)
        marker = b"discouraged.) $)\n    idi $p"
        assert data.count(marker) == 1 and b"r8future" not in data
        edited = data.replace(
            marker, b"discouraged.) See ~r8future and ~ r8future . $)\n    idi $p"
        )
        entry.write_bytes(edited)
        check("comment", 1, ["r8future"], 2)
        # Use an existing description. Only the assertion domain changes.
        entry.write_bytes(
            edited + b"\n$( The constant ` T. ` is a wff. $) r8future $a wff T. $.\n"
        )
        check("add", 0, ["r8future"], 0)
        entry.write_bytes(edited)
        check("delete", 0, ["r8future"], 2)
        entry.write_bytes(b"\n\n" + edited)
        check("relocate", 0, [], 2)
        # Description-only stress control. Proofs referencing ax-13 are not verified.
        assert data.count(b"ax-13 $a ") == 1
        entry.write_bytes(data.replace(b"ax-13 $a ", b"r8alternative $a "))
        check("fanout", 0, ["ax-13"], 656)
        entry.write_bytes(data)
        check("restore", 0, ["ax-13"], 0)


if __name__ == "__main__":
    main()
