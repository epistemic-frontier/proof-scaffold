"""Replay the staged Project 030 blind trial, opening one commitment at a time."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from typing import TYPE_CHECKING
from skfd.proof.agent_handoff import Handoff, _unique, publish
from skfd.proof.workspace import ProofWorkspace

# Project 030 scripts are checked as top-level modules and can also run with -m.
if TYPE_CHECKING or not __package__:
    import lemma_discovery as d
else:
    from . import lemma_discovery as d

TRIAL = Path(__file__).with_name("blind")
MP = d.catalog(0)[1][0]
CATALOG = d.catalog(2)[1]
PILOT = tuple(r for r in CATALOG if r.word in {"xyK@S@@", "xyS@@"})


def _object(data: bytes) -> dict[str, object]:
    obj = json.loads(data, object_pairs_hook=_unique)
    if not isinstance(obj, dict):
        raise ValueError("expected an object")
    return obj


def _open(root: Path, name: str) -> dict[str, object]:
    sealed = _object((root / "commitment.json").read_bytes())
    filename = f"{name}.json"
    data = (root / filename).read_bytes()
    if d._sha(data) != sealed[filename]:
        raise ValueError(f"wrong opening for {name}")
    obj = _object(data)
    nonce = obj.pop("nonce", None)
    if not isinstance(nonce, str) or not re.fullmatch("[0-9a-f]{64}", nonce):
        raise ValueError("invalid nonce")
    return obj


def _term(raw: object) -> d.Term:
    if isinstance(raw, str) and len(raw) == 1 and raw in d.ATOMS:
        return raw
    if isinstance(raw, list) and len(raw) == 2:
        return _term(raw[0]), _term(raw[1])
    raise ValueError("expected an atom or binary implication")


@dataclass(frozen=True)
class Question:
    name: str
    premises: tuple[d.Term, ...]
    goal: d.Term

    @classmethod
    def load(cls, root: Path, name: str) -> Question:
        data = _open(root, name)
        if data.keys() != {"premises", "goal"}:
            raise ValueError("unexpected question fields")
        terms, goal = data["premises"], _term(data["goal"])
        if not isinstance(terms, list) or len(terms) != {"A": 3, "B": 4}[name]:
            raise ValueError("wrong premise count")
        if not isinstance(goal, tuple):
            raise ValueError("expected implication goal")
        return cls(name, tuple(map(_term, terms)), goal)

    def solve(self, rules: tuple[d.Rule, ...]) -> list[d.Plan]:
        return d.plans(self.name, self.premises, self.goal, rules)

    def deletions(self) -> dict[str, list[str]]:
        """List true atoms of a classical countermodel for each missing premise."""
        atoms = sorted(
            set("".join(map(d.formula, (*self.premises, self.goal)))) & set(d.ATOMS)
        )

        def holds(t: d.Term, true: set[str]) -> bool:
            if isinstance(t, tuple):
                return not holds(t[0], true) or holds(t[1], true)
            return t in true

        witnesses: dict[str, list[str]] = {}
        for bits in product((False, True), repeat=len(atoms)):
            true = {a for a, b in zip(atoms, bits, strict=True) if b}
            if not holds(self.goal, true):
                missing = [
                    i for i, t in enumerate(self.premises, 1) if not holds(t, true)
                ]
                if len(missing) == 1:
                    witnesses.setdefault(str(missing[0]), sorted(true))
        return witnesses


def _contract(rule: d.Rule) -> list[object]:
    def encode(t: d.Term) -> object:
        if isinstance(t, tuple):
            return [encode(t[0]), encode(t[1])]
        return d.formula(t)

    return [encode(t) for t in (*rule.inputs, rule.output)]


def _tree(plan: d.Plan, names: dict[str, str]) -> object:
    # Read just the binary call tree from a normal planner derivation.
    stack: list[object] = []
    for token in plan.modular:
        if token in names:
            right, left = stack.pop(), stack.pop()
            stack.append([names[token], left, right])
        elif "." in token:
            stack.append(int(token.split(".")[1]))
    (result,) = stack
    return result


def submitted(root: Path, a: Question) -> tuple[dict[str, d.Rule], d.Plan]:
    proposal = _object((root / "planner.json").read_bytes())
    proofs = _object((root / "proofs.json").read_bytes())
    rules = proposal.get("rules")
    if (
        proposal.keys() != {"rules", "tree"}
        or not isinstance(rules, dict)
        or rules.keys() != proofs.keys()
        or rules.keys() not in ({"h1"}, {"h1", "h2"})
    ):
        raise ValueError("expected one proof per proposed lemma")
    chosen: dict[str, d.Rule] = {}
    for name, word in proofs.items():
        if not isinstance(word, str) or not re.fullmatch("[xyKS@]{5,7}", word):
            raise ValueError("invalid lemma word")
        if (
            word.count("K") + word.count("S") > 2
            or word.replace("K", "").replace("S", "").replace("@", "") != "xy"
        ):
            raise ValueError("invalid lemma leaves")
        try:
            rule = d._infer(word)
        except (ValueError, IndexError, d._Clash) as exc:
            raise ValueError("malformed or ill-typed lemma") from exc
        if (
            rule is None
            or rules[name] != _contract(rule)
            or (rule.inputs, rule.output) == (MP.inputs, MP.output)
        ):
            raise ValueError("proof does not establish the proposed principal contract")
        if any(
            (r.inputs, r.output) == (rule.inputs, rule.output) for r in chosen.values()
        ):
            raise ValueError("duplicate lemma")
        chosen[name] = rule
    names = {MP.label: "mp", **{r.label: k for k, r in chosen.items()}}
    for plan in a.solve((MP, *chosen.values())):
        if set(plan.calls) - {MP} == set(chosen.values()) and json.dumps(
            _tree(plan, names)
        ) == json.dumps(proposal["tree"]):
            return chosen, plan
    raise ValueError("the submitted tree does not solve A with those rules")


def _exports(questions: tuple[Question, ...]) -> str:
    # Derive the audit boundary only from the opened questions, never the solver.
    lines = ["$c wff |- ( -> ) $.", "$v " + " ".join(d.ATOMS) + " $."]
    lines.extend(f"w{x} $f wff {x} $." for x in d.ATOMS)
    for q in questions:
        lines.append("${")
        for i, premise in enumerate(q.premises, 1):
            lines.append(f"{q.name}.{i} $e |- {d.formula(premise)} $.")
        lines.extend((f"{q.name} $a |- {d.formula(q.goal)} $.", "$}"))
    return "\n".join(lines) + "\n"


def _verify(out: Path, name: str, data: bytes, exports: str, knife: Path) -> str:
    (out / f"{name}.mm").write_bytes(data)
    workspace = ProofWorkspace(data, verified_sha256=d._sha(data), helpers={})
    workspace.verify_full(
        knife=knife,
        approved_axioms=(d.POLICY / "axioms.policy").read_text(),
        expected_exports=exports,
        record_path=out / f"{name}-verification.json",
    )
    return d._sha(data)


def _release(
    out: Path, knife: Path, selected: dict[Question, d.Plan], frozen: tuple[d.Rule, ...]
) -> dict[str, object]:
    out.mkdir()
    exports = _exports(tuple(selected))
    (out / "exports.policy").write_text(exports, encoding="utf-8")
    (out / "axioms.policy").write_bytes((d.POLICY / "axioms.policy").read_bytes())
    inline = "".join(
        d._theorem(q.name, q.premises, p.result, p.inline) for q, p in selected.items()
    )
    expanded_hash = _verify(
        out, "inline", (d._database(()) + inline).encode(), exports, knife
    )

    # MP is a primitive, not a billed lemma or a second declaration.
    seed = (d._database(frozen) + inline).encode()
    (out / "seed.mm").write_bytes(seed)
    targets = {
        q.name: sorted({r.label for r in p.calls if r != MP})
        for q, p in selected.items()
    }
    task = out / "task.json"
    d._write(
        task,
        {
            "schema": "skfd.agent-task.v1",
            "base": "seed.mm",
            "base_sha256": d._sha(seed),
            "approved_axioms": "axioms.policy",
            "expected_exports": "exports.policy",
            "targets": {
                name: [*labels, "ax-1", "ax-2", "mp"]
                for name, labels in targets.items()
            },
            "required_references": targets,
            "forbidden_references": {name: ["ax-1", "ax-2"] for name in targets},
        },
    )
    publish(Handoff.load(task), knife, out / "packets")
    replies = []
    for q, plan in selected.items():
        packet = json.loads((out / "packets" / f"{q.name}.json").read_bytes())
        labels = ["mp" if t == MP.label else t for t in plan.modular]
        reply = packet["response_template"] | {"proof": labels}
        replies.append(json.dumps(reply, sort_keys=True).encode())
    publish(Handoff.load(task), knife, out / "final", responses=reversed(replies))
    helper_cost = sum(len(r.proof()) for r in frozen)
    return {
        "inline_sha256": expanded_hash,
        "modular_sha256": d._sha((out / "final/artifact.mm").read_bytes()),
        "inline_labels": sum(len(p.inline) for p in selected.values()),
        "helper_labels": helper_cost,
        "caller_labels": {q.name: len(p.modular) for q, p in selected.items()},
        "modular_including_helpers": helper_cost
        + sum(len(p.modular) for p in selected.values()),
    }


def _score(
    q: Question,
    rules: dict[str, d.Rule],
    automatic: tuple[d.Rule, ...],
    plan: d.Plan | None,
) -> dict[str, object]:
    frozen = tuple(rules.values())
    names = {MP.label: "mp", **{r.label: k for k, r in rules.items()}}
    return {
        "plans": {
            "mp": len(q.solve((MP,))),
            "pilot_plus_mp": len(q.solve((MP, *PILOT))),
            "frozen_plus_mp": len(q.solve((MP, *frozen))),
            "automatic_plus_mp": len(q.solve((MP, *automatic))),
            "full": len(q.solve(CATALOG)),
            "remove_from_frozen": {
                k: len(q.solve((MP, *(r for r in frozen if r != rule))))
                for k, rule in rules.items()
            },
        },
        "countermodels_true_atoms": q.deletions(),
        "tree": _tree(plan, names) if plan else None,
        "steps": [s.replace(MP.label + " ", "mp ") for s in plan.steps] if plan else [],
    }


def _match(root: Path, out: Path, name: str) -> None:
    if (root / name).read_bytes() != (out / name).read_bytes():
        raise ValueError(f"replay differs from {name}")


def _run(root: Path, out: Path, knife: Path, stage: str) -> None:
    a = Question.load(root, "A")
    rules, first = submitted(root, a)
    frozen = tuple(rules.values())
    best = a.solve(CATALOG)[0]
    automatic = tuple(dict.fromkeys(r for r in best.calls if r != MP))
    d._write(
        out / "freeze.json",
        {
            "inputs": {
                n: d._sha((root / n).read_bytes())
                for n in ("commitment.json", "A.json", "planner.json", "proofs.json")
            },
            "lemmas": {k: r.label for k, r in rules.items()},
            "automatic": [r.label for r in automatic],
            "A": _score(a, rules, automatic, first),
            "proofs": _release(out / "A", knife, {a: first}, frozen),
        },
    )
    if stage == "freeze":
        return
    _match(root, out, "freeze.json")

    b = Question.load(root, "B")
    candidates = b.solve((MP, *frozen))
    selected = candidates[0] if candidates else None
    d._write(
        out / "prediction.json",
        {
            "freeze_sha256": d._sha((out / "freeze.json").read_bytes()),
            "B_sha256": d._sha((root / "B.json").read_bytes()),
            "B": _score(b, rules, automatic, selected),
            "proofs": _release(out / "AB", knife, {a: first, b: selected}, frozen)
            if selected and set(selected.calls) - {MP}
            else None,
        },
    )


def run(out: Path, knife: Path, stage: str, *, root: Path = TRIAL) -> None:
    if stage not in ("freeze", "predict"):
        raise ValueError("unknown trial stage")
    if out.exists() or out.is_symlink():
        raise ValueError("choose a new output directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        target = Path(tmp) / "trial"
        target.mkdir()
        _run(root, target, knife, stage)
        target.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["freeze", "predict"])
    parser.add_argument("--knife", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.out, args.knife, args.stage)
