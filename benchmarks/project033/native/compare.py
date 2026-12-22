"""Independent full fact and small command comparisons, never used for timing."""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterator
from contextlib import redirect_stdout
from hashlib import sha256
from importlib import import_module
from io import StringIO
from itertools import zip_longest
from pathlib import Path

from skfd.cli import main

DUMP = Path(__file__).with_name("facts.py").resolve()


def compare_rows(exe: Path, path: Path, reference: Path) -> None:
    with tempfile.TemporaryFile() as actual:
        subprocess.run([str(exe), str(path), "--facts"], stdout=actual, check=True)
        actual.seek(0)
        digest = sha256()
        counts: Counter[str] = Counter()
        with reference.open("rb") as original:
            for i, (a, b) in enumerate(zip_longest(original, actual), 1):
                if a != b or a is None:
                    raise ValueError(f"{path.name} fact row {i} differs")
                counts[chr(a[2])] += 1
                digest.update(a)
        payload, _ = import_module("skfd_analysis_baseline").export_facts(str(path))
        if sha256(payload).digest() != digest.digest():
            raise ValueError("PyO3 audit transfer mismatch")
        print(
            json.dumps(
                dict(
                    file=path.name,
                    input_sha256=sha256(path.read_bytes()).hexdigest(),
                    rows=counts,
                    bytes=len(payload),
                    sha256=digest.hexdigest(),
                )
            ),
            flush=True,
        )


def cases() -> Iterator[tuple[str, list[str]]]:
    for text in (
        "",
        "$c A $.",
        "$c a $. $}",
        "${ $c x $.",
        "$d x x $.",
        "$d x $.",
        "a $f T $.",
        "a $a A $. a $a B $.",
        "a $a A $. $( unfinished",
        "a $a $.",
        "bad! $a A $.",
        "a $a A $. b $p A $= ? $.",
        "a $p A $= a $.",
        "a $p A $.",
        "a $p $= abc $.",
        "${ x $e A $. $} t $p A $= x $.",
        "a $a A $. t $p A $= ( a missing ) A $.",
        "a $a A $. t $p A $= ( a ) B $.",
        "a $a A $. t $p A $= ( a B $.",
        "a $a A $. t $p A $= ( a ) AZZ $.",
        "a $a A $. t $p A $= ( a ) U $.",
        "a $a A $. t $p A $= ( a ) AZB $.",
        "a $a A $. t $p A $= ( a ) $.",
        "$( first $) $( ~ later ` ~ no ` $) x $a A $. later $a B $.",
        "$( ~ name ~ mmcmd ~ ~bad ~~ x ~ $) t $a A $.",
        "$( #*#* Mathbox for 吴 𐐀 #*#* $)\\r\\n$c A $.\\r\\n$( #*#* Mathbox for B #*#* $) b $a A $.",
        "$( $[ ghost.mm $] $) a $a A $.",
    ):
        yield text.replace("\\r\\n", "\r\n"), []
    for targets in (["t"], ["t", "u", "u"], ["u", "t"], ["absent", "a", "absent"]):
        yield "a $a T $. t $p T $= a $. u $p T $= t t $.", targets
    rng = random.Random(1817)
    for n in range(72):
        names = [f"a{i}" for i in range(25)]
        stmts = [f"$( ~ t{i%5} $) {w} $a T x{i} $." for i, w in enumerate(names)]
        for i in range(5):
            slots = rng.sample(names, len(names))
            if rng.randrange(2):
                # Vary high slots, Z recalls, order and unused header names.
                code = "AZUF" + "".join(rng.choices(["A", "C", "T", "UA", "UE"], k=10))
                body = "( " + " ".join(slots) + " ) " + code
            else:
                body = " ".join(rng.choices(names, k=11))
            stmts.append(f"$( ~ a{rng.randrange(27)} $) t{i} $p T y $= {body} $.")
            names.append(f"t{i}")
        yield "\n".join(stmts), ["t4", "t2"] if n % 2 else []


def small(exe: Path) -> None:
    native = import_module("skfd_analysis_baseline")
    with tempfile.TemporaryDirectory() as tmp:
        entry = Path(tmp).resolve() / '含 "引号".mm'
        codes: Counter[str] = Counter()
        for n, (text, targets) in enumerate(cases(), 1):
            entry.write_bytes(text.encode())
            flags = [item for target in targets for item in ("--review-target", target)]
            out = StringIO()
            with redirect_stdout(out):
                python = main(
                    ["--root", tmp, "lint", "--json", "--review", *flags, str(entry)]
                )
            command = subprocess.run(
                [str(exe), str(entry), *flags], capture_output=True
            )
            status, payload, _ = native.lint(str(entry), targets)
            expected = (python, out.getvalue().encode())
            if (status, payload) != expected or (
                command.returncode,
                command.stdout,
            ) != expected:
                raise ValueError(
                    f"case {n}: {text[:100]!r} {expected[1][:300]!r} {payload[:300]!r}"
                )
            result = json.loads(payload)
            codes.update(row["code"] for row in result["diagnostics"])
        entry.write_text("$[ another.mm $]\n")
        try:
            native.lint(str(entry), [])
        except ValueError as exc:
            if "resolver" not in str(exc):
                raise
        else:
            raise ValueError("Unexpected success on active include")
        print(json.dumps(dict(cases=n, diagnostics=codes, include_refused=True)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("corpus", type=Path, nargs="?")
    args = parser.parse_args()
    if args.corpus is None:
        small(args.exe.resolve())
    else:
        with tempfile.TemporaryDirectory() as folder:
            reference = Path(folder) / "python.rows"
            for key in ("set", "before", "after"):
                entry = (args.corpus / f"{key}.mm").resolve()
                with reference.open("wb") as output:
                    subprocess.run(
                        [sys.executable, str(DUMP), str(entry)],
                        stdout=output,
                        check=True,
                    )
                compare_rows(args.exe.resolve(), entry, reference)
