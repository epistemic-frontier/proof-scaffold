"""Audit the fixed prediction separately from the exploratory decomposition analysis."""

from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

if TYPE_CHECKING or not __package__:
    import blind_trial as trial
    import lemma_discovery as d
else:
    from . import blind_trial as trial
    from . import lemma_discovery as d


def _word(name: str, proof: d.RPN) -> str:
    """Project a checked inline proof to its numbered applicative term."""
    tokens = {"ax-1": "K", "ax-2": "S", "mp": "@"}
    return "".join(
        t.removeprefix(name + ".") if t.startswith(name + ".") else tokens[t]
        for t in proof
        if not t.startswith("w")
    )


def _diagnose(root: Path, out: Path, knife: Path) -> None:
    # Finish the original prediction without letting the extra controls affect it.
    trial.run(out / "primary", knife, "predict", root=root)
    trial._match(root, out / "primary", "prediction.json")
    a, b = (trial.Question.load(root, name) for name in "AB")
    lemmas, first = trial.submitted(root, a)
    vocabulary = (*trial.PILOT, *lemmas.values())
    controls = [
        {
            "rules": [r.label for r in subset],
            "plans": len(b.solve((trial.MP, *subset))),
        }
        for n in range(len(vocabulary) + 1)
        for subset in combinations(vocabulary, n)
    ]
    plans = b.solve(trial.CATALOG)
    rows = []
    for i, plan in enumerate(plans, 1):
        helpers = tuple(
            dict.fromkeys(r for r in first.calls + plan.calls if r != trial.MP)
        )
        costs = trial._release(
            out / f"alternative-{i}", knife, {a: first, b: plan}, helpers
        )
        rows.append(
            {
                "tree": trial._tree(plan, {r.label: r.label for r in trial.CATALOG}),
                "steps": plan.steps,
                "B_inline_word": _word("B", plan.inline),
                "B_inline_labels": len(plan.inline),
                "proofs": costs,
            }
        )
    d._write(
        out / "diagnosis.json",
        {
            "prediction_sha256": d._sha((root / "prediction.json").read_bytes()),
            "A_inline_word": _word("A", first.inline),
            "B_subsets_plus_mp": controls,
            "B_full_plans": rows,
            "B_distinct_expanded_proofs": len({p.inline for p in plans}),
            "B_full_without_each_rule": {
                r.label: len(
                    b.solve(tuple(other for other in trial.CATALOG if other != r))
                )
                for r in vocabulary
            },
        },
    )


def run(out: Path, knife: Path, *, root: Path = trial.TRIAL) -> None:
    if out.exists() or out.is_symlink():
        raise ValueError("choose a new output directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        target = Path(tmp) / "audit"
        target.mkdir()
        _diagnose(root, target, knife)
        target.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--knife", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.out, args.knife)
