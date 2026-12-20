"""Bounded discovery of two-premise rules in the implicational fragment.

Enumerate proof terms before seeing a goal. Infer their principal types,
then search for exact partitions of the premises. Check the inferred rules
and a separate reuse problem with the existing Project 030 release path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from itertools import count, permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypeAlias

from skfd.proof.agent_handoff import Handoff, publish
from skfd.proof.workspace import ProofWorkspace

# Integers are type variables. Strings in a goal are rigid atoms.
Term: TypeAlias = int | str | tuple["Term", "Term"]
RPN: TypeAlias = tuple[str, ...]
ATOMS = "pqrstuvwxyz"
POLICY = Path(__file__).with_name("discovery")
DIAMOND: tuple[Term, ...] = (("p", "q"), ("p", "r"), ("q", ("r", "s")))
RELAY: tuple[Term, ...] = (("p", "q"), ("q", "r"), ("p", "s"), ("r", ("s", "t")))


def _vars(term: Term) -> Iterator[int]:
    if isinstance(term, int):
        yield term
    elif isinstance(term, tuple):
        yield from _vars(term[0])
        yield from _vars(term[1])


def _resolve(term: Term, values: dict[int, Term]) -> Term:
    if isinstance(term, tuple):
        return _resolve(term[0], values), _resolve(term[1], values)
    if isinstance(term, int) and term in values:
        return _resolve(values[term], values)
    return term


class _Clash(Exception):
    pass


def _unify(left: Term, right: Term, values: dict[int, Term]) -> None:
    left, right = _resolve(left, values), _resolve(right, values)
    if left == right:
        return
    if isinstance(left, int) and left not in _vars(right):
        values[left] = right
    elif isinstance(right, int) and right not in _vars(left):
        values[right] = left
    elif isinstance(left, tuple) and isinstance(right, tuple):
        _unify(left[0], right[0], values)
        _unify(left[1], right[1], values)
    else:
        raise _Clash


def formula(term: Term) -> str:
    if isinstance(term, tuple):
        return f"( {formula(term[0])} -> {formula(term[1])} )"
    return ATOMS[term] if isinstance(term, int) else term


def _syntax(term: Term) -> RPN:
    if isinstance(term, tuple):
        return _syntax(term[0]) + _syntax(term[1]) + ("wi",)
    return ("w" + formula(term),)


@dataclass(frozen=True)
class Rule:
    word: str
    inputs: tuple[Term, Term]
    output: Term
    # Integers and pairs are syntax subproofs, strings are literal labels.
    witness: tuple[Term, ...]

    @property
    def label(self) -> str:
        return "cut-" + self.word.replace("@", "a")

    def expand(self, values: dict[int, Term], x: RPN, y: RPN) -> RPN:
        tokens: list[str] = []
        for item in self.witness:
            if isinstance(item, str):
                tokens.extend(x if item == "x" else y if item == "y" else (item,))
            else:
                tokens.extend(_syntax(_resolve(item, values)))
        return tuple(tokens)

    def proof(self) -> RPN:
        return self.expand({}, (self.label + ".1",), (self.label + ".2",))


def _infer(word: str) -> Rule | None:
    # x and y have unknown types 0 and 1. Each axiom gets fresh variables.
    fresh = count(2)
    values: dict[int, Term] = {}
    stack: list[tuple[Term, tuple[Term, ...]]] = []
    for token in word:
        if token in "xy":
            stack.append(("xy".index(token), (token,)))
        elif token == "K":
            a, b = next(fresh), next(fresh)
            stack.append(((a, (b, a)), (a, b, "ax-1")))
        elif token == "S":
            a, b, c = next(fresh), next(fresh), next(fresh)
            stack.append((((a, (b, c)), ((a, b), (a, c))), (a, b, c, "ax-2")))
        elif token == "@":
            # Argument first, then implication, as in the Metamath mp frame.
            fn, fn_proof = stack.pop()
            arg, arg_proof = stack.pop()
            result = next(fresh)
            _unify(fn, (arg, result), values)
            stack.append((result, (arg, result) + arg_proof + fn_proof + ("mp",)))
        else:
            raise ValueError(f"unexpected token {token}")
    ((output, witness),) = stack
    left, right = _resolve(0, values), _resolve(1, values)
    output = _resolve(output, values)
    if output in (left, right):
        return None
    indices = {v: i for i, v in enumerate(dict.fromkeys(_vars((left, right))))}

    def rename(t: Term) -> Term:
        if isinstance(t, tuple):
            return rename(t[0]), rename(t[1])
        return indices[t] if isinstance(t, int) else t

    # No guessing an instantiation for a variable absent from the inputs.
    proof = tuple(_resolve(t, values) for t in witness)
    if any(v not in indices for t in (output, *proof) for v in _vars(t)):
        return None
    return Rule(
        word, (rename(left), rename(right)), rename(output), tuple(map(rename, proof))
    )


def _trees(leaves: tuple[str, ...]) -> Iterator[str]:
    if len(leaves) == 1:
        yield leaves[0]
    for split in range(1, len(leaves)):
        for left in _trees(leaves[:split]):
            for right in _trees(leaves[split:]):
                yield left + right + "@"


def catalog(limit: int) -> tuple[int, tuple[Rule, ...]]:
    """One x, one y, up to two K/S leaves. Input reversal happens at use."""
    if type(limit) is not int or limit not in (0, 1, 2):
        raise ValueError("the pilot supports 0, 1 or 2 axiom leaves")
    examined = 0
    frames: dict[tuple[tuple[Term, Term], Term], Rule] = {}
    for size in range(limit + 1):
        orders = {
            p
            for extra in product("KS", repeat=size)
            for p in permutations(("x", "y") + extra)
            if p.index("x") < p.index("y")
        }
        for leaves in sorted(orders):
            for word in _trees(leaves):
                examined += 1
                try:
                    rule = _infer(word)
                except _Clash:
                    continue
                if rule is not None:
                    frames.setdefault((rule.inputs, rule.output), rule)
    return examined, tuple(frames.values())


@dataclass(frozen=True)
class Plan:
    result: Term
    inline: RPN
    modular: RPN
    calls: tuple[Rule, ...] = ()
    steps: tuple[str, ...] = ()


def plans(
    name: str, premises: tuple[Term, ...], goal: Term, rules: tuple[Rule, ...]
) -> list[Plan]:
    """Enumerate ordered disjoint splits, using each rigid input exactly once."""
    if not 1 <= len(premises) <= 4 or any(tuple(_vars(t)) for t in (*premises, goal)):
        raise ValueError("expected one to four ground premises and a ground goal")

    @cache
    def derive(mask: int) -> list[Plan]:
        if mask.bit_count() == 1:
            leaf = (f"{name}.{mask.bit_length()}",)
            return [Plan(premises[mask.bit_length() - 1], leaf, leaf)]
        results = []
        left = (mask - 1) & mask
        while left:
            for x, y, rule in product(derive(left), derive(mask ^ left), rules):
                values: dict[int, Term] = {}
                try:
                    _unify(rule.inputs, (x.result, y.result), values)
                except _Clash:
                    continue
                result = _resolve(rule.output, values)
                args = tuple(
                    label for i in range(len(values)) for label in _syntax(values[i])
                )
                results.append(
                    Plan(
                        result,
                        rule.expand(values, x.inline, y.inline),
                        args + x.modular + y.modular + (rule.label,),
                        x.calls + y.calls + (rule,),
                        x.steps + y.steps + (f"{rule.label} {formula(result)}",),
                    )
                )
            left = (left - 1) & mask
        return results

    valid = [p for p in derive((1 << len(premises)) - 1) if p.result == goal]
    return sorted(valid, key=lambda p: (len(p.modular), len(p.inline), p.modular))


def _theorem(name: str, inputs: tuple[Term, ...], result: Term, proof: RPN) -> str:
    hyps = [f"{name}.{i} $e |- {formula(t)} $." for i, t in enumerate(inputs, 1)]
    return "\n".join(
        [
            "${",
            *hyps,
            f"{name} $p |- {formula(result)} $= {' '.join(proof)} $.",
            "$}",
            "",
        ]
    )


def _database(rules: tuple[Rule, ...]) -> str:
    names = " ".join(ATOMS)
    types = "\n".join(f"w{v} $f wff {v} $." for v in ATOMS)
    header = f"""$c wff |- ( -> ) $.
