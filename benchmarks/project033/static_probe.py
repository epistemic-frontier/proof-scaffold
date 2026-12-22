"""Observe encoding and ordered reference checks on pinned whole-database edits."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

_BASE = "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767"
_BEFORE = "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668"
_AFTER = "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002"
_DECLARATIONS = {
    "df-topgen": b"    df-topgen $a |- topGen = ( x e. _V |-> { y | y C_ U. ( x i^i ~P y ) } ) $.\n",
    "ax-1": b"  ax-1 $a |- ( ph -> ( ps -> ph ) ) $.\n",
    "wi": b"  wi $a wff ( ph -> ps ) $.\n",
    "wcel": b"    wcel $a wff A e. B $.\n",
}
_COUNTS = {"df-topgen": 1, "ax-1": 165, "wi": 11651, "wcel": 36588}


def observe(entry: Path, version: str) -> int:
    from skfd.cli import main
    from skfd.interop import style

    decoded = 0
    columns: set[str] = set()
    validate = style._valid_encoding
    calls: list[str] = []
    bindings: list[str] = []
    readers: dict[str, list[str]] = {name: [] for name in _DECLARATIONS}

    def record(code: str) -> bool:
        frame = sys._getframe(1).f_locals
        label = frame["label"]
        calls.append(label)
        # Collect the independent reference relation from the original
        # checker's cold pass, before either edition can skip any headers.
        if version != "r16":
            header = frame["refs"][1 : frame["end"]]
            for name in readers:
                if name in header:
                    readers[name].append(label)
        return validate(code)

    args = ["lint", "--review", "--json"]
    with ExitStack() as stack:
        stack.enter_context(patch.object(style, "_valid_encoding", record))
        if version != "r8":
            from skfd.interop.static_blocks import StaticBlocks

            original = StaticBlocks.references

            def record_names(owner: StaticBlocks, names: list[str]) -> None:
                bindings.append(sys._getframe(1).f_locals["label"])
                original(owner, names)

            stack.enter_context(patch.object(StaticBlocks, "references", record_names))
            args.extend(["--review-cache", "cache-" + version, "--review-cache-stats"])
        if version == "r10":
            from skfd.analysis.blocks import Event
            from skfd.analysis.cache import _Session
            from skfd.interop.static_blocks import _Readers

            prepare = StaticBlocks._prepare

            def count(
                owner: StaticBlocks,
                db: _Session,
                events: Sequence[Event],
                local: set[str],
                clean: bool,
                suspect: set[str] | None,
            ) -> _Readers:
                nonlocal decoded
                hits = db.stats.static_reader_hits
                result = prepare(owner, db, events, local, clean, suspect)
                if db.stats.static_reader_hits > hits:
                    assert result.positions is not None
                    decoded += sum(map(len, result.positions.values()))
                return result

            stack.enter_context(patch.object(StaticBlocks, "_prepare", count))
        if version == "r16":
            from skfd.interop.static_index import ReaderIndex

            get = ReaderIndex._column

            def column(
                owner: ReaderIndex,
                segment: str,
                name: str,
                *,
                packed: bool = True,
                first: int = 0,
            ) -> tuple[int, ...] | None:
                columns.add(name)
                return get(owner, segment, name, packed=packed, first=first)

            stack.enter_context(patch.object(ReaderIndex, "_column", column))
        status = main([*args, str(entry)])
    print(
        json.dumps([calls, bindings, readers, decoded, sorted(columns)]),
        file=sys.stderr,
    )
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    peers = parser.add_mutually_exclusive_group()
    peers.add_argument(
        "--r11-python", type=Path, help="Independently cached R11 control"
    )
    peers.add_argument(
        "--r15-python", type=Path, help="Independently cached R15 control"
    )
    peers.add_argument(
        "--r14-python", type=Path, help="Independently cached R14 control"
    )
    peers.add_argument(
        "--r13-python", type=Path, help="Independently cached R13 control"
    )
    peers.add_argument(
        "--r12-python", type=Path, help="Independently cached R12 control"
    )
    peers.add_argument("--r8-python", type=Path, help="Uncached R8 control")
    peers.add_argument("--r9-python", type=Path, help="Independently cached R9 control")
    peers.add_argument(
        "--r10-python", type=Path, help="Independently cached R10 control"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--after", type=Path)
    modes.add_argument(
        "--fanout",
        action="store_true",
        help="Also remove three widely used names separately",
    )
    parser.add_argument(
        "--observe",
        choices=["r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "r16"],
    )
    args = parser.parse_args()
    if args.observe:
        return observe(args.database, args.observe)
    peer = next((f"r{i}" for i in range(8, 16) if getattr(args, f"r{i}_python")), None)
    if peer is None:
        parser.error(
            "Specify an R8, R9, R10, R11, R12, R13, R14 or R15 reference interpreter"
        )
    reference = Path(getattr(args, f"{peer}_python")).absolute()
    data = args.database.read_bytes()
    assert sha256(data).hexdigest() == (_BEFORE if args.after else _BASE)
    env = dict(os.environ, PYTHONHASHSEED="7")
    for key in ("PYTHONPATH", "SKFD_PATH"):
        env.pop(key, None)
    with tempfile.TemporaryDirectory() as folder:
        entry = Path(folder).resolve() / "set.mm"
        all_labels: list[str] = []
        readers: dict[str, list[str]] = {}

        def invoke(
            python: Path, version: str, status: int
        ) -> tuple[
            bytes,
            list[str],
            list[str],
            dict[str, list[str]],
            int,
            list[str],
            dict[str, int],
        ]:
            proc = subprocess.run(
                [python, Path(__file__).resolve(), entry, "--observe", version],
                cwd=folder,
                env=env,
                capture_output=True,
            )
            assert proc.returncode == status, proc.stderr[:500]
            lines = proc.stderr.splitlines()
            assert len(lines) == 1 + int(version != "r8"), proc.stderr[:500]
            return (
                proc.stdout,
                *json.loads(lines[-1]),
                json.loads(lines[0]) if len(lines) == 2 else {},
            )

        def check(phase: str, *, removed: str = "", line: int = 0) -> None:
            status = int(bool(removed))
            digest = sha256(entry.read_bytes()).hexdigest()
            expected, old, old_bindings, targets, decoded, _, baseline = invoke(
                reference, peer, status
            )
            report, observed, bindings, _, _, columns, stats = invoke(
                Path(sys.executable), "r16", status
            )
            assert report == expected, phase
            assert not stats["errors"] and not baseline.get("errors")
            if phase == "initial":
                all_labels.extend(old)
                assert len(old) == (47673 if args.after else 48618)
                assert observed == old == bindings
                if not args.after:
                    readers.update(targets)
                    assert {k: len(v) for k, v in readers.items()} == _COUNTS
                    assert readers["df-topgen"] == ["tgval"]
            if peer in ("r10", "r11", "r12", "r13", "r14", "r15"):
                assert old_bindings == bindings
            if peer != "r8":
                assert old == observed
                assert (
                    len(old_bindings)
                    == baseline["static_proofs_checked"]
                    + baseline["static_proofs_rebound"]
                )
            assert len(observed) == stats["static_proofs_checked"]
            assert len(all_labels) == len(observed) + stats["static_proofs_reused"]
            assert len(bindings) == len(observed) + stats["static_proofs_rebound"]
            assert set(observed) <= set(bindings)
            result = json.loads(report)
            assert result["ok"] == (not status)
            findings = None
            diagnostics = result["diagnostics"]
            if removed:
                assert not result["review"]
                assert columns == [removed]
                assert (
                    not stats["static_pack_reads"] and not stats["static_replayed_rows"]
                )
                assert (
                    not stats["static_row_pages"] and not stats["static_proofs_indexed"]
                )
                if removed == "df-topgen":
                    assert not stats["static_column_reads"]
                    if phase == "delete":
                        assert stats["static_projection_rows"] == 243
                        assert (
                            stats["static_projection_candidates"]
                            == stats["static_projection_pairs"]
                            == 1
                        )
                        assert stats["static_projection_write_bytes"] == 42
                    else:
                        assert phase == "late" and stats["static_projection_hits"] == 1
                        assert (
                            stats["static_projection_bytes"] == 42
                            and not stats["static_projection_rows"]
                        )
                else:
                    assert not stats["static_projection_rows"]
                    assert stats["static_column_reads"] == (2 if args.after else 1)
                    assert stats["static_column_pairs"] == len(bindings) + (
                        4 if args.after else 0
                    )
                assert stats["static_name_checks"] == len(bindings)
                assert not observed
                assert bindings == readers[removed], (
                    phase,
                    len(bindings),
                    bindings[:5],
                )
                assert len(diagnostics) == len(bindings)
                for label, d in zip(bindings, diagnostics, strict=True):
                    assert d["code"] == "MM005" and d["path"] == str(entry)
                    assert (
                        d["message"]
                        == f"{label} uses unknown or inactive label {removed!r}"
                    )
                if line:
                    assert diagnostics[0]["line"] == line
                    assert stats["static_guard_misses"] == 1
            else:
                assert not diagnostics
                findings = len(result["review"][0]["findings"])
                if phase == "edit":
                    assert bindings == observed
                    assert stats["static_proofs_indexed"] == 4
                    assert (
                        stats["static_rows_reused"]
                        == stats["static_replayed_rows"]
                        == 921
                    )
                    assert stats["static_predicted_rows"] >= 900
                    assert stats["static_route_hits"] == 21
                    assert stats["static_locator_entries"] == 0
                    assert stats["static_route_reads"] <= 25
                    if peer == "r12":
                        assert baseline["static_locator_entries"] == 338
                        assert (
                            baseline["static_predicted_rows"]
                            == stats["static_predicted_rows"]
                        )
                    assert stats["static_row_pages"] == 0
                    if peer == "r11":
                        assert baseline["static_row_pages"] == 23
                        assert baseline["static_locator_entries"] == 10525
                        # Both runs also read the same 904 whole-block guards.
                        assert (
                            stats["static_blocks_reused"]
                            == baseline["static_blocks_reused"]
                            == 904
                        )
                        assert (
                            baseline["static_read_bytes"] - stats["static_read_bytes"]
                            >= 450000
                        )
                        assert not stats["static_budget_scans"]
                    assert stats["static_pairs_indexed"] == 225
                    assert stats["static_name_checks"] == 6728
                    if peer == "r10":
                        assert baseline["static_proofs_indexed"] == 925
                    assert sorted(observed) == [
                        "f1resfz0f1d",
                        "f1resrcmplf1d",
                        "f1resrcmplf1dlem",
                        "pthhashvtx",
                    ]
                if phase in ("warm", "comment", "restore"):
                    assert not observed and not bindings, stats
                    assert not columns and not stats["static_row_pages"]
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
                        diagnostic_count=len(diagnostics),
                        diagnostics=[
                            (d["code"], d["line"], d["message"])
                            for d in diagnostics[:3]
                        ],
                        reference=peer,
                        reference_checks=len(old),
                        reference_name_checks=len(old_bindings)
                        if peer != "r8"
                        else len(old),
                        reference_pairs_decoded=decoded if peer == "r10" else None,
                        reference_indexed=baseline.get("static_proofs_indexed"),
                        reference_read_bytes=baseline.get("static_read_bytes"),
                        reference_column_bytes=baseline.get("static_column_bytes"),
                        requested_columns=columns,
                        r16_checks=len(observed),
                        live_name_checks=len(bindings),
                        names_checked_at=bindings if len(bindings) < 1000 else None,
                        ordered_labels_sha256=sha256(
                            "\n".join(bindings).encode()
                        ).hexdigest(),
                        expected_readers=len(readers[removed]) if removed else None,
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
            # Independent input traversal after reordering. The old generation
            # contains four obsolete wcel readers. All four updated rows also
            # read wcel. Verify exact order and multiplicity across both.
            from skfd.interop.mm import stream_statements

            with entry.open() as stream:
                readers["wcel"] = [
                    label
                    for _, _, label, op, body in stream_statements(entry, stream)
                    if op == "$p"
                    and "wcel"
                    in body[body.index("$=") + 2 : body.index(")", body.index("$="))]
                ]
            changed = entry.read_bytes()
            assert changed.count(_DECLARATIONS["wcel"]) == 1
            entry.write_bytes(changed.replace(_DECLARATIONS["wcel"], b""))
            check("edit-delete", removed="wcel")
            entry.write_bytes(changed)
            check("restore")
            return 0
        check("warm")
        marker = b"discouraged.) $)\n    idi $p"
        assert data.count(marker) == 1 and b"r9missing" not in data
        note = data.replace(marker, b"discouraged.) See ~ r9missing . $)\n    idi $p")
        entry.write_bytes(note)
        check("comment")
        definition = _DECLARATIONS["df-topgen"]
        assert note.count(definition) == 1
        deleted = note.replace(definition, b"")
        entry.write_bytes(deleted)
        check("delete", removed="df-topgen", line=315605)
        entry.write_bytes(b"\n\n" + deleted + b"\n" + definition)
        check("late", removed="df-topgen", line=315607)
        if args.fanout:
            for name, declaration in _DECLARATIONS.items():
                if name != "df-topgen":
                    assert data.count(declaration) == 1
                    entry.write_bytes(data.replace(declaration, b""))
                    check("drop-" + name, removed=name)
        entry.write_bytes(data)
        check("restore")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
