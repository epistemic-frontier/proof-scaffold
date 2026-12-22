"""Compare complete reader lists with an independent visibility interval model."""

from __future__ import annotations

import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from skfd.analysis import AnalysisCache
from skfd.interop.static_blocks import StaticBlocks
from skfd.interop.style import Analysis

# The four sites lie at depths 1, 2, 1 and 0. A local hypothesis at
# site 1, for example, is already unavailable at site 2.
_STOP = (3, 2, 3, 4)
_READS = ("xy", "zx", "yzxy", "yxzy")


def trial(choices: tuple[int, ...]) -> tuple[str, list[tuple[str, str]]]:
    sites = [""] * 4
    visible: dict[str, range] = {}
    for name, choice in zip("xyz", choices, strict=True):
        slot = choice % 4
        if choice == 8:
            visible[name] = range(0)
        else:
            op = "$a" if choice < 4 else "$e"
            sites[slot] += f"{name} {op} T $. "
            visible[name] = range(slot, 4 if op == "$a" else _STOP[slot])
    errors = []
    for i, refs in enumerate(_READS):
        for ref in refs:
            if i not in visible[ref]:
                errors.append(("pqrs"[i], ref))
                break
    body = (
        "$c T $. a $a T $. ${ "
        + sites[0]
        + "p $p T $= x y $. ${ "
        + sites[1]
        + "q $p T $= ( a z x ) A $. $} "
        + sites[2]
        + "r $p T $= y z x y $. $} "
        + sites[3]
        + "s $p T $= ( a y x z y ) A $. t $p T $= a $."
    )
    # Exercise production block thresholds while keeping all five proofs together.
    return body.rjust(18_000) + "\n", errors


def main() -> None:
    original = StaticBlocks.references
    calls: list[str] = []
    counts: Counter[int] = Counter()

    def observe(owner: StaticBlocks, names: list[str]) -> None:
        calls.append(sys._getframe(1).f_locals["label"])
        original(owner, names)

    with TemporaryDirectory() as tmp, patch.object(StaticBlocks, "references", observe):
        root = Path(tmp)
        src = root / "sweep.mm"
        cache = AnalysisCache(root / "cache")
        # The first case has all three declarations before the first use.
        for i, choices in enumerate(product(range(9), repeat=3)):
            text, errors = trial(choices)
            src.write_text(text)
            calls.clear()
            a = Analysis(root, review=True, review_rules=("RV003",))
            b = Analysis(root, review=True, review_rules=("RV003",), cache=cache)
            for run in (a, b):
                run.metamath(src, root, [], {}, True)
                assert [(x.code, x.line, x.message) for x in run.issues] == [
                    ("MM005", 1, f"{name} uses unknown or inactive label '{ref}'")
                    for name, ref in errors
                ], choices
            assert a.reports == b.reports and bool(b.reports) == (not errors)
            assert calls == (
                [name for name, _ in errors] if i else list("pqrst")
            ), choices
            counts[len(errors)] += 1
        stats = cache.stats
        assert stats.static_reader_hits == 728 and not stats.errors
        assert stats.static_proofs_checked == 5 and stats.static_proofs_indexed == 5
        assert stats.static_proofs_rebound == sum(k * v for k, v in counts.items())
        print(
            json.dumps(
                dict(
                    cases=counts.total(),
                    errors_per_case=dict(sorted(counts.items())),
                    reader_hits=stats.static_reader_hits,
                    rebound=stats.static_proofs_rebound,
                    guarded=stats.static_proofs_guarded,
                )
            )
        )


if __name__ == "__main__":
    main()
