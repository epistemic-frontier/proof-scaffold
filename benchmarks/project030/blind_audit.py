"""Audit the fixed prediction separately from the exploratory decomposition analysis."""

from __future__ import annotations

import argparse
import json
from itertools import combinations, count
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


def _reference(q: trial.Question, word: object) -> d.RPN:
    """Elaborate the setter's term without looking up plans or learned rules."""
    if not isinstance(word, str):
        raise ValueError("expected a postfix reference")
    inputs = {str(i): t for i, t in enumerate(q.premises, 1)}
    stack: list[tuple[d.Term, tuple[d.Term, ...]]] = []
    fresh = count()
    values: dict[int, d.Term] = {}
    try:
        for token in word:
            if token in inputs:
                stack.append((inputs.pop(token), (f"{q.name}.{token}",)))
            elif token == "K":
                a, b = next(fresh), next(fresh)
                stack.append(((a, (b, a)), (a, b, "ax-1")))
            elif token == "S":
                a, b, c = next(fresh), next(fresh), next(fresh)
                stack.append((((a, (b, c)), ((a, b), (a, c))), (a, b, c, "ax-2")))
            elif token == "@" and len(stack) >= 2:
                arrow, right = stack.pop()
                arg, left = stack.pop()
                result = next(fresh)
                d._unify(arrow, (arg, result), values)
                stack.append((result, (arg, result) + left + right + ("mp",)))
            else:
                raise ValueError("invalid reference step or repeated premise")
        if inputs or len(stack) != 1:
            raise ValueError("incomplete reference")
        conclusion, witness = stack[0]
        d._unify(conclusion, q.goal, values)
    except d._Clash as exc:
        raise ValueError("ill-typed reference") from exc
    labels: list[str] = []
    for item in witness:
        if isinstance(item, str):
            labels.append(item)
        else:
            resolved = d._resolve(item, values)
            if tuple(d._vars(resolved)):
                raise ValueError("undetermined reference substitution")
            labels.extend(d._syntax(resolved))
    return tuple(labels)


def _reveal(root: Path, out: Path, knife: Path) -> None:
    trial._match(root, out, "diagnosis.json")
    key = trial._open(root, "key")
    if key.keys() != {"A", "B"}:
        raise ValueError("expected two references")
    salts = set()
    for name in ("A", "B", "key"):
        data = (root / f"{name}.json").read_bytes()
        opened = trial._object(data)
        if json.dumps(opened, sort_keys=True, separators=(",", ":")).encode() != data:
            raise ValueError("noncanonical opening")
        salts.add(opened["nonce"])
    if len(salts) != 3:
        raise ValueError("nonce reuse")
    questions = tuple(trial.Question.load(root, name) for name in "AB")
    body = "".join(
        d._theorem(q.name, q.premises, q.goal, _reference(q, key[q.name]))
        for q in questions
    )
    reference_hash = trial._verify(
        out,
        "reference",
        (d._database(()) + body).encode(),
        trial._exports(questions),
        knife,
    )
    valid = all(
        len(q.deletions()) == len(q.premises) and not q.solve((trial.MP,))
        for q in questions
    )
    prediction = trial._object((out / "primary/prediction.json").read_bytes())
    transferred = prediction["proofs"] is not None
    d._write(
        out / "reveal.json",
        {
            "key_sha256": d._sha((root / "key.json").read_bytes()),
            "diagnosis_sha256": d._sha((out / "diagnosis.json").read_bytes()),
            "reference_sha256": reference_hash,
            "identical_expansions": sorted(
                p.parent.name
                for p in out.glob("alternative-*/inline.mm")
                if d._sha(p.read_bytes()) == reference_hash
            ),
            "challenge_valid": valid,
            "primary_outcome": ("transfer" if transferred else "no_transfer")
            if valid
            else "invalid",
        },
    )


def run(
    out: Path, knife: Path, *, root: Path = trial.TRIAL, reveal: bool = False
) -> None:
    if out.exists() or out.is_symlink():
        raise ValueError("choose a new output directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        target = Path(tmp) / "audit"
        target.mkdir()
        _diagnose(root, target, knife)
        if reveal:
            _reveal(root, target, knife)
        target.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--knife", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--reveal", action="store_true", help="open and verify the reference key last"
    )
    args = parser.parse_args()
    run(args.out, args.knife, reveal=args.reveal)
