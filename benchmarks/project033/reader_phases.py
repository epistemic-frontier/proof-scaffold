"""Attribute disjoint static index phases inside a single lint invocation."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Callable
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from shutil import copyfile, copytree, rmtree
from tempfile import TemporaryDirectory
from time import process_time_ns
from typing import ParamSpec, TypeVar
from unittest.mock import patch

from repeat_edit import _ERRORS
from replay import R3, _BASE, _UNUSED
from static_probe import _DECLARATIONS

from skfd.cli import main
from skfd.interop.static_blocks import StaticBlocks, _Readers

_P = ParamSpec("_P")
_T = TypeVar("_T")


def profile(case: str, entry: Path, cache: Path) -> None:
    times: Counter[str] = Counter()

    def timed(fn: Callable[_P, _T]) -> Callable[_P, _T]:
        def wrap(*args: _P.args, **kwargs: _P.kwargs) -> _T:
            start = process_time_ns()
            result = fn(*args, **kwargs)
            times[fn.__name__] += process_time_ns() - start
            return result

        return wrap

    out, err = StringIO(), StringIO()
    with ExitStack() as stack, redirect_stdout(out), redirect_stderr(err):
        for owner, name in [
            (StaticBlocks, "_prepare"),
            (_Readers, "advance"),
            (_Readers, "publish"),
            (StaticBlocks, "finish"),
        ]:
            stack.enter_context(patch.object(owner, name, timed(getattr(owner, name))))
        start = process_time_ns()
        code = main(
            [
                "lint",
                "--review",
                "--json",
                "--review-cache",
                str(cache),
                "--review-cache-stats",
                str(entry),
            ]
        )
        elapsed = process_time_ns() - start
    assert code == int(case in _ERRORS)
    digest = sha256(
        out.getvalue().replace(json.dumps(str(entry)), '"set.mm"').encode()
    ).hexdigest()
    source = sha256(entry.read_bytes()).hexdigest()
    assert digest == (_ERRORS.get(case) or R3[_BASE if source == _UNUSED else source])
    stats = json.loads(err.getvalue())
    assert not stats["errors"]
    if case == "unused-root":
        assert source == _UNUSED and not stats["static_name_checks"]
        assert not stats["static_proofs_indexed"] and not stats["frames_built"]
    print(
        json.dumps(
            dict(
                case=case,
                cli_cpu_ms=round(elapsed / 1e6, 3),
                phase_cpu_ms={k: round(v / 1e6, 3) for k, v in times.items()},
                ordered=stats["static_proofs_rebound"],
                scheduled=stats["static_name_checks"],
                indexed=stats["static_proofs_indexed"],
                columns=stats.get("static_column_reads"),
                recovered=stats.get("static_rows_reused"),
                normalized_stdout_sha256=digest,
            )
        ),
        flush=True,
    )


def run(corpus: Path, edit: bool) -> None:
    with TemporaryDirectory() as folder:
        root = Path(folder)
        entry = root / "set.mm"
        initial = root / "original"
        copyfile(corpus / ("before.mm" if edit else "set.mm"), entry)
        profile("before" if edit else "cold", entry, initial)
        if edit:
            copyfile(corpus / "after.mm", entry)
            profile("after", entry, initial)
            return
        src = entry.read_bytes()
        marker = b"wph $f wff ph $."
        for case in ["df-topgen", "wcel", "unused-root"]:
            if case == "unused-root":
                data = src.replace(
                    marker,
                    marker + b" $v r5unusedph $. r5unusedwph $f wff r5unusedph $.",
                )
            else:
                assert src.count(_DECLARATIONS[case]) == 1
                data = src.replace(_DECLARATIONS[case], b"")
            entry.write_bytes(data)
            del data
            cache = root / "trial"
            copytree(initial, cache)
            profile(case, entry, cache)
            rmtree(cache)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--edit", action="store_true")
    args = parser.parse_args()
    run(args.corpus, args.edit)
