"""Built-in reviews depend only on the public query protocol."""

from __future__ import annotations

import re

from skfd.analysis import Fact, Site, Words, callers_for
from skfd.analysis.setmm import split_outer
from skfd.proof.slice import Contract, Formula

from .model import Context, Rule, Target, Usage

_LABEL = re.compile(r"[A-Za-z0-9_.-]+")
_HEADERS = ("####", "#*#*", "=-=-", "-.-.")


def _description(words: Words) -> bool:
    return (
        bool(words)
        and words[0][1] not in ("$j", "$t")
        and not words[0][1].startswith(_HEADERS)
    )


def descriptions(ctx: Context) -> None:
    for d in ctx.assertions():
        if not _description(ctx.facts.description(d.site.label)):
            ctx.emit(d.site, "No leading description")


def backticks(ctx: Context) -> None:
    for d in ctx.assertions():
        words = ctx.facts.description(d.site.label)
        if not _description(words):
            continue
        opening: int | None = None
        for line, word in words:
            if word.count("`") % 2:
                opening = line if opening is None else None
        if opening is not None:
            ctx.emit(Site(d.site.path, opening, d.site.label), "Unpaired math backtick")


def links(ctx: Context) -> None:
    for d in ctx.assertions():
        words = ctx.facts.description(d.site.label)
        if not _description(words):
            continue
        math = False
        for i, (line, word) in enumerate(words):
            if word.count("`") % 2:
                math = not math
            if math or not word.startswith("~") or word.startswith("~~"):
                continue
            target = word[1:]
            if not target and i + 1 < len(words):
                target = words[i + 1][1]
            site = Site(d.site.path, line, d.site.label)
            if not target:
                ctx.emit(site, "Missing ~ target")
            elif (
                not target.startswith("mm")
                and _LABEL.fullmatch(target)
                and not ctx.facts.has_assertion(target)
            ):
                ctx.emit(site, f"Unresolved description reference ~ {target}")


def matches(ctx: Context) -> None:
    q = ctx.facts
    for d in ctx.theorems():
        earlier = q.earlier(d.site.label)
        if not earlier:
            continue
        message = f"Same literal theorem frame as {earlier.label}"
        here = q.owner(d.site.label)
        origin = q.owner(earlier.label)
        if here and origin and origin.site == earlier and origin.owner != here.owner:
            message += f" in {origin.owner}'s mathbox. Reusing it here would cross a mathbox boundary."
        ctx.emit(d.site, message, earlier)


def _binary(expr: Formula, op: str) -> tuple[Formula, Formula] | None:
    parts = split_outer(list(expr), op)
    if len(parts) != 2 or not all(parts):
        return None
    return tuple(parts[0]), tuple(parts[1])


def _grouped_input(frame: Contract) -> bool:
    r"""|- ( P -> ( ( A /\ B ) -> C ) ) with an existing |- ( P -> ... ) premise."""
    expr = frame.conclusion
    if not expr or expr[0] != "|-" or "/\\" not in expr or expr.count("->") < 2:
        return False
    outer = _binary(expr[1:], "->")
    if not outer:
        return False
    inner = _binary(outer[1], "->")
    if not inner or not _binary(inner[0], "/\\"):
        return False
    return any(
        h.kind == "$e"
        and h.formula[:1] == ("|-",)
        and (premise := _binary(h.formula[1:], "->"))
        and premise[0] == outer[0]
        for h in frame.hypotheses
    )


def grouped(ctx: Context) -> None:
    q = ctx.facts
    candidates = [d for d in ctx.theorems() if _grouped_input(q.contract(d.site.label))]
    rows = callers_for(q, (d.site.label for d in candidates))
    for d in candidates:
        calls = rows[d.site.label]
        if len(calls) == 1:
            caller, count = next(iter(calls.items()))
            unit = "call" if count == 1 else "calls"
            ctx.emit(
                d.site,
                f"Nested implication with a conjunctive input. Sole local caller {caller} "
                f"({count} {unit}). Check whether separate $e premises fit that caller.",
                q.declarations[caller].site,
            )


def crossings(ctx: Context) -> None:
    q = ctx.facts
    for d in ctx.theorems():
        here = q.owner(d.site.label)
        if not here:
            continue
        for name in q.direct_calls(d.site.label):
            origin = q.owner(name)
            if origin and origin.owner != here.owner:
                ctx.emit(
                    d.site,
                    f"Proof in {here.owner} uses {name} from {origin.owner}",
                    origin.site,
                )


def constants(ctx: Context) -> None:
    q = ctx.facts
    for d in q.declarations.values():
        here = q.owner(d.site.label)
        if not here:
            continue
        for token in dict.fromkeys(d.formula):
            origin = q.constant_owner(token)
            if origin and origin.owner != here.owner:
                ctx.emit(
                    d.site,
                    f"{d.kind} in {here.owner} contains {token}, declared by $c in {origin.owner}",
                    origin.site,
                )


def outside(ctx: Context) -> None:
    q = ctx.facts
    missing = [
        n
        for n in ctx.targets
        if n not in q.declarations or q.declarations[n].kind != "$p"
    ]
    if missing:
        ctx.report.skipped[ctx.code] = "Expected local $p targets: " + ", ".join(
            missing
        )
        return
    usage = Usage()
    used: set[str] = set()
    for label in ctx.targets:
        reached = q.closure(label)
        proofs = sum(q.declarations[k].kind == "$p" for k in reached)
        usage.targets.append(
            Target(label, proofs, len(reached) - proofs, len(reached - used))
        )
        used.update(reached)
    for d in ctx.assertions():
        calls = q.callers(d.site.label)
        usage.callers[d.site.label] = dict(calls)
        if d.site.label not in used:
            related = (
                q.declarations[next(iter(calls))].site if len(calls) == 1 else None
            )
            ctx.emit(
                d.site,
                f"Outside selected proof closures. Direct local callers: {len(calls)}",
                related,
            )
    ctx.report.usage = usage


RULES = (
    Rule("RV001", "missing-description", (Fact.DESCRIPTIONS,), descriptions),
    Rule("RV002", "unpaired-backtick", (Fact.DESCRIPTIONS,), backticks),
    Rule("RV003", "description-link", (Fact.DESCRIPTIONS, Fact.NAMES), links),
    Rule("RV004", "matching-frame", (Fact.MATCHES, Fact.OWNERS), matches),
    Rule("RV005", "grouped-input", (Fact.FRAMES, Fact.CALLS), grouped),
    Rule("RV006", "cross-mathbox-call", (Fact.CALLS, Fact.OWNERS), crossings),
    Rule("RV007", "cross-mathbox-constant", (Fact.OWNERS,), constants),
    Rule("RV008", "outside-goals", (Fact.CALLS,), outside),
)
