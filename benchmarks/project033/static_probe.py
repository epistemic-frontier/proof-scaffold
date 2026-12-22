"""Exercise the native static gate with a comment edit and a distant deletion."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

_BASE = "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767"
_BEFORE = "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668"
_AFTER = "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002"


def observe(entry: Path, version: str) -> int:
    from skfd.cli import main
    from skfd.interop import style

    validate = style._valid_encoding
    calls: list[str] = []
    bindings: list[str] = []

    def record(code: str) -> bool:
        calls.append(sys._getframe(1).f_locals["label"])
        return validate(code)

    options = (
        ["--review-cache", "cache", "--review-cache-stats"] if version == "r9" else []
    )
    with ExitStack() as stack:
        stack.enter_context(patch.object(style, "_valid_encoding", record))
        if version == "r9":
            from skfd.interop.static_blocks import StaticBlocks

            original = StaticBlocks.references

            def record_names(owner: StaticBlocks, names: list[str]) -> None:
                bindings.append(sys._getframe(1).f_locals["label"])
                original(owner, names)

            stack.enter_context(patch.object(StaticBlocks, "references", record_names))
        status = main(["lint", "--review", "--json", *options, str(entry)])
    print(json.dumps([calls, bindings]), file=sys.stderr)
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--r8-python", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--observe", choices=["r8", "r9"])
    args = parser.parse_args()
    if args.observe:
        return observe(args.database, args.observe)
    if not args.r8_python:
        parser.error("Specify the R8 reference interpreter")
    data = args.database.read_bytes()
    assert sha256(data).hexdigest() == (_BEFORE if args.after else _BASE)
    env = dict(os.environ, PYTHONHASHSEED="7")
    for key in ("PYTHONPATH", "SKFD_PATH"):
        env.pop(key, None)
    with tempfile.TemporaryDirectory() as folder:
        entry = Path(folder).resolve() / "set.mm"
        originals: dict[str, tuple[bytes, list[str]]] = {}

        def invoke(
            python: Path, version: str, status: int
        ) -> tuple[bytes, list[str], list[str], dict[str, int]]:
            proc = subprocess.run(
                [python, Path(__file__).resolve(), entry, "--observe", version],
                cwd=folder,
                env=env,
                capture_output=True,
            )
            assert proc.returncode == status, proc.stderr[:500]
            lines = proc.stderr.splitlines()
            assert len(lines) == 1 + int(version == "r9"), proc.stderr[:500]
            return (
                proc.stdout,
                *json.loads(lines[-1]),
                json.loads(lines[0]) if len(lines) == 2 else {},
            )

        def check(phase: str, *, error_line: int | None = None) -> None:
            status = int(error_line is not None)
            digest = sha256(entry.read_bytes()).hexdigest()
            if digest not in originals:
                ref, labels, _, _ = invoke(args.r8_python.absolute(), "r8", status)
                originals[digest] = (ref, labels)
            expected, all_labels = originals[digest]
            report, observed, bindings, stats = invoke(
                Path(sys.executable), "r9", status
            )
            assert report == expected, phase
            assert not stats["errors"]
            # All proofs in these files use compressed notation.
            assert len(all_labels) == (47673 if args.after else 48618)
            assert len(observed) == stats["static_proofs_checked"]
            assert len(all_labels) == len(observed) + stats["static_proofs_reused"]
            observed_set = set(observed)
            assert observed == [k for k in all_labels if k in observed_set]
            bound_set = set(bindings)
            assert bindings == [k for k in all_labels if k in bound_set]
            assert observed_set <= bound_set
            assert len(bindings) == len(observed) + stats["static_proofs_rebound"]
            if phase == "edit":
                assert sorted(observed) == [
                    "f1resfz0f1d",
                    "f1resrcmplf1d",
                    "f1resrcmplf1dlem",
                    "pthhashvtx",
                ], observed
            result = json.loads(report)
            assert result["ok"] == (not status)
            findings = None
            if error_line is not None:
                assert not result["review"]
                assert result["diagnostics"] == [
                    dict(
                        code="MM005",
                        path=str(entry),
                        line=error_line,
                        message="tgval uses unknown or inactive label 'df-topgen'",
                    )
                ]
                assert "tgval" in bindings and stats["static_guard_misses"] == 1
                assert not observed and len(bindings) < len(all_labels)
            else:
                assert not result["diagnostics"]
                findings = len(result["review"][0]["findings"])
                if phase in ("warm", "comment", "restore"):
                    assert not observed and not bindings, stats
                if phase == "comment":
                    assert stats["texts_scanned"] == 1 and not stats["calls_built"]
                    assert [
                        f["label"]
                        for f in result["review"][0]["findings"]
                        if f["code"] == "RV003"
                    ] == ["idi"]
            print(
                json.dumps(
                    dict(
                        phase=phase,
                        input_sha256=digest,
                        status=status,
                        normalized_stdout_sha256=sha256(
                            report.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
                        ).hexdigest(),
                        same_path_match=True,
                        review_count=len(result["review"]),
                        findings=findings,
                        diagnostics=[
                            (d["code"], d["line"], d["message"])
                            for d in result["diagnostics"]
                        ],
                        r8_checks=len(all_labels),
                        r9_checks=len(observed),
                        live_name_checks=len(bindings),
                        names_checked_at=bindings if len(bindings) < 1000 else None,
                        checked=observed if len(observed) < 1000 else None,
                        stats=stats,
                    )
                ),
                flush=True,
            )

        entry.write_bytes(data)
        check("initial")
        if args.after:
            assert sha256(args.after.read_bytes()).hexdigest() == _AFTER
            shutil.copyfile(args.after, entry)
            check("edit")
            return 0
        check("warm")
        marker = b"discouraged.) $)\n    idi $p"
        assert data.count(marker) == 1 and b"r9missing" not in data
        note = data.replace(marker, b"discouraged.) See ~ r9missing . $)\n    idi $p")
        entry.write_bytes(note)
        check("comment")
        definition = b"    df-topgen $a |- topGen = ( x e. _V |-> { y | y C_ U. ( x i^i ~P y ) } ) $.\n"
        assert note.count(definition) == 1
        deleted = note.replace(definition, b"")
        entry.write_bytes(deleted)
        check("delete", error_line=315605)
        # The same label at EOF is visible to a comment, but too late for this proof.
        entry.write_bytes(b"\n\n" + deleted + b"\n" + definition)
        check("late", error_line=315607)
        entry.write_bytes(data)
        check("restore")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
