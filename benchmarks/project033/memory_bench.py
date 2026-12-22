"""Paired R20 and frozen R19 histories on the two full #5436 revisions."""

from __future__ import annotations

import argparse
import json
import tempfile
from hashlib import file_digest, sha256
from itertools import permutations
from pathlib import Path

from resident_bench import EDIT, FACTS, stage, verify, worker

SHORT = tuple(permutations(("full", "r19", "r20")))
LONG = (("r19", "r20"), ("r20", "r19"))


def run(old: Path, new: Path, corpus: Path, task: str) -> None:
    orders: tuple[tuple[str, ...], ...] = SHORT
    steps: tuple[str, ...] = EDIT
    if task != "matrix":
        steps = ("before",) + ("edit", "undo") * 16
        orders = LONG + LONG[::-1]
        if task == "heap":
            orders = LONG[:1]
        if task == "facts":
            orders = (("r20",),)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        entry = root / "set.mm"
        audit = root if task == "facts" else None
        raw: dict[str, str] = {}
        work: dict[int, dict[str, int]] = {}
        for rnd, order in enumerate(orders, 1):
            for variant in order:
                exe = old if variant == "r19" else new
                mode = "full" if variant == "full" else "reuse"
                with worker(exe, entry, mode, audit) as (send, out, err):
                    for idx, step in enumerate(steps):
                        digest, size, ref = stage(corpus, entry, step)
                        send.write(b"\n")
                        send.flush()
                        data = out.readline()
                        line = err.readline()
                        if not data or not line.startswith(b"{"):
                            raise ValueError((step, line))
                        receipt = json.loads(line)
                        check = verify(entry, step, digest, receipt["status"], data)
                        identity = sha256(data).hexdigest()
                        if raw.setdefault(ref, identity) != identity:
                            raise ValueError(f"{step}: different raw report")
                        if ("heap" in receipt) != (task == "heap"):
                            raise ValueError("Mixed profiled and regular executables")
                        if mode == "reuse":
                            counts = receipt["counts"]
                            if work.setdefault(idx, counts) != counts:
                                raise ValueError(f"{step}: different work at {idx}")
                        if task == "heap" and idx == len(steps) - 1:
                            send.write(b"__drop__\n")
                            send.flush()
                            receipt["after_drop"] = json.loads(err.readline())
                        if audit:
                            trace = audit / f"{idx}.rows"
                            with trace.open("rb") as stream:
                                actual = file_digest(stream, "sha256").hexdigest()
                            if actual != FACTS[ref]:
                                raise ValueError(f"{idx}: mismatched R18 facts")
                            check.update(
                                fact_sha256=actual, fact_bytes=trace.stat().st_size
                            )
                            trace.unlink()
                        print(
                            json.dumps(
                                dict(
                                    series=task,
                                    variant=variant,
                                    mode=mode,
                                    run=rnd,
                                    index=idx,
                                    step=step,
                                    input_sha256=digest,
                                    input_bytes=size,
                                    checked=task in ("heap", "facts"),
                                    **receipt,
                                    **check,
                                )
                            ),
                            flush=True,
                        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("corpus", type=Path)
    parser.add_argument(
        "--task", choices=("matrix", "cycles", "heap", "facts"), default="matrix"
    )
    args = parser.parse_args()
    run(
        args.old.resolve(strict=True),
        args.new.resolve(strict=True),
        args.corpus,
        args.task,
    )
