"""Check a single call replacement, undo, or the complete set.mm #5436 change."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from skfd.analysis.cache import _Session
    from skfd.analysis.snapshot import Snapshot

_BASE = "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767"
_BEFORE = "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668"
_AFTER = "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002"
_OLD = b"( wl-dfclel.basic ) ACDF $."
_NEW = b"( dfclel ) ACDF $."
_CALLER = "wl-dfclel.just"


class Result(TypedDict):
    rows: dict[str, str]
    facts: dict[str, str]
    counts: dict[str, int]
    observed: int
    projected: list[str]
    cache: dict[str, int]


def encode(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


def digest(q: Snapshot, edited: bool, replacement: bool) -> Result:
    from skfd.analysis import callers_for
    from skfd.lint import plan

    assert not q.unavailable
    named, direct, reverse, sites = (sha256() for _ in range(4))
    rows: dict[str, str] = {}
    edges = occurrences = 0
    # Compare every cached posting against the dense public query. Restrict
    # each batch here to labels actually indexed on the page.
    sparse: dict[str, dict[str, int]] = {}
    for page in getattr(q, "_postings", ()):
        page.collect({k: sparse.setdefault(k, {}) for k in page.names}, q._calls)
    for label, d in q.declarations.items():
        here = q.owner(label)
        sites.update(
            encode(
                [
                    label,
                    d.kind,
                    d.site.line,
                    d.formula,
                    (here.owner, here.site.line) if here else None,
                ]
            )
        )
        if d.kind == "$e":
            continue
        incoming = tuple(q.callers(label).items())
        if sparse and tuple(sparse.get(label, {}).items()) != incoming:
            raise AssertionError(f"Incorrect sparse transpose at {label}")
        reverse.update(encode([label, incoming]))
        if d.kind != "$p":
            continue
        prev = q.earlier(label)
        refs = q.references(label)
        named.update(
            encode(
                [
                    label,
                    (prev.label, prev.line) if prev else None,
                    refs.compressed,
                    refs.labels,
                ]
            )
        )
        row = tuple(q.direct_calls(label).items())
        edges += len(row)
        occurrences += sum(count for _, count in row)
        data = encode([label, row])
        direct.update(data)
        rows[label] = sha256(data).hexdigest()
    keys = (
        ["f1resrcmplf1dlem", "f1resfz0f1d"]
        if replacement
        else ["wl-dfclel.basic", "dfclel", _CALLER, "wl-dfclel"]
    )
    partial = callers_for(q, keys)
    counts = {k: len(partial[k]) for k in keys}
    for k in keys:
        assert tuple(partial[k].items()) == tuple(q.callers(k).items())
    reached = q.closure(keys[-1])
    if not replacement:
        prev = q.earlier(keys[0])
        assert prev and prev.label == keys[1]
        assert q.direct_calls(_CALLER) == {keys[int(edited)]: 1}
        assert counts[keys[0]] == 1 - int(edited)
        assert counts[keys[1]] == 38 + int(edited)
        assert _CALLER in reached and (keys[0] in reached) != edited
    counts.update(
        edges=edges, invocations=occurrences, closure=len(reached), theorems=len(rows)
    )
    report = plan().run(q)
    normalized = encode(report.to_dict()).replace(encode(q.entry), b'"set.mm"')
    facts = {
        "direct": direct.hexdigest(),
        "reverse": reverse.hexdigest(),
        "declarations_and_owners": sites.hexdigest(),
        "references_and_matches": named.hexdigest(),
        "closure": sha256(encode(sorted(reached))).hexdigest(),
        "report": sha256(normalized).hexdigest(),
    }
    return Result(
        rows=rows, facts=facts, counts=counts, observed=0, projected=[], cache={}
    )


def observe(
    path: Path, directory: Path | None, edited: bool, replacement: bool
) -> None:
    from unittest.mock import patch

    from skfd.analysis import AnalysisCache, Site, analyze
    from skfd.analysis.cache import _Session
    from skfd.analysis.source import Source

    original = _Session.counts
    declare = Source._declare
    projected: list[str] = []
    label = ""

    def track(
        source: Source, site: Site, op: str, body: list[str], decoder: _Session | None
    ) -> None:
        nonlocal label
        label = site.label
        declare(source, site, op, body, decoder)

    def count(
        session: _Session, slots: Sequence[str | None], parts: Sequence[str]
    ) -> dict[str, int]:
        projected.append(label)
        return original(session, slots, parts)

    cache = AnalysisCache(directory) if directory else None
    with patch.object(_Session, "counts", count), patch.object(
        Source, "_declare", track
    ):
        q = analyze(path, cache=cache)
    if cache and not q._postings:
        raise AssertionError("Expected an indexed graph")
    result = digest(q, edited, replacement)
    if cache:
        result["cache"] = asdict(cache.stats)
        observed = len(projected)
        result["observed"] = observed
        result["projected"] = projected
        if (
            observed != cache.stats.calls_built
            or observed + cache.stats.calls_reused != len(result["rows"])
        ):
            raise AssertionError("Slot requests disagree with call row counters")
    print(json.dumps(result))


def collect(
    python: Path, path: Path, cache: Path | None, phase: str, replacement: bool
) -> Result:
    cmd = [str(python), str(Path(__file__).resolve()), str(path), "--observe"]
    if cache:
        cmd.extend(["--cache", str(cache)])
    if phase == "edit":
        cmd.append("--edited")
    if replacement:
        cmd.append("--replacement")
    env = dict(os.environ, PYTHONHASHSEED="7")
    env.pop("SKFD_PATH", None)
    env.pop("PYTHONPATH", None)
    data: Result = json.loads(subprocess.check_output(cmd, env=env))
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--r6-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--observe", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--edited", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--replacement", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--cache", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.observe:
        observe(args.database, args.cache, args.edited, args.replacement)
        return
    before = args.database.read_bytes()
    if args.after:
        after = args.after.read_bytes()
        if (sha256(before).hexdigest(), sha256(after).hexdigest()) != (_BEFORE, _AFTER):
            parser.error("Expected the pinned #5436 inputs")
    else:
        if sha256(before).hexdigest() != _BASE or before.count(_OLD) != 1:
            parser.error("Expected 4117c0ce")
        after = before.replace(_OLD, _NEW)
    previous: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        entry = Path(tmp) / "set.mm"
        reference: dict[bool, Result] = {}
        phases = (
            ["before", "edit"] if args.after else ["before", "warm", "edit", "undo"]
        )
        for phase in phases:
            edited = phase == "edit"
            entry.write_bytes(after if edited else before)
            if edited not in reference:
                reference[edited] = collect(
                    args.r6_python, entry, None, phase, bool(args.after)
                )
            expected = reference[edited]
            current = collect(
                Path(sys.executable),
                entry,
                Path(tmp) / "cache",
                phase,
                bool(args.after),
            )
            for relation in ("rows", "facts", "counts"):
                if current[relation] != expected[relation]:
                    raise AssertionError(
                        f"{phase}: {relation} differs from uncached reference"
                    )
            rows = current["rows"]
            changes = (
                [k for k, v in rows.items() if previous.get(k) != v] if previous else []
            )
            if current["projected"] != (changes if previous else list(rows)):
                raise AssertionError(
                    f"{phase}: slot requests differ from changed callers"
                )
            if not args.after and phase != "before":
                if changes != ([] if phase == "warm" else [_CALLER]):
                    raise AssertionError(f"{phase}: unexpected changed rows")
                if current["observed"] != len(changes) or current["cache"][
                    "graph_built"
                ] != len(changes):
                    raise AssertionError(f"{phase}: excessive reconstruction")
            print(
                json.dumps(
                    {
                        "phase": phase,
                        "input_sha256": sha256(entry.read_bytes()).hexdigest(),
                        "verified_against_fresh": True,
                        "changed_or_added": changes,
                        "removed": sorted(previous.keys() - rows.keys()),
                        "recomputed": current["projected"] if previous else "all",
                        **{
                            k: v
                            for k, v in current.items()
                            if k not in ("rows", "projected")
                        },
                    }
                ),
                flush=True,
            )
            previous = rows


if __name__ == "__main__":
    main()
