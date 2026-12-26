"""Opt-in observations from set.mm review. Ordinary RV001–RV008 stay stable."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator

from skfd.analysis import Fact, Queries, Unavailable
from skfd.analysis.impact import Impact, caller_changes, theorems, variants

from .bounds import bounds
from .changelog import LOG_RULES
from .editorial import alternates, credit_order, credits, issue_links
from .model import Context, Rule
from .promises import HISTORY, USAGE


def comparison(
    view: Impact, codes: list[str], *, compact: bool = False
) -> dict[str, object]:
    a, b = view.base, view.current
    assert a is not None
    old, new = set(theorems(a)), set(theorems(b))
    data: dict[str, object] = {
        "base": a.entry,
        "base_imports": dict(a.imports),
        "rules": codes,
        "axiom_prefixes": view.prefixes,
        "common_theorems": len(old & new),
    }
    if compact:
        return data
    data["added_theorems"] = sorted(new - old)
    data["removed_theorems"] = sorted(old - new)
    if all(Fact.PROOFS not in q.unavailable for q in (a, b)):
        data["changed_bodies"] = sorted(view.changed)
    return data


def distinct(ctx: Context) -> None:
    view = ctx.revisions

    def candidates(q: Queries) -> Iterator[tuple[str, tuple[str, ...], int]]:
        for i, row in enumerate(q.distinct_clauses()):
            if ctx.code == "RV009":
                if row.covered_by:
                    yield row.site.label, tuple(sorted(row.variables)), i
                continue
            if any(t not in ("class", "setvar", "wff") for t in row.types):
                continue
            variables = [
                v
                for v, t in zip(row.variables, row.types, strict=True)
                if t == "setvar"
            ]
            if not variables:
                continue
            if ctx.code == "RV013":
                match = any(
                    t != "setvar" for t in row.types[row.types.index("setvar") :]
                )
            else:
                match = all(
                    re.fullmatch("[a-z]", v) for v in variables
                ) and variables != sorted(variables)
            if match:
                yield row.site.label, row.variables, i

    old = (
        Counter((k, v) for k, v, _ in candidates(view.base)) if view.base else Counter()
    )
    rows = ctx.facts.distinct_clauses()
    for k, v, i in candidates(ctx.facts):
        if old[k, v]:
            old[k, v] -= 1
            continue
        row = rows[i]
        evidence: dict[str, object] = {"variables": row.variables}
        if ctx.code == "RV009":
            evidence["covered_by"] = row.covered_by
            message = "All pairs already covered by active $d declarations"
        else:
            evidence["types"] = row.types
            message = (
                "class or wff after setvar"
                if ctx.code == "RV013"
                else "Single-letter setvars outside alphabetical order"
            )
        ctx.observe(
            row.site,
            f"{message}: $d {' '.join(row.variables)} $.",
            evidence,
            row.covered_by[0] if ctx.code == "RV009" else None,
        )


def _base(view: Impact) -> Queries:
    if view.base is None:
        raise Unavailable("Requires --review-base")
    return view.base


def _delta(added: tuple[str, ...], removed: tuple[str, ...]) -> str:
    return " ".join([*("+" + k for k in added), *("-" + k for k in removed)])


def axioms(ctx: Context) -> None:
    view = ctx.revisions
    base = _base(view)
    a, b = view.base_support, view.head_support
    edited = propagated = 0
    for k in view.common:
        old, new = a.masks[k], b.masks[k]
        if old == new:
            continue
        added = b.names(new & ~old)
        removed = a.names(old & ~new)
        changed = k in view.changed
        if changed:
            edited += 1
        else:
            propagated += 1
        frame_changed = base.contract(k) != ctx.facts.contract(k)
        kind = "edited $p" if changed else "unchanged $p body"
        ctx.observe(
            ctx.facts.declarations[k].site,
            f"Axiom support ({kind}): {_delta(added,removed)}",
            {
                "added": added,
                "removed": removed,
                "added_via": b.via(ctx.facts, k, new & ~old),
                "removed_via": a.via(base, k, old & ~new),
                "body_changed": changed,
                "frame_changed": frame_changed,
            },
            base.declarations[k].site,
        )
    if ctx.report.comparison is not None:
        ctx.report.comparison.update(
            axiom_delta_edited=edited, axiom_delta_unchanged_body=propagated
        )


def callers(ctx: Context) -> None:
    a, b = _base(ctx.revisions), ctx.facts
    limit = ctx.revisions.caller_limit
    total = 0
    for row in caller_changes(a, b):
        total += 1
        if limit is not None and min(len(row.before), len(row.after)) > limit:
            continue
        k = row.label
        old, new = a.declarations.get(k), b.declarations.get(k)
        if not (new and new.kind == "$p"):
            assert old is not None
            site = old.site
            kind = "removed"
        else:
            site = new.site
            kind = "updated" if old and old.kind == "$p" else "added"
        changed = sorted(
            k
            for k in row.before.keys() | row.after.keys()
            if row.before.get(k) != row.after.get(k)
        )
        # A common lemma can have tens of thousands of unchanged callers.
        # Bound context, never the list of changes.
        compact = max(len(row.before), len(row.after)) > 32
        info: dict[str, object] = {
            "status": kind,
            "changed_callers": changed,
            "changed_only": compact,
        }
        for prefix, counts in (("before_", row.before), ("", row.after)):
            info[prefix + "caller_count"] = len(counts)
            info[prefix + "invocations"] = sum(counts.values())
            info[prefix + "callers"] = {
                t: counts[t]
                for t in (changed if compact else sorted(counts))
                if t in counts
            }
        names = ", ".join(changed[:4]) + (" …" if len(changed) > 4 else "")
        message = f"{kind.capitalize()} theorem, local callers {len(row.before)} -> {len(row.after)}, invocations {sum(row.before.values())} -> {sum(row.after.values())}"
        ctx.observe(
            site,
            message + (f". Changed: {names}" if names else ""),
            info,
            old.site if old and kind == "updated" else None,
        )

    if ctx.report.comparison is not None:
        ctx.report.comparison.update(caller_deltas=total, caller_limit=limit)


def frames(ctx: Context) -> None:
    view = ctx.revisions
    seen = set(variants(view.base, view.base_support)) if view.base else set()
    for row in variants(ctx.facts, view.head_support):
        if row in seen:
            continue
        sites = ctx.facts.declarations
        diff = _delta(row.only_here, row.only_there)
        perm = " ".join(map(str, row.permutation)) or "none"
        ctx.observe(
            sites[row.label].site,
            f"Frame matches {row.earlier} with $e positions [{perm}]. Axiom difference: {diff or 'none'}",
            {
                "permutation": row.permutation,
                "only_here": row.only_here,
                "only_earlier": row.only_there,
            },
            sites[row.earlier].site,
        )


def revisions(ctx: Context) -> None:
    view = ctx.revisions
    a, b = _base(view), ctx.facts

    for k in sorted(view.changed):
        before = credits(a, k)
        if before and before == credits(b, k):
            ctx.observe(
                b.declarations[k].site,
                "Edited $p with unchanged attribution tags. Check revision history.",
                {"tags": before},
                a.declarations[k].site,
            )


def _prefixes(q: Queries) -> Iterator[tuple[str, str]]:
    # A single $e shared by several assertions has no unique target prefix.
    owners: dict[str, str | None] = {}
    for k, d in q.declarations.items():
        if d.kind not in ("$a", "$p"):
            continue
        for h in q.contract(k).hypotheses:
            if h.kind == "$e":
                owners[h.label] = None if h.label in owners else k
    for name, label in owners.items():
        if label is not None and not name.startswith(label + "."):
            yield name, label


def hypotheses(ctx: Context) -> None:
    base = ctx.revisions.base
    before = set(_prefixes(base)) if base else set()
    for h, k in _prefixes(ctx.facts):
        if (h, k) not in before:
            ctx.observe(
                ctx.facts.declarations[h].site,
                f"Only {k} has this $e. Expected prefix {k}.",
                {"assertion": k},
                ctx.facts.declarations[k].site,
            )


def dv_usage(ctx: Context) -> None:
    for k in ctx.revisions.probe:
        try:
            result = ctx.facts.demand(k)
        except Unavailable as exc:
            ctx.report.skipped[f"{ctx.code}:{k}"] = str(exc)
            continue
        ctx.report.dv_usage[k] = result
        if result.unused:
            n = len(result.unused)
            ctx.observe(
                ctx.facts.declarations[k].site,
                f"Fixed local proof replays without {n} active $d pairs. Other statements may need them.",
                {"unused": result.unused},
            )


PREVIEW = (
    Rule("RV009", "covered-distinct", (Fact.DISTINCT,), distinct),
    Rule("RV010", "axiom-delta", (Fact.CALLS, Fact.PROOFS, Fact.FRAMES), axioms),
    Rule("RV011", "caller-delta", (Fact.CALLS,), callers),
    Rule("RV012", "frame-variants", (Fact.FRAMES, Fact.CALLS), frames),
    Rule("RV013", "distinct-type-order", (Fact.DISTINCT,), distinct),
    Rule("RV014", "distinct-alpha-order", (Fact.DISTINCT,), distinct),
    Rule(
        "RV015", "unchanged-revision-tags", (Fact.PROOFS, Fact.DESCRIPTIONS), revisions
    ),
    Rule("RV016", "essential-prefix", (Fact.FRAMES,), hypotheses),
    Rule("RV017", "local-distinct-demand", (Fact.FRAMES,), dv_usage),
    Rule("RV018", "axiom-bound", (Fact.CALLS,), bounds),
    Rule("RV019", "alternate-opening", (Fact.DESCRIPTIONS,), alternates),
    Rule("RV020", "credit-order", (Fact.DESCRIPTIONS,), credit_order),
    Rule("RV021", "issue-links", (Fact.DESCRIPTIONS,), issue_links),
    *USAGE,
    *LOG_RULES,
    *HISTORY,
)
CHANGE_RULES = ("RV009", "RV010", "RV011", "RV012")
