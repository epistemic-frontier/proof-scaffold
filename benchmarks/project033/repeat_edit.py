"""Repeat a real edit, restoring each version's original cache outside timing."""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from replay import measure


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r8_python", type=Path)
    parser.add_argument("pairs", type=int)
    parser.add_argument(
        "corpus",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parent / "corpus",
        help="Directory containing the pinned #5436 before.mm and after.mm",
    )
    args = parser.parse_args()
    baseline = args.r8_python.absolute()
    count = args.pairs
    if count < 1:
        parser.error("Provide a positive pair count")
    versions = [("r8", baseline), ("r9", Path(sys.executable))]
    corpus = args.corpus
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        entry = root / "set.mm"
        shutil.copyfile(corpus / "before.mm", entry)
        before = [
            measure(python, entry, f"{v}-cold", 0, True, f"before-{v}")
            for v, python in versions
        ]
        assert before[0] == before[1]
        shutil.copyfile(corpus / "after.mm", entry)
        expected = None
        for i in range(1, count + 1):
            versions.reverse()
            for v, python in versions:
                shutil.copytree(root / f"before-{v}", root / "trial")
                report = measure(python, entry, f"{v}-edit", i, True, "trial")
                if expected is not None:
                    assert report == expected
                expected = report
                shutil.rmtree(root / "trial")


if __name__ == "__main__":
    main()
