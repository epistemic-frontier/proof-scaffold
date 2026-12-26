"""Cross-check every set.mm / iset.mm usage pair against Metamath C at one revision."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REV = "633dcff125972c61cb066e9ffc226895db38858c"
EXPECTED: dict[str, tuple[int, int, int, set[tuple[str, str]]]] = {
    "set.mm": (48698, 1254, 3547, {("axregszf", "df-clab"), ("axregszf", "df-cleq")}),
    "iset.mm": (16615, 73, 209, {("eqabcbw", "df-clel"), ("ab0w", "df-clel")}),
    "nf.mm": (5976, 0, 0, set()),
}


def check(source: Path, mm: Path, *, repaired: bool = False) -> None:
    proofs, n, total, expected = EXPECTED[source.name]
    if repaired:
        assert source.name == "iset.mm"
        expected = set()
    text = source.read_text(encoding="utf-8")
    # Independent extraction specific to these pinned files. Only safe label
    # tokens may enter a verifier command. Keep the exact count as a control.
    pairs: set[tuple[str, str]] = set()
    for match in re.finditer(r"\$\(\s+\$j\s+usage\s+(.*?)\s+\$\)", text, re.DOTALL):
        k, *names = re.findall(r"'([a-zA-Z0-9_.-]+)'", match[1])
        pairs.update((k, name) for name in names)
    labels = sorted({k for k, _ in pairs})
    assert len(labels) == n and len(pairs) == total
    report = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "skfd.cli",
                "lint",
                "--review-usage",
                "--json",
                str(source),
            ]
        )
    )
    (r,) = report["review"]
    assert report["ok"] and not r["skipped"]
    assert r["theorems"] == proofs
    assert r["usage_checks"]["checked_pairs"] == total
    assert r["usage_checks"]["violations"] == len(expected)
    for f in r["findings"]:
        route = f["evidence"]["path"]
        assert (route[0], route[-1]) == (f["label"], f["evidence"]["forbidden"])
        assert [s["label"] for s in f["evidence"]["path_sites"]] == route
    assert r["usage_checks"]["commands"] == n
    assert all(f["code"] == "RV026" for f in r["findings"])
    flagged = {(f["label"], f["evidence"]["forbidden"]) for f in r["findings"]}
    commands = [
        "set scroll continuous",
        "read " + source.name,
        *(f"show trace_back {k} /axioms" for k in labels),
        "verify proof *",
        "exit",
    ]
    log = subprocess.check_output(
        [str(mm), *commands],
        cwd=source.parent,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=480,
    )
    assert "?" not in log and "All proofs in the database were verified" in log, log[
        -1200:
    ]
    by_label: dict[str, set[str]] = {}
    for block in log.split("MM> show trace_back ")[1:]:
        k = block.split()[0]
        by_label[k] = set(block.split("statements):", 1)[1].split("MM>", 1)[0].split())
    assert sorted(by_label) == labels
    oracle = {(k, name) for k, name in pairs if name in by_label[k]}
    assert oracle == flagged == expected, (oracle ^ flagged, oracle ^ expected)
    print(
        source.name,
        n,
        "commands,",
        total,
        "pairs,",
        sorted(oracle),
        proofs,
        "proofs verified",
        flush=True,
    )


def check_advice(root: Path, mm: Path) -> None:
    from skfd.analysis import Fact, analyze
    from skfd.analysis.advice import advise
    from skfd.analysis.impact import support

    facts = {Fact.CALLS, Fact.DIRECTIVES, Fact.DESCRIPTIONS}
    donor = root / "set.mm"
    negative = advise(analyze(donor, requested=facts))
    assert not negative.proposals and not negative.truncated
    assert {(c.target, c.forbidden) for c in negative.conflicts} == EXPECTED["set.mm"][
        3
    ]
    assert all(
        set(c.first_hops) == {"n0", "disj1"} and "axregscl" in c.guarded_helpers
        for c in negative.conflicts
    )
    assert any(
        r.origin == "zfregs" and len(r.forbidden) == 12 for r in negative.rejected
    )
    print("set.mm rejects zfregs. No repair found in bounded search.", flush=True)

    target = root / "iset.mm"
    before = analyze(target, requested=facts)
    original = target.read_text(encoding="utf-8")
    base = support(
        before, tuple(k for k, d in before.declarations.items() if d.kind == "$a")
    )
    report = advise(before, donor)
    assert not report.truncated
    assert {p.bridge[-1] for p in report.proposals} == {"sbie", "sbiev"}
    for p in report.proposals:
        assert p.site.label == "eqabbw" and set(p.resolves) == EXPECTED["iset.mm"][3]
        start = original.index("$=", original.index("eqabbw $p ")) + 2
        end = original.index("$.", start)
        target.write_text(
            original[:start] + " " + p.proof + " " + original[end:], encoding="utf-8"
        )
        after = analyze(target, requested={Fact.CALLS})
        assert list(before.declarations) == list(after.declarations)
        assert all(before.contract(k) == after.contract(k) for k in base.masks)
        fresh = support(after, base.labels)
        assert all(not bits & ~base.masks[k] for k, bits in fresh.masks.items())
        assert {k for k in base.masks if fresh.masks[k] != base.masks[k]} == {
            "eqabbw",
            "eqabcbw",
            "ab0w",
        }
        print(
            f"iset.mm via {p.bridge[-1]} removes {len(p.removes)} $a labels from eqabbw"
        )
        check(target, mm, repaired=True)


def main(repo: Path, mm: Path, *, advice: bool = False) -> None:
    with tempfile.TemporaryDirectory() as d:
        for name in EXPECTED:
            path = Path(d, name)
            with path.open("wb") as out:
                subprocess.run(
                    ["git", "-C", str(repo), "show", REV + ":" + name],
                    stdout=out,
                    check=True,
                )
            check(path, mm)
            if not advice:
                path.unlink()
        if advice:
            check_advice(Path(d), mm)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("mm", type=Path)
    parser.add_argument("--advice", action="store_true")
    args = parser.parse_args()
    main(args.repo.resolve(), args.mm.resolve(), advice=args.advice)
