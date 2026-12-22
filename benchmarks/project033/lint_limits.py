"""Replay full lint requests in a single interpreter, retaining a single anchor."""

from __future__ import annotations

import argparse
import json
import os
import resource
import subprocess
import sys
import tempfile
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from lint_cost import fixture, run, validate
from lint_resident import Trial

from skfd.cli import main
from skfd.interop.style import Analysis

_PHRASE = b"Two applications of ~ a1i ."


def note(data: bytes) -> bytes:
    if data.count(_PHRASE) != 1:
        raise ValueError("Wrong note fixture")
    return data.replace(_PHRASE, _PHRASE.replace(b"a1i", b"zzz"))


def oracle(entry: Path) -> bytes:
    child = subprocess.run(
        [sys.executable, "-m", "skfd.cli", "lint", "--review", "--json", str(entry)],
        cwd=entry.parent,
        capture_output=True,
        check=True,
    )
    findings = json.loads(child.stdout)["review"][0]["findings"]
    if (
        len(findings) != 976
        or b"Unresolved description reference ~ zzz" not in child.stdout
    ):
        raise ValueError("Expected one new RV003")
    return child.stdout


def request(
    trial: Trial | None,
    entry: Path,
    cache: Path,
    case: str,
    index: int,
    expected: bytes,
) -> None:
    meter = trial if trial is not None else Trial(route="native")
    args = [
        "--root",
        str(entry.parent),
        "lint",
        "--review",
        "--json",
        "--review-cache",
        str(cache),
        "--review-cache-stats",
        str(entry),
    ]
    stdout, stderr = StringIO(), StringIO()

    def dispatch(
        analysis: Analysis,
        path: Path,
        base: Path,
        imports: list[str],
        pins: dict[str, str],
        lint: bool,
        ignored: tuple[str, ...] = (),
    ) -> None:
        meter.dispatch(analysis, path, base, imports, pins, lint, ignored)

    with (
        nullcontext()
        if trial is None
        else patch.object(Analysis, "metamath", dispatch),
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        start = perf_counter()
        begin = process_time()
        status = main(args)
        output = stdout.getvalue().encode()
        cpu = process_time() - begin
        wall = perf_counter() - start
    if case == "note":
        if status or output != expected:
            raise ValueError("Changed description differs from uncached command")
        normalized = output.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
        result: dict[str, str | int] = dict(
            status=status,
            findings=976,
            diagnostics=0,
            output_bytes=len(output),
            normalized_stdout_sha256=sha256(normalized).hexdigest(),
        )
    else:
        result = validate(entry, case, status, output)
    wanted = (
        "native"
        if trial is None or case in ("edit", "invalid")
        else ("fill" if index == 0 else ("note" if case == "note" else "exact"))
    )
    if meter.route != wanted:
        raise ValueError(f"{case} used {meter.route}, expected {wanted}")
    print(
        json.dumps(
            dict(
                case=case,
                mode="walk" if trial is None else "resident",
                run=index,
                route=meter.route,
                wall_s=wall,
                cpu_s=cpu,
                guard_s=meter.guard_s,
                review_s=meter.review_s,
                promote_s=meter.promote_s,
                peak_kib=resource.getrusage(0).ru_maxrss,
                input_sha256=sha256(entry.read_bytes()).hexdigest(),
                cache=json.loads(stderr.getvalue()),
                **result,
            )
        ),
        flush=True,
    )


def sequence(
    corpus: Path, entry: Path, cache: Path, seed: str, count: int, *, walk: bool = False
) -> None:
    expected = b""
    if seed == "cold":
        entry.write_bytes(note(fixture(corpus, seed)))
        expected = oracle(entry)
    trial = None if walk else Trial()
    entry.write_bytes(fixture(corpus, seed))
    request(trial, entry, cache, seed, 0, expected)
    stamp = entry.stat().st_mtime_ns
    cases = ("warm", "note") if seed == "cold" else ("seed",)
    for index in range(1, count + 1):
        for case in cases:
            data = fixture(corpus, case)
            entry.write_bytes(note(data) if case == "note" else data)
            del data
            os.utime(entry, ns=(stamp, stamp))
            request(trial, entry, cache, case, index, expected)
    if walk:
        return
    for case in ("invalid" if seed == "cold" else "edit", cases[0]):
        entry.write_bytes(fixture(corpus, case))
        request(trial, entry, cache, case, count + 1, expected)


def replay() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("history", choices=["set", "before"])
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument(
        "--walk",
        action="store_true",
        help="Always run the native CLI in this interpreter",
    )
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Positive round count required")
    seed = "cold" if args.history == "set" else "seed"
    with tempfile.TemporaryDirectory() as folder:
        entry = Path(folder).resolve() / "set.mm"
        cache = entry.parent / "cache"
        entry.write_bytes(fixture(args.corpus, seed))
        run(entry, seed, "control", 0, cache)
        sequence(args.corpus, entry, cache, seed, args.rounds, walk=args.walk)


if __name__ == "__main__":
    replay()
