"""R25. Check complete native inputs and audit the proof rows against R18 and R3."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from hashlib import file_digest, sha256
from importlib import import_module
from pathlib import Path
from time import perf_counter

from frontend_bench import split
from link_bench import verify as verify_artifact
from mm_frontend import backend, capture
from mm_frontend.operations import replay
from resident_bench import FACTS, TARGETS, verify
from static_probe import _BASE, _BEFORE, _AFTER


def pin(path: Path) -> str:
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def check(entry: Path, rows: Path | None) -> None:
    start = perf_counter()
    plan, _ = capture(backend(), entry.parent, entry, audit=False)
    captured = perf_counter()
    counts, projection = replay(plan, audit=rows is not None)
    done = perf_counter()
    # ru_maxrss may include the parent before exec. Linux VmHWM belongs
    # to the current address space, including capture and the Python host.
    status = Path("/proc/self/status").read_text().splitlines()
    peak = int(next(line for line in status if line.startswith("VmHWM:")).split()[1])
    payload = counts._asdict()
    if rows is not None:
        rows.write_bytes(projection)
    else:
        assert not projection
        print(
            json.dumps(
                dict(
                    counts=payload,
                    capture_s=captured - start,
                    replay_s=done - captured,
                    total_s=done - start,
                    peak_kib=peak,
                )
            )
        )
        return
    print(json.dumps(dict(counts=payload)))


def audit(case: str, corpus: Path, binary: Path) -> dict[str, object]:
    key = "set" if case == "split" else case
    reference = corpus / f"{key}.mm"
    digest = pin(reference)
    if digest != {"set": _BASE, "before": _BEFORE, "after": _AFTER}[key]:
        raise ValueError("wrong input")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        entry = split(reference.read_bytes(), root) if case == "split" else reference
        trace = root / "checker.jsonl"
        cmd = [sys.executable, __file__, str(entry), "--worker"]
        measurement = json.loads(subprocess.check_output(cmd))
        counts = measurement.pop("counts")
        if (
            json.loads(subprocess.check_output([*cmd, "--rows", str(trace)]))["counts"]
            != counts
        ):
            raise ValueError("instrumentation changed operation counts")
        facts = sha256()
        proofs = 0
        # The include closure and monolith have the same ordered proof records.
        with trace.open("rb") as checked, subprocess.Popen(
            [binary, reference, "--facts"], stdout=subprocess.PIPE
        ) as child:
            assert child.stdout
            for line in child.stdout:
                facts.update(line)
                if line.startswith(b'["P", '):
                    proofs += 1
                    if line != checked.readline():
                        child.kill()
                        raise ValueError(f"first different proof row {proofs}")
            if (
                child.wait()
                or checked.read(1)
                or proofs != counts["proofs"]
                or facts.hexdigest() != FACTS[key]
            ):
                raise ValueError("incomplete projection or wrong R18 facts")
        m = import_module("skfd_analysis_baseline")
        reports = {}
        for which, targets in ((key, []), ("targets", list(TARGETS))):
            if which == "targets" and key != "set":
                continue
            status, data, _ = m.lint(str(reference), targets)
            verdict = verify(reference, which, digest, status, data)
            reports[which] = (verdict["findings"], verdict["normalized_stdout_sha256"])
        if pin(reference) != digest:
            raise ValueError("input changed")
        return dict(
            case=case,
            source=digest,
            proofs_sha256=pin(trace),
            facts=facts.hexdigest(),
            counts=counts,
            reports=reports,
            metrics=measurement,
        )


def command_worker(mode: str, args: list[str]) -> int:
    from skfd.cli import main

    if mode == "python":
        return main(args)
    from mm_frontend.operations import decode, selected
    from skfd.analysis._calls import Input, call_backend
    from skfd.analysis.snapshot import CallRow

    batches = 0
    proofs = 0

    def record(batch: list[Input]) -> list[CallRow]:
        nonlocal batches, proofs
        batches += 1
        proofs += len(batch)
        return decode(batch)

    with selected(), call_backend(record):
        result = main(args)
    print(json.dumps(dict(batches=batches, proofs=proofs)), file=sys.stderr)
    return result


def commands(corpus: Path, binary: Path) -> None:
    entry = corpus / "set.mm"
    if pin(entry) != _BASE:
        raise ValueError("wrong input")
    for case, selected_targets in (("set", ()), ("targets", TARGETS)):
        flags = [v for name in selected_targets for v in ("--review-target", name)]
        reference = None
        for mode in ("python", "operations", "standalone"):
            cmd = (
                [str(binary), str(entry), *flags]
                if mode == "standalone"
                else [
                    sys.executable,
                    __file__,
                    "--lint",
                    mode,
                    "--root",
                    str(corpus),
                    "lint",
                    "--json",
                    "--review",
                    *flags,
                    str(entry),
                ]
            )
            start = perf_counter()
            r = subprocess.run(cmd, capture_output=True)
            elapsed = perf_counter() - start
            if r.returncode:
                raise RuntimeError((mode, r.returncode, r.stderr[-500:]))
            verdict = verify(entry, case, _BASE, r.returncode, r.stdout)
            if reference is None:
                reference = r.stdout
            if reference != r.stdout or pin(entry) != _BASE:
                raise ValueError((mode, case, "different bytes"))
            details = json.loads(r.stderr) if mode == "operations" else {}
            if (
                mode == "operations"
                and case == "targets"
                and details["proofs"] != 48618
            ):
                raise ValueError("missing configured operation batches")
            print(
                json.dumps(
                    dict(case=case, mode=mode, seconds=elapsed, **details, **verdict),
                    sort_keys=True,
                ),
                flush=True,
            )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--lint"]:
        raise SystemExit(command_worker(sys.argv[2], sys.argv[3:]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "--native", type=Path, default=os.environ.get("SKFD_R21_NATIVE")
    )
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--rows", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--commands", action="store_true")
    parser.add_argument(
        "--case", choices=("set", "before", "after", "split"), action="append"
    )
    args = parser.parse_args()
    if args.worker:
        check(args.path.resolve(), args.rows)
    else:
        if args.native is None:
            parser.error("specify --native or SKFD_R21_NATIVE")
        if args.commands:
            commands(args.path.resolve(), Path(args.native).resolve())
            raise SystemExit(0)
        cases = args.case or ("set", "before", "after", "split")
        corpus = args.path.resolve()
        if args.verify:
            # Finish independent verification before the parent allocates
            # PyO3 reports or any temporary trace files. The expected counts
            # belong to the pinned monoliths, independent of our checker.
            for name, digest, proofs in (
                ("set", _BASE, 48618),
                ("before", _BEFORE, 47673),
                ("after", _AFTER, 47673),
            ):
                if name in cases or (name == "set" and "split" in cases):
                    verify_artifact(corpus / f"{name}.mm", digest, proofs)
                    print(
                        f"mmverify and metamath-knife accepted {name} {digest}",
                        file=sys.stderr,
                        flush=True,
                    )
        for name in cases:
            print(
                json.dumps(
                    audit(name, corpus, Path(args.native).resolve()),
                    sort_keys=True,
                ),
                flush=True,
            )
