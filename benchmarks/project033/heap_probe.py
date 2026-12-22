"""Instrument an isolated copy of the R19 or R20 research driver. No timed runs."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def insert(path: Path, marker: str, code: str) -> None:
    src = path.read_text()
    if src.count(marker) != 1:
        raise ValueError(f"Missing or ambiguous heap probe at {marker!r}")
    path.write_text(src.replace(marker, code + marker))


def instrument(src: Path) -> None:
    shutil.copyfile(Path(__file__).with_suffix(".rs"), src / "heap_probe.rs")
    insert(src / "lib.rs", "mod lexer;", "pub mod heap_probe;\n")
    driver = src / "bin" / "resident.rs"
    insert(
        driver,
        "let targets: Vec",
        """
        if line == "__drop__" {
            drop(session);
            let live = skfd_analysis_baseline::heap_probe::finish()[5];
            let rss = memory()?.0;
            eprintln!(r#"{{"live_bytes":{live},"rss_kib":{rss}}}"#);
            break;
        }
        """,
    )
    insert(
        driver, "let start = Instant", "skfd_analysis_baseline::heap_probe::start();\n"
    )
    insert(
        driver,
        "let wall = start",
        "let heap = skfd_analysis_baseline::heap_probe::finish();\n",
    )
    insert(driver, '"counts":{counters}', '"heap":{heap:?},')
    if (src / "rows.rs").exists():
        with (src / "rows.rs").open("a") as f:
            f.write(
                "impl<T> Rows<T> { pub(crate) fn capacity(&self) -> usize { self.storage.capacity() } }\n"
            )
    session = src / "parse" / "resident.rs"
    insert(session, "let limit = text.len()", "crate::heap_probe::mark(1);\n")
    insert(
        session,
        "drop(pass.old);",
        """
        crate::heap_probe::mark(2);
        crate::heap_probe::record(7, pass.old.text.capacity() + text.capacity());
        crate::heap_probe::record(8,
            (pass.old.decls.capacity() + state.facts.declarations.capacity()) * mem::size_of::<Declaration>()
            + (pass.old.hyps.capacity() + state.facts.hypotheses.capacity()) * mem::size_of::<Hypothesis>());
        crate::heap_probe::record(9, (pass.mapping.hypotheses.capacity() + pass.mapping.calls.capacity()) * mem::size_of::<Row>());
        """,
    )
    insert(session, "matches(&mut state.facts);", "crate::heap_probe::mark(3);\n")
    insert(session, "let parsed = Instant::now();", "crate::heap_probe::mark(4);\n")


def build(native: Path, dest: Path) -> None:
    # Start Cargo in the original crate to inherit any offline source replacement.
    with tempfile.TemporaryDirectory() as folder:
        box = Path(folder)
        for name in ("Cargo.toml", "Cargo.lock"):
            shutil.copyfile(native / name, box / name)
        shutil.copytree(native / "src", box / "src")
        instrument(box / "src")
        subprocess.run(
            [
                "cargo",
                "build",
                "--release",
                "--offline",
                "--locked",
                "--bin",
                "resident",
                "--manifest-path",
                str(box / "Cargo.toml"),
            ],
            env={**os.environ, "CARGO_TARGET_DIR": str(box / "build")},
            cwd=native,
            check=True,
        )
        shutil.copy2(box / "build" / "release" / "resident", dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    build(args.native, args.dest)