$v {names} $.
{types}
wi $a wff ( p -> q ) $.
ax-1 $a |- ( p -> ( q -> p ) ) $.
ax-2 $a |- ( ( p -> ( q -> r ) ) -> ( ( p -> q ) -> ( p -> r ) ) ) $.
${{ mp.1 $e |- p $. mp.2 $e |- ( p -> q ) $. mp $a |- q $. $}}
"""
    return header + "".join(
        _theorem(r.label, r.inputs, r.output, r.proof()) for r in rules
    )


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def _experiment(out: Path, knife: Path) -> None:
    census = []
    for limit in range(3):
        examined, rules = catalog(limit)
        solutions = plans("diamond", DIAMOND, ("p", "s"), rules)
        census.append(
            {
                "limit": limit,
                "terms": examined,
                "frames": len(rules),
                "plans": len(solutions),
            }
        )
    if not solutions:
        raise ValueError("no decomposition in the bounded catalog")
    first = solutions[0]
    frozen = tuple(dict.fromkeys(first.calls))
    reuse = plans("relay", RELAY, ("p", "t"), frozen)
    if not reuse:
        raise ValueError("frozen rules did not transfer")
    chosen = {"diamond": first, "relay": reuse[0]}
    controls = {}
    for omit in frozen:
        remaining = tuple(r for r in rules if r != omit)
        controls[omit.label] = {
            "diamond": len(plans("diamond", DIAMOND, ("p", "s"), remaining)),
            "relay": len(plans("relay", RELAY, ("p", "t"), remaining)),
        }

    # Verify the full candidate census and an expansion with no helpers in scope.
    for policy in ("axioms.policy", "exports.policy"):
        (out / policy).write_bytes((POLICY / policy).read_bytes())
    callers = {"diamond": DIAMOND, "relay": RELAY}
    inline = "".join(
        _theorem(name, callers[name], p.result, p.inline) for name, p in chosen.items()
    )
    corpus = _database(rules).encode()
    for name, data, exports in [
        ("catalog", corpus, ""),
        (
            "inline",
            (_database(()) + inline).encode(),
            (out / "exports.policy").read_text(),
        ),
    ]:
        (out / f"{name}.mm").write_bytes(data)
        workspace = ProofWorkspace(data, verified_sha256=_sha(data), helpers={})
        workspace.verify_full(
            knife=knife,
            approved_axioms=(out / "axioms.policy").read_text(),
            expected_exports=exports,
            record_path=out / f"{name}-verification.json",
        )

    # Helpers enter the seed as checked $p proofs. Only callers need editing.
    seed = (_database(frozen) + inline).encode()
    (out / "seed.mm").write_bytes(seed)
    helpers = {name: sorted({r.label for r in p.calls}) for name, p in chosen.items()}
    task = out / "task.json"
    _write(
        task,
        {
            "schema": "skfd.agent-task.v1",
            "base": "seed.mm",
            "base_sha256": _sha(seed),
            "approved_axioms": "axioms.policy",
            "expected_exports": "exports.policy",
            "targets": helpers,
            "required_references": helpers,
            "forbidden_references": {name: ["mp", "ax-1", "ax-2"] for name in chosen},
        },
    )
    handoff = Handoff.load(task)
    publish(handoff, knife, out / "packets")

    def response(name: str, plan: Plan) -> bytes:
        packet = json.loads((out / "packets" / f"{name}.json").read_bytes())
        reply = packet["response_template"] | {"proof": plan.modular}
        return json.dumps(reply, sort_keys=True).encode()

    # Independently integrate each reuse plan, in reverse reply order.
    for i, plan in enumerate(reuse):
        publish(
            Handoff.load(task),
            knife,
            out / ("final" if not i else f"alternative-{i}"),
            responses=(response("relay", plan), response("diamond", first)),
        )
    helper_cost = sum(len(r.proof()) for r in frozen)
    _write(
        out / "report.json",
        {
            "catalog": census,
            "catalog_sha256": _sha(corpus),
            "reuse_plans": len(reuse),
            "reuse_caller_sizes": [len(p.modular) for p in reuse],
            "plans_after_removing_one_frame": controls,
            "rpn_labels": {
                "inline": sum(len(p.inline) for p in chosen.values()),
                "helper_bodies": helper_cost,
                "modular_including_helpers": helper_cost
                + sum(len(p.modular) for p in chosen.values()),
            },
            "frozen": [
                {
                    "label": r.label,
                    "inputs": list(map(formula, r.inputs)),
                    "output": formula(r.output),
                    "proof_labels": len(r.proof()),
                }
                for r in frozen
            ],
            "callers": {
                name: {
                    "steps": p.steps,
                    "inline_labels": len(p.inline),
                    "modular_labels": len(p.modular),
                }
                for name, p in chosen.items()
            },
            "artifact_sha256": _sha((out / "final/artifact.mm").read_bytes()),
        },
    )


def run(out: Path, knife: Path) -> None:
    if out.exists() or out.is_symlink():
        raise ValueError("choose a new output directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "experiment"
        stage.mkdir()
        _experiment(stage, knife)
        stage.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--knife", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.out, args.knife)
    print((args.out / "report.json").read_text())
