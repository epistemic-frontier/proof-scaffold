"""R25. Equal written references, call counts and review bytes, opposite verdicts."""

from __future__ import annotations
import json
import os
import sys
import subprocess
import tempfile
from contextlib import redirect_stdout
from hashlib import file_digest, sha256
from io import StringIO
from pathlib import Path
from importlib import import_module

from skfd.analysis import analyze
from skfd.cli import main
from mm_frontend import backend, capture
from mm_frontend.operations import replay, selected
from static_probe import _BASE


def control(
    path: Path, source: bytes, target: str, expected: str | None
) -> tuple[bytes, dict[str, object]]:
    path.write_bytes(source)
    with selected(), redirect_stdout(StringIO()) as output:
        q = analyze(path)
        assert (
            main(
                [
                    "--root",
                    str(path.parent),
                    "lint",
                    "--json",
                    "--review",
                    "--review-target",
                    target,
                    str(path),
                ]
            )
            == 0
        )
    report = output.getvalue().encode()
    assert import_module("skfd_analysis_baseline").lint(str(path), [target])[:2] == (
        0,
        report,
    )
    plan, _ = capture(backend(), path.parent, path, audit=False)
    fault = None
    try:
        replay(plan)
    except ValueError as exc:
        assert exc.args[:3] == ("rejected", target, expected)
        fault = exc.args
    assert (fault is None) == (expected is None)
    codes = {}
    for engine, cmd in (
        ("mmverify", [sys.executable, "-m", "skfd.verifier.mmverify"]),
        ("knife", [os.environ["METAMATH_KNIFE"], "--verify", "--split"]),
    ):
        r = subprocess.run([*cmd, str(path)], capture_output=True)
        data = r.stdout + r.stderr
        assert path.read_bytes() == source and r.returncode == int(
            expected is not None
        ), data[-500:]
        if engine == "knife":
            assert (
                b"1 diagnostics issued" if expected else b"0 diagnostics issued"
            ) in data
        else:
            assert f"verifying {target}".encode() in data and (
                b"MMError:" in data
            ) == bool(expected)
        codes[engine] = r.returncode
    return report, dict(
        input=sha256(source).hexdigest(),
        calls=list(q.direct_calls(target).items()),
        written=q.references(target).labels,
        local_error=fault,
        independent=codes,
    )


def compare(corpus: Path, root: Path) -> None:
    with (corpus / "set.mm").open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == _BASE
        f.seek(0)
        lines = f.read(65536).splitlines(keepends=True)
    for target, end, before, after, code in (
        ("idi", 476, b"(  ) B $.", b"(  ) A $.", "conclusion_mismatch"),
        ("mp2", 733, b"BCEABCGDFHH", b"CBEABCGDFHH", "essential_mismatch"),
    ):
        path = root / "book.mm"
        good = b"".join(lines[:end])
        assert good.count(before) == 1
        bad = good.replace(before, after)
        first, ok = control(path, good, target, None)
        second, error = control(path, bad, target, code)
        assert (
            first == second
            and ok["calls"] == error["calls"]
            and ok["written"] == error["written"]
        )
        norm = first.replace(json.dumps(str(path)).encode(), b'"book.mm"')
        print(
            json.dumps(
                dict(
                    target=target,
                    prefix=end,
                    normal=ok,
                    mutant=error,
                    review=sha256(norm).hexdigest(),
                ),
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        compare(Path(sys.argv[1]), Path(folder).resolve())
