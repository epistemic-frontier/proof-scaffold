"""Explicit upper bounds on selected axiom labels of a named proof."""

from __future__ import annotations

import re
from collections.abc import Sequence

from .model import AxiomBound, Context

_LABEL = re.compile(r"[A-Za-z0-9_.-]+")


def parse_bounds(expressions: Sequence[str]) -> tuple[AxiomBound, ...]:
    """An absolute allowlist or signed edits to a reference proof's basis."""
    out: dict[str, AxiomBound] = {}
    for expr in dict.fromkeys(expressions):
        target, sep, spec = expr.partition("=")
        if not sep or not _LABEL.fullmatch(target):
            raise ValueError(f"Expected THEOREM=BOUND, received {expr!r}")
        if target in out:
            raise ValueError(f"Multiple axiom bounds for {target}")
        reference = None
        names = spec.split(",") if spec else []
        if spec.startswith("@"):
            reference = names.pop(0)[1:]
            if not _LABEL.fullmatch(reference):
                raise ValueError(f"Invalid reference theorem in {expr!r}")
        edits: dict[str, str] = {}
        for item in names:
            sign, name = (item[:1], item[1:]) if reference else ("+", item)
            if sign not in ("+", "-") or not _LABEL.fullmatch(name):
                raise ValueError(f"Invalid bound member {item!r} in {expr!r}")
            if name in edits and edits[name] != sign:
                raise ValueError(f"Conflicting edits to {name} in {expr!r}")
            edits[name] = sign
        out[target] = AxiomBound(
            target,
            reference,
            tuple(k for k in edits if edits[k] == "+"),
            tuple(k for k in edits if edits[k] == "-"),
        )
    return tuple(out.values())


def bounds(ctx: Context) -> None:
    q = ctx.facts
    view = ctx.revisions
    support = view.head_support
    slots = {
        k: support.masks[k]
        for k in support.labels
        if k in q.declarations and q.declarations[k].kind == "$a"
    }
    for bound in ctx.bounds:
        k, ref = bound.target, bound.reference
        key = f"{ctx.code}:{k}"
        invalid = [
            name
            for name in (k, ref)
            if name
            and (name not in q.declarations or q.declarations[name].kind != "$p")
        ]
        if invalid:
            ctx.report.skipped[key] = f"Expected local theorem {invalid[0]}"
            continue
        unknown = sorted(set(bound.add + bound.remove) - slots.keys())
        if unknown or not slots:
            ctx.report.skipped[key] = (
                f"Unknown or unselected $a label {unknown[0]}"
                if unknown
                else "No $a labels match the selected prefixes"
            )
            continue
        allowed = support.masks[ref] if ref else 0
        for name in bound.add:
            allowed |= slots[name]
        for name in bound.remove:
            allowed &= ~slots[name]
        actual = support.masks[k]
        excess = actual & ~allowed
        data: dict[str, object] = {
            "prefixes": view.prefixes,
            "reference": ref,
            "allowed": support.names(allowed),
            "actual": support.names(actual),
            "excess": support.names(excess),
            "via": support.via(q, k, excess),
        }
        ctx.report.axiom_bounds[k] = data
        if excess:
            ctx.observe(
                q.declarations[k].site,
                "Axiom bound exceeded by " + ", ".join(support.names(excess)),
                data,
                q.declarations[ref].site if ref else None,
            )
