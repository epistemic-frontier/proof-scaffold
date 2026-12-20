"""Typed interfaces to witness synthesis. Never match by theorem label."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import cast

from .premise_reversal import infer
from .reversal import Graph, Word
from .rigidity import Schema
from .slice import Contract
from .witness import Perm, Row

# Open bodies are read from the original contract, including component names.
_BOUND = Schema(
    r"|- ( ( A e. ( EE ` N ) /\ B e. ( EE ` N ) /\ C e. ( EE ` N ) ) -> ( A Btwn <. B , C >. <-> E. t e. ( 0 [,] 1 ) A. i e. ( 1 ... N )",
    (),
    tuple(f"{x} {y}" for x in "ti" for y in "ABCN") + ("t i",),
)
_VALUE = Schema(
    "|- ( ph -> ( V ( tripp ` U ) W ) =",
    tuple(f"|- ( ph -> {s} e. ( RR ^m ( 1 ... 3 ) ) )" for s in "UVW"),
)
_FACTOR = Schema(
    "|- ( ph -> ( ( A / B ) = C <->",
    tuple(f"|- ( ph -> {s} e. CC )" for s in "ABC") + ("|- ( ph -> B =/= 0 )",),
)


@dataclass(frozen=True)
class Rule:
    kind: str
    roles: Word
    graph: Graph | None = None
    tags: Row | None = None

    def describe(self) -> Row:
        return dict(
            kind=self.kind,
            roles=self.roles,
            **(self.graph.describe() if self.graph else dict(branches=self.tags)),
        )

    def change(self, order: Perm) -> tuple[int, int, int, int]:
        if self.graph:
            for a in self.graph.actions():
                if a.order == order and a.matrix and a.rejection is None:
                    return a.matrix
        raise ValueError("no total action for this role change")


def _branches(c: Contract) -> Rule | None:
    f = c.conclusion
    if (
        len(f) != 10
        or f[:2] != ("|-", "(")
        or f[-1] != ")"
        or c.disjoint
        or len(c.hypotheses) != 5
    ):
        return None
    if f[2] == "(" and f[4:5] == ("\\/",) and f[6:8] == (")", "->"):
        left, right, goal = f[3], f[5], f[8]
        join = False
    elif f[3:5] == ("->", "(") and f[6] == "/\\" and f[8] == ")":
        left, right, goal = f[5], f[7], f[2]
        join = True
    else:
        return None
    names = left, right, goal
    if len(set(names)) != 3 or {h.formula for h in c.hypotheses if h.kind == "$f"} != {
        ("wff", x) for x in names
    }:
        return None
    premises = [h.formula for h in c.hypotheses if h.kind == "$e"]

    def formula(x: str) -> Word:
        a, b = (goal, x) if join else (x, goal)
        return ("|-", "(", a, "->", b, ")")

    if set(premises) != {formula(left), formula(right)}:
        return None
    matches = infer(c, lift=False)
    if (
        not matches
        or len(matches) != 1
        or matches[0].rename != {left: right, right: left}
    ):
        return None
    return Rule("pair_intro" if join else "sum_elim", names, tags=matches[0].truth)


def identify(c: Contract) -> Rule | None:
    f = c.conclusion
    if len(f) == 10:
        return _branches(c)
    if not 15 <= len(f) <= 512 or f[:2] != ("|-", "("):
        return None
    if "Btwn" in f and "E." in f:
        head, tail = _BOUND, 2
    elif "tripp" in f and "=" in f:
        head, tail = _VALUE, 1
    elif f[4:6] == ("(", "(") and "/" in f and "<->" in f and len(c.hypotheses) == 8:
        head, tail = _FACTOR, 2
    else:
        return None
    k = len(head.conclusion.split())
    if f[-tail:] != (")",) * tail or k + tail >= len(f):
        return None
    env = head.bind(replace(c, conclusion=f[:k]))
    if env is None:
        return None
    body = f[k:-tail]
    try:
        if head is _BOUND:
            slots = tuple(env[t] for t in "ABC")
            g = Graph.parse(body, slots, env["t"], "interval", (env["i"],))
            if any(
                "@" not in x
                for p in (g.numerator, g.denominator)
                for word in p
                for x in word
            ):
                return None
            rule = Rule("shared_coordinate", slots + (env["t"], env["i"], env["N"]), g)
        elif head is _VALUE:
            slots = tuple(env[t] for t in "UVW")
            g = Graph.parse(
                ("_value", "=") + body, slots, "_value", "scalar", ("1", "2", "3")
            )
            if any(
                "@" not in x
                for p in (g.numerator, g.denominator)
                for word in p
                for x in word
            ):
                return None
            rule = Rule("alternating_candidate", slots, g)
        else:
            slots = env["A"], env["C"]
            g = Graph.parse(body, slots, env["B"], "nonzero")
            rule = Rule("nonzero_factor", slots + (env["B"],), g)
        g.actions()
        return rule
    except ValueError:
        return None


def find(contracts: Iterable[tuple[str, Contract]]) -> dict[str, Rule]:
    return {k: r for k, c in contracts if (r := identify(c))}


def signs(rules: dict[str, Rule]) -> dict[Perm, int] | None:
    """Require consensus, including transport of all six orderings."""
    seen: dict[Perm, int] | None = None
    for rule in rules.values():
        if rule.kind != "alternating_candidate" or not rule.graph:
            continue
        table: dict[Perm, int] = {}
        for a in rule.graph.actions():
            if a.matrix is None or a.rejection:
                return None
            x, y, z, w = a.matrix
            if y or z or x != 1 or abs(w) != 1:
                return None
            table[a.order] = w
        if seen is not None and seen != table:
            return None
        seen = table
    return seen


def tag_permutation(rule: Rule) -> Perm:
    if not rule.tags or rule.tags["status"] != "unique":
        raise ValueError("branch action is not unique")
    return tuple(cast(list[list[int]], rule.tags["examples"])[0])
