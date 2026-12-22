"""Compare set.mm contracts across local, reverted and root scope edits."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from skfd.analysis.cache import _Session

_INPUT = "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767"
_GROUP = b"$d c f g h k n t u v w x y z B $."
_CHANGED = b"$d c f g h k n t u v w x y z B A $."
_ROOT = b"wph $f wff ph $."
_SECOND = b"wps $f wff ps $."
_UNUSED = b" $v r5unusedph $. r5unusedwph $f wff r5unusedph $."


def observe(path: Path, directory: Path | None) -> None:
    from unittest.mock import patch

    from skfd.analysis import AnalysisCache, Fact, Site, analyze
    from skfd.analysis.source import Source
    from skfd.proof.slice import Contract, Formula, Hypothesis, Pair

    original = Contract.from_active
    declare = Source._declare
    projected: list[str] = []
    current = ""

    def track(
        source: Source, site: Site, op: str, body: list[str], decoder: _Session | None
    ) -> None:
        nonlocal current
        current = site.label
        declare(source, site, op, body, decoder)

    def count(
        hyps: tuple[Hypothesis, ...],
        expr: Formula,
        variables: frozenset[str],
        dv: frozenset[Pair],
        *,
        groups: Iterable[frozenset[str]] = (),
    ) -> Contract:
        projected.append(current)
        return original(hyps, expr, variables, dv, groups=groups)

    cache = AnalysisCache(directory) if directory else None
    with (
        patch.object(Contract, "from_active", staticmethod(count)),
        patch.object(Source, "_declare", track),
    ):
        q = analyze(path, requested={Fact.FRAMES}, cache=cache)
    for label, d in q.declarations.items():
        if d.kind not in ("$a", "$p"):
            continue
        frame = q.contract(label)
        # Preserve real hypothesis names and interleaving, not only RV004 keys.
        data = [
            d.site.line,
            label,
            d.kind,
            frame.conclusion,
            [(h.label, h.kind, h.formula) for h in frame.hypotheses],
            sorted(frame.disjoint),
        ]
        print(json.dumps(data, separators=(",", ":")))
    observed = len(projected)
    if cache:
        if observed != cache.stats.frames_built:
            raise SystemExit("Projection counter disagrees with Contract.from_active")
        stats = {**asdict(cache.stats), "observed": observed}
        print(json.dumps([stats, projected]), file=sys.stderr)
    elif observed != sum(d.kind in ("$a", "$p") for d in q.declarations.values()):
        raise SystemExit("The uncached reference did not project every assertion")


def collect(
    python: Path, path: Path, cache: Path | None
) -> tuple[list[bytes], dict[str, int], list[str]]:
    cmd = [str(python), str(Path(__file__).resolve()), str(path), "--observe"]
    if cache:
        cmd += ["--cache", str(cache)]
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("SKFD_PATH", None)
    env["PYTHONHASHSEED"] = "7"
    result = subprocess.run(cmd, capture_output=True, env=env, check=True)
    stats, projected = json.loads(result.stderr) if cache else ({}, [])
    return result.stdout.splitlines(), stats, projected


def check_replacement(before: Path, after: Path, baseline: Path) -> None:
    """Check the two complete #5436 inputs, ignoring lines only across edits."""
    fingerprints = (
        "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668",
        "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002",
    )
    with tempfile.TemporaryDirectory() as tmp:
        entry, cache = Path(tmp) / "set.mm", Path(tmp) / "cache"
        original: dict[str, bytes] = {}
        for path, digest in zip((before, after), fingerprints, strict=True):
            data = path.read_bytes()
            if sha256(data).hexdigest() != digest:
                raise SystemExit("Expected the pinned before and after #5436 inputs")
            entry.write_bytes(data)
            expected, _, _ = collect(baseline, entry, None)
            rows, stats, projected = collect(Path(sys.executable), entry, cache)
            if expected != rows or len(rows) != 50681:
                raise SystemExit("The #5436 named contracts differ from the reference")
            # The first field is the line number. The same-state comparison
            # above checks it, while the cross-edit comparison omits it.
            current = {json.loads(row)[1]: row.split(b",", 1)[1] for row in rows}
            if not original:
                original = current
                continue
            changed = [k for k, v in current.items() if original.get(k) != v]
            if projected != changed:
                raise SystemExit(f"Reprojected {projected} but changed {changed}")
            print(
                json.dumps(
                    {
                        "phase": "replacement",
                        "assertions": len(rows),
                        "changed_or_added": changed,
                        "removed": sorted(original.keys() - current.keys()),
                        "projected": projected,
                        "contracts_sha256": sha256(b"\n".join(rows)).hexdigest(),
                        "cache": stats,
                    }
                )
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--after", type=Path, help="Compare the pinned #5436 pair")
    parser.add_argument(
        "--r6-python",
        "--r5-python",
        "--r4-python",
        dest="baseline",
        type=Path,
        default=Path(sys.executable),
    )
    parser.add_argument("--observe", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--cache", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.observe:
        observe(args.database, args.cache)
        return
    if args.after:
        check_replacement(args.database, args.after, args.baseline)
        return
    data = args.database.read_bytes()
    if (
        sha256(data).hexdigest() != _INPUT
        or data.count(_GROUP) != 1
        or data.count(_ROOT) != 1
        or data.count(_SECOND) != 1
        or b"r5unused" in data
    ):
        parser.error("Use the pinned unmodified 4117c0ce set.mm")
    with tempfile.TemporaryDirectory() as tmp:
        src, cache = Path(tmp) / "set.mm", Path(tmp) / "cache"
        baseline: list[bytes] = []
        local: set[str] = set()
        # Exchange two adjacent root floats, preserving every source line.
        # This measures frame order. The proofs have not been re-encoded.
        swapped = data.replace(_SECOND, _ROOT).replace(_ROOT, _SECOND, 1)
        for phase, content in (
            ("before", data),
            ("edit", data.replace(_GROUP, _CHANGED)),
            ("undo", data),
            ("unused-root", data.replace(_ROOT, _ROOT + _UNUSED)),
            ("swap-root", swapped),
        ):
            src.write_bytes(content)
            if phase == "undo":
                expected = baseline
            else:
                expected, _, _ = collect(args.baseline, src, None)
            rows, stats, projected = collect(Path(sys.executable), src, cache)
            if rows != expected or len(rows) != 51708:
                raise SystemExit(f"{phase} differs from the uncached reference")
            if phase == "before":
                baseline = rows
            changed: list[str] = []
            for old, new in zip(baseline, rows, strict=True):
                if old == new:
                    continue
                left, right = json.loads(old), json.loads(new)
                if phase == "swap-root":
                    hyps = left[4]
                    if [h[0] for h in hyps[:2]] != ["wph", "wps"]:
                        raise SystemExit("Unexpected dependence on another float")
                    hyps[:2] = reversed(hyps[:2])
                    if left != right:
                        raise SystemExit("Root swap changed more than hypothesis order")
                    changed.append(right[1])
                    continue
                if left[:-1] != right[:-1] or not set(map(tuple, left[-1])) < set(
                    map(tuple, right[-1])
                ):
                    raise SystemExit(
                        "Unexpected change beyond strengthening disjointness"
                    )
                changed.append(right[1])
            if phase == "edit" and (
                len(changed) != 30
                or "cantnfs" not in changed
                or not stats["scope_misses"]
                or not stats["frames_reused"]
            ):
                raise SystemExit("Expected 30 strengthened contracts and partial reuse")
            if phase == "undo" and (
                changed or stats["block_misses"] or not stats["scope_misses"]
            ):
                raise SystemExit("Expected restoration despite all lexical hits")
            if phase == "unused-root" and (changed or not stats["block_hits"]):
                raise SystemExit("An unused root float must preserve every contract")
            if phase == "edit":
                local = set(changed)
            if phase == "swap-root" and len(changed) != 5144:
                raise SystemExit("Expected 5,144 contracts reading both floats")
            if "frame_checks" in stats:
                if stats["frames_reused"] + stats["observed"] != len(rows):
                    raise SystemExit("Frame accounting mismatch")
                if phase == "unused-root" and (
                    stats["observed"]
                    or stats["scope_misses"]
                    or stats["block_writes"] != 1
                    or stats["frame_checks"] > 100
                ):
                    raise SystemExit("Unused float propagated beyond the edited block")
                if phase in ("edit", "swap-root") and projected != changed:
                    raise SystemExit("Actual projections differ from changed labels")
                if phase == "undo" and not set(projected) <= local:
                    raise SystemExit("Undo projected unaffected contracts")
            print(
                json.dumps(
                    {
                        "phase": phase,
                        "assertions": len(rows),
                        "changed_count": len(changed),
                        "changed_sample": changed[:30],
                        "changed_labels_sha256": sha256(
                            "\n".join(changed).encode()
                        ).hexdigest(),
                        "projected_labels_sha256": sha256(
                            "\n".join(projected).encode()
                        ).hexdigest(),
                        "contracts_sha256": sha256(b"\n".join(rows)).hexdigest(),
                        "cache": stats,
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
