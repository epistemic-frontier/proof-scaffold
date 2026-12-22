"""Compare set.mm contracts across local, reverted and root scope edits."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

_INPUT = "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767"
_GROUP = b"$d c f g h k n t u v w x y z B $."
_CHANGED = b"$d c f g h k n t u v w x y z B A $."
_ROOT = b"wph $f wff ph $."
_UNUSED = b" $v r5unusedph $. r5unusedwph $f wff r5unusedph $."


def observe(path: Path, directory: Path | None) -> None:
    from skfd.analysis import AnalysisCache, Fact, analyze

    cache = AnalysisCache(directory) if directory else None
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
    if cache:
        print(json.dumps(asdict(cache.stats)), file=sys.stderr)


def collect(
    python: Path, path: Path, cache: Path | None
) -> tuple[list[bytes], dict[str, int]]:
    cmd = [str(python), str(Path(__file__).resolve()), str(path), "--observe"]
    if cache:
        cmd += ["--cache", str(cache)]
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("SKFD_PATH", None)
    env["PYTHONHASHSEED"] = "7"
    result = subprocess.run(cmd, capture_output=True, env=env, check=True)
    return result.stdout.splitlines(), json.loads(result.stderr) if cache else {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--r4-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--observe", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--cache", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.observe:
        observe(args.database, args.cache)
        return
    data = args.database.read_bytes()
    if (
        sha256(data).hexdigest() != _INPUT
        or data.count(_GROUP) != 1
        or data.count(_ROOT) != 1
        or b"r5unused" in data
    ):
        parser.error("Use the pinned unmodified 4117c0ce set.mm")
    with tempfile.TemporaryDirectory() as tmp:
        src, cache = Path(tmp) / "set.mm", Path(tmp) / "cache"
        baseline: list[bytes] = []
        for phase, content in (
            ("before", data),
            ("edit", data.replace(_GROUP, _CHANGED)),
            ("undo", data),
            ("unused-root", data.replace(_ROOT, _ROOT + _UNUSED)),
        ):
            src.write_bytes(content)
            if phase == "undo":
                expected = baseline
            else:
                expected, _ = collect(args.r4_python, src, None)
            rows, stats = collect(Path(sys.executable), src, cache)
            if rows != expected or len(rows) != 51708:
                raise SystemExit(f"{phase} differs from the uncached reference")
            if phase == "before":
                baseline = rows
            changed: list[str] = []
            for old, new in zip(baseline, rows, strict=True):
                if old == new:
                    continue
                left, right = json.loads(old), json.loads(new)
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
            print(
                json.dumps(
                    {
                        "phase": phase,
                        "assertions": len(rows),
                        "changed": changed,
                        "contracts_sha256": sha256(b"\n".join(rows)).hexdigest(),
                        "cache": stats,
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
