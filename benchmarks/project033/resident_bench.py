"""R19 complete-database histories, Linux. Time fresh requests in a live Rust process."""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from importlib import import_module
from itertools import permutations
from pathlib import Path
from typing import IO, Protocol, cast

from lint_cost import fixture
from repeat_edit import _ERRORS
from replay import R3
from static_probe import _BASE

MODES = ("full", "replace", "reuse")
ORDERS = list(permutations(MODES))
EDIT = ("before", "edit", "undo")
SET = ("set", "repeat")
EXTRA = ("set", "root", "set", "note", "set", "targets", "invalid", "set")
TARGETS = ("f1resrcmplf1d", "idi")
FACTS = {
    "set": "b26a975bef894acf700cb89620f145510aaa67e4badcc5046195b5296825770e",
    "before": "331932b3d460d1edfe64d43805520290124db52b81901035d348c90640ec4f29",
    "after": "fa4a95b378f73b90252674625d5abd21c4c9ffb08a7b270ee600d3a134b5d88e",
}
TARGET_HASH = "3d8f34dca25addadabf732a8b0e2b2b73933a26e835cb5152cabdcf8fe7e8a2e"


class Binding(Protocol):
    def lint(self, path: str, targets: list[str]) -> tuple[int, bytes, list[float]]: ...


def stage(corpus: Path, entry: Path, step: str) -> tuple[str, int, str]:
    case = {"edit": "edit", "before": "seed", "undo": "seed", "invalid": "invalid"}.get(
        step, "warm"
    )
    data = fixture(corpus, case)
    reference = {
        "seed": "before",
        "edit": "after",
        "warm": "set",
        "invalid": "invalid",
    }[case]
    if step in ("note", "root"):
        old = b"Two applications of ~ a1i ." if step == "note" else b"wph $f wff ph $."
        new = (
            b"Two applications of ~ zzz ."
            if step == "note"
            else old + b" $v r5unusedph $. r5unusedwph $f wff r5unusedph $."
        )
        if old not in data:
            raise ValueError("Missing edit anchor")
        data = data.replace(old, new, 1)
        if step == "note":
            reference = "note"
    entry.write_bytes(data)
    # Prevent timestamp and equal-length shortcuts, including during undo.
    os.utime(entry, ns=(1700000000000000000, 1700000000000000000))
    return sha256(data).hexdigest(), len(data), reference


@contextmanager
def worker(
    exe: Path, entry: Path, mode: str, audit: Path | None
) -> Iterator[tuple[IO[bytes], IO[bytes], IO[bytes]]]:
    args = [str(exe), mode, str(entry)]
    if audit is not None:
        args.append(str(audit))
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as child:
        send, out, err = child.stdin, child.stdout, child.stderr
        assert send and out and err
        try:
            if err.readline() != b"ready\n":
                raise RuntimeError("Worker failed to start")
            yield send, out, err
        finally:
            send.close()
        if child.wait() != 0:
            raise RuntimeError(err.read()[-800:])


def verify(
    entry: Path, step: str, digest: str, status: int, data: bytes
) -> dict[str, object]:
    norm = sha256(
        data.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
    ).hexdigest()
    expected = {
        "targets": TARGET_HASH,
        "invalid": _ERRORS["df-topgen"],
        "root": R3[_BASE],
    }.get(step, R3.get(digest))
    if expected is not None and norm != expected:
        raise ValueError(f"{step}: unexpected report {norm}")
    doc = json.loads(data)
    n = sum(len(r["findings"]) for r in doc.get("review", []))
    if (
        status != int(step == "invalid")
        or doc["ok"] != (status == 0)
        or len(doc["diagnostics"]) != status
    ):
        raise ValueError(f"{step}: incorrect exit or diagnostics")
    if step == "note" and n != 976:
        raise ValueError("Description edit was missed")
    return dict(
        normalized_stdout_sha256=norm,
        stdout_sha256=sha256(data).hexdigest(),
        findings=n,
        output_bytes=len(data),
    )


