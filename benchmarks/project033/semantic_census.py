"""R21. Count semantic distinctions in R18 fact streams after checking both pins."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from collections.abc import Iterable
from contextlib import redirect_stdout
from hashlib import sha256
from importlib import import_module
from io import StringIO
from pathlib import Path


def check_bindings(corpus: Path) -> None:
    """Replay the installed public APIs. Keep this outside the fact census."""
    from resident_bench import EXTRA, TARGETS, stage, verify
    from skfd.cli import main as cli

    native = import_module("proof_scaffold_native")
    with tempfile.TemporaryDirectory() as folder:
        entry = Path(folder).resolve() / "样本.mm"
        session = native.Resident()
        small = 0
        cases: Iterable[tuple[str, list[str]]] = import_module("native.compare").cases()
        for source, targets in cases:
            entry.write_bytes(source.encode())
            flags = [arg for target in targets for arg in ("--review-target", target)]
            stdout = StringIO()
            with redirect_stdout(stdout):
                code = cli(
                    ["--root", folder, "lint", "--json", "--review", *flags, str(entry)]
                )
            expected = (code, stdout.getvalue().encode())
            for call in (native.lint, session.lint):
                if call(str(entry), targets)[:2] != expected:
                    raise ValueError(f"Small input {small + 1} differs from Python")
            small += 1
        print(json.dumps(dict(small=small)), flush=True)
        for history in (("before",) + ("edit", "undo") * 16, EXTRA):
            session = native.Resident()
            for i, step in enumerate(history):
                digest, _, _ = stage(corpus, entry, step)
                selected = list(TARGETS) if step == "targets" else []
                status, data, _ = session.lint(str(entry), selected)
                verify(entry, step, digest, status, data)
                if native.lint(str(entry), selected)[:2] != (status, data):
                    raise ValueError(f"Request {i} ({step}) differs from fresh native")
            print(json.dumps(dict(first=history[0], requests=len(history))), flush=True)


def main() -> None:
    from lint_cost import fixture
    from resident_bench import FACTS
    from semantic_contract import census

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("native", type=Path)
    parser.add_argument(
        "--bindings",
        action="store_true",
        help="also compare both installed native review APIs",
    )
    args = parser.parse_args()
    for name, case in (("set", "warm"), ("before", "seed"), ("after", "edit")):
        source = sha256(fixture(args.corpus, case)).hexdigest()
        cmd = [args.native, args.corpus / f"{name}.mm", "--facts"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
            assert process.stdout is not None
            counts = census(process.stdout, FACTS[name])
            if process.wait():
                raise subprocess.CalledProcessError(process.returncode, cmd)
        print(
            json.dumps(
                dict(name=name, source=source, facts=FACTS[name], counts=counts),
                sort_keys=True,
            ),
            flush=True,
        )

    if args.bindings:
        check_bindings(args.corpus)


if __name__ == "__main__":
    main()
