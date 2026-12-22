"""Repeat pinned edits, restoring each version's original cache outside timing."""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from replay import measure
from static_probe import _DECLARATIONS

# R9 normalized error output from the static probe, one declaration removed.
_ERRORS = {
    "df-topgen": "fa202a48d7901ee356ed87c763086022ea7ab6c334ead1d9a709496802e37867",
    "wcel": "3cb8a8244f000db455dd8254311d15ba0f2e8fc922ac240b155d037f36f671f7",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r14_python", type=Path)
    parser.add_argument("pairs", type=int)
    parser.add_argument(
        "--warm-pairs",
        type=int,
        default=0,
        help="Time unmodified warm reads before the independent edits",
    )
    parser.add_argument(
        "--deletions",
        action="store_true",
        help="Drop df-topgen and wcel separately from set.mm",
    )
    parser.add_argument(
        "corpus",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parent / "corpus",
        help="Directory containing the pinned set.mm or #5436 before.mm and after.mm",
    )
    args = parser.parse_args()
    baseline = args.r14_python.absolute()
    count = args.pairs
    if count < 1 or args.warm_pairs < 0:
        parser.error("Provide a positive pair count")
    versions = [("r14", baseline), ("r15", Path(sys.executable))]
    corpus = args.corpus
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        entry = root / "set.mm"
        shutil.copyfile(corpus / ("set.mm" if args.deletions else "before.mm"), entry)
        before = [
            measure(python, entry, f"{v}-cold", 0, True, f"before-{v}")
            for v, python in versions
        ]
        assert before[0] == before[1]
        for i in range(1, args.warm_pairs + 1):
            versions.reverse()
            for v, python in versions:
                report = measure(python, entry, f"{v}-warm", i, True, f"before-{v}")
                assert report == before[0]
        for phase in list(_ERRORS) if args.deletions else ["edit"]:
            if args.deletions:
                data = (corpus / "set.mm").read_bytes()
                declaration = _DECLARATIONS[phase]
                assert data.count(declaration) == 1
                entry.write_bytes(data.replace(declaration, b""))
                del data
            else:
                shutil.copyfile(corpus / "after.mm", entry)
            expected = None
            for i in range(1, count + 1):
                versions.reverse()
                for v, python in versions:
                    shutil.copytree(root / f"before-{v}", root / "trial")
                    report = measure(
                        python,
                        entry,
                        f"{v}-{phase}",
                        i,
                        True,
                        "trial",
                        error_digest=_ERRORS.get(phase),
                    )
                    if expected is not None:
                        assert report == expected
                    expected = report
                    shutil.rmtree(root / "trial")


if __name__ == "__main__":
    main()