def check_snapshot(
    exe: Path,
    entry: Path,
    audit: Path,
    index: int,
    reference: str,
    targets: list[str],
    status: int,
    data: bytes,
    extension: Binding | None,
) -> dict[str, object]:
    # This path is completely separate from the clocked histories.
    single = exe.with_name("skfd-analysis-baseline")
    flags = [v for target in targets for v in ("--review-target", target)]
    ctrl = subprocess.run([single, entry, *flags], capture_output=True)
    if (ctrl.returncode, ctrl.stdout) != (status, data):
        raise ValueError("Fresh report differs")
    if extension:
        code, payload, _ = extension.lint(str(entry), targets)
        if (code, payload) != (status, data):
            raise ValueError("Resident PyO3 output differs")
    actual = audit / f"{index}.rows"
    if status:
        if actual.exists():
            raise ValueError("Invalid revision published facts")
        return {"fact_rows": 0}
    full = audit / "fresh.rows"
    with full.open("wb") as f:
        subprocess.run([single, entry, "--facts"], stdout=f, check=True)
    if not filecmp.cmp(full, actual, shallow=False):
        raise ValueError(f"{reference}: fact mismatch")
    count = 0
    h = sha256()
    with actual.open("rb") as f:
        for row in f:
            count += 1
            h.update(row)
    if reference in FACTS and h.hexdigest() != FACTS[reference]:
        raise ValueError(f"{reference}: expected the R18 audit digest")
    size = actual.stat().st_size
    actual.unlink()
    full.unlink()
    return dict(fact_sha256=h.hexdigest(), fact_rows=count, fact_bytes=size)


def history(
    exe: Path,
    corpus: Path,
    root: Path,
    series: str,
    steps: tuple[str, ...],
    mode: str,
    rnd: int,
    original: dict[int, str],
    checks: bool = False,
    python: bool = False,
) -> None:
    entry = root / "set.mm"
    extension: Binding | None = None
    if python:
        extension = cast(Binding, import_module("skfd_analysis_baseline").Resident())
    audit = root if checks else None
    with worker(exe, entry, mode, audit) as (send, out, err):
        for index, step in enumerate(steps):
            digest, size, reference = stage(corpus, entry, step)
            targets = list(TARGETS) if step == "targets" else []
            send.write((" ".join(targets) + "\n").encode())
            send.flush()
            data = out.readline()
            line = err.readline()
            if not data or not line.startswith(b"{"):
                raise ValueError((step, line, err.read(1024)))
            receipt = json.loads(line)
            verification = verify(entry, step, digest, receipt["status"], data)
            raw = sha256(data).hexdigest()
            if original.setdefault(index, raw) != raw:
                raise ValueError(f"{mode} report differs at {step}")
            if audit:
                verification.update(
                    check_snapshot(
                        exe,
                        entry,
                        audit,
                        index,
                        reference,
                        targets,
                        receipt["status"],
                        data,
                        extension,
                    )
                )
            print(
                json.dumps(
                    dict(
                        series=series,
                        mode=mode,
                        run=rnd,
                        index=index,
                        step=step,
                        input_sha256=digest,
                        input_bytes=size,
                        checked=checks,
                        python=python,
                        **receipt,
                        **verification,
                    )
                ),
                flush=True,
            )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe", type=Path)
    p.add_argument("corpus", type=Path)
    p.add_argument("--rounds", type=int, default=6)
    p.add_argument("--task", choices=("matrix", "audit", "cycles"), default="matrix")
    p.add_argument(
        "--python",
        action="store_true",
        help="Also compare a PyO3 Resident in the audit",
    )
    a = p.parse_args()
    if a.rounds < 1 or (a.python and a.task != "audit"):
        p.error("Invalid rounds or audit mode")
    exe = a.exe.resolve(strict=True)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        steps: tuple[str, ...]
        if a.task == "audit":
            for name, steps in (("edit", EDIT), ("controls", EXTRA)):
                history(
                    exe, a.corpus, root, name, steps, "reuse", 1, {}, True, a.python
                )
        elif a.task == "cycles":
            history(
                exe,
                a.corpus,
                root,
                "cycles",
                ("before",) + ("edit", "undo") * a.rounds,
                "reuse",
                1,
                {},
            )
        else:
            for i in range(a.rounds):
                for name, steps in (("edit", EDIT), ("base", SET)):
                    original: dict[int, str] = {}
                    for m in ORDERS[i % len(ORDERS)]:
                        history(exe, a.corpus, root, name, steps, m, i + 1, original)


if __name__ == "__main__":
    main()
