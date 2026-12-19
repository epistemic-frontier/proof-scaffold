"""Construct checked substitutions. Independent verification must still check DV."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .cost import Entry
from .slice import Formula


@dataclass(frozen=True)
class Term:
    formula: Formula
    proof: tuple[str, ...]

    @property
    def body(self) -> Formula:
        return self.formula[1:]


def leaf(label: str, *tokens: str) -> Term:
    return Term(tuple(tokens), (label,))


class RPN:
    def __init__(self, entries: Mapping[str, Entry]):
        self.entries = entries

    def __call__(self, label: str, *args: Term) -> Term:
        if label not in self.entries:
            raise ValueError(f"absent rule {label}")
        c = self.entries[label].contract
        if len(args) != len(c.hypotheses):
            raise ValueError(
                f"{label}: expected {len(c.hypotheses)} arguments, got {len(args)}"
            )
        sub: dict[str, Formula] = {}

        def fill(xs: Formula) -> Formula:
            return tuple(t for v in xs for t in sub.get(v, (v,)))

        for h, t in zip(c.hypotheses, args, strict=True):
            if h.kind == "$f":
                if h.formula[0] != t.formula[0]:
                    raise ValueError(f"{label} type {h.formula} vs {t.formula}")
                sub[h.formula[1]] = t.body
            elif fill(h.formula) != t.formula:
                raise ValueError(
                    f"{label} {h.label} expected {fill(h.formula)} got {t.formula}"
                )
        return Term(
            fill(c.conclusion), tuple(u for x in args for u in x.proof) + (label,)
        )

    def add(self, a: Term, b: Term) -> Term:
        return self("co", a, b, self("caddc"))

    def mul(self, a: Term, b: Term) -> Term:
        return self("co", a, b, self("cmul"))

    def le(self, a: Term, b: Term) -> Term:
        return self("wbr", a, b, self("cle"))

    def eq(self, a: Term, b: Term) -> Term:
        return self("wceq", a, b)

    def assume(self, p: Term, f: Term, proof: Term) -> Term:
        return self("a1i", f, p, proof)
