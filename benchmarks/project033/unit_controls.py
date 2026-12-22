"""Run R19's differential controls serially so the three readers never overlap."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from hashlib import file_digest
from importlib import import_module
from pathlib import Path
from typing import cast

from resident_bench import EDIT, EXTRA, FACTS, TARGETS, Binding, stage, verify, worker


def run(exe: Path, corpus: Path, root: Path, steps: tuple[str, ...]) -> None:
    entry = root / "set.mm"
    results: list[tuple[int, bytes, str | None]] = []
    with worker(exe, entry, "reuse", root) as (send, out, err):
        for i, step in enumerate(steps):
            digest, _, ref = stage(corpus, entry, step)
            targets = list(TARGETS) if step == "targets" else []
            send.write((" ".join(targets) + "\n").encode())
            send.flush()
            data = out.readline()
            receipt = err.readline()
            if not data or not receipt.startswith(b"{"):
                raise RuntimeError(
                    f"{step}: resident stopped before receipt {receipt!r}"
                )
            status = int(json.loads(receipt)["status"])
            verify(entry, step, digest, status, data)
            trace = root / f"{i}.rows"
            facts = None
            if status:
                if trace.exists():
                    raise ValueError(f"{step}: unexpected facts")
            else:
                with trace.open("rb") as f:
                    facts = file_digest(f, "sha256").hexdigest()
                trace.unlink()
                if ref in FACTS and facts != FACTS[ref]:
                    raise ValueError(f"{step}: R18 facts changed")
            results.append((status, data, facts))

    single = exe.with_name("skfd-analysis-baseline")
    for step, (status, data, facts) in zip(steps, results, strict=True):
        stage(corpus, entry, step)
        args = [arg for label in TARGETS for arg in ("--review-target", label)]
        full = subprocess.run(
            [single, entry, *(args if step == "targets" else [])], capture_output=True
        )
        if (full.returncode, full.stdout) != (status, data):
            raise ValueError(f"{step}: full report differs")
        if facts is not None:
            with tempfile.TemporaryFile() as stream:
                subprocess.run([single, entry, "--facts"], stdout=stream, check=True)
                stream.seek(0)
                if file_digest(stream, "sha256").hexdigest() != facts:
                    raise ValueError(f"{step}: full facts differ")

    binding = cast(Binding, import_module("skfd_analysis_baseline").Resident())
    for step, (status, data, facts) in zip(steps, results, strict=True):
        digest, _, _ = stage(corpus, entry, step)
        targets = list(TARGETS) if step == "targets" else []
        if binding.lint(str(entry), targets)[:2] != (status, data):
            raise ValueError(f"{step}: PyO3 report differs")
        print(
            json.dumps(
                dict(
                    step=step,
                    status=status,
                    source=digest,
                    facts=facts,
                    report=verify(entry, step, digest, status, data)[
                        "normalized_stdout_sha256"
                    ],
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("series", choices=("edit", "controls"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        run(
            args.exe.resolve(),
            args.corpus.resolve(),
            Path(folder).resolve(),
            EDIT if args.series == "edit" else EXTRA,
        )
