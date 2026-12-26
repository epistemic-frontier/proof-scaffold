"""New obligations for snapshot rules. Paired rules already compare their own facts."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

from skfd.analysis import Queries, Unavailable
from skfd.analysis.descriptions import markup
from skfd.analysis.impact import Impact, caller_changes

from .model import Context, Finding, Observation, Report, Rule


def _owner(q: Queries, k: str) -> str | None:
    origin = q.owner(k)
    return origin.owner if origin else None


def _match(q: Queries, k: str) -> tuple[str, str | None, str | None] | None:
    earlier = q.earlier(k)
    if not earlier:
        return None
    origin = q.owner(earlier.label)
    return (
        earlier.label,
        _owner(q, k),
        origin.owner if origin and origin.site == earlier else None,
    )


def _candidates(a: Queries, b: Queries, code: str) -> frozenset[str] | None:
    """Project both snapshots onto facts read by a rule, ignoring source coordinates."""
    if code not in ("RV001", "RV002", "RV003", "RV004", "RV005", "RV006", "RV007"):
        return None
    selected: set[str] = set()
    if code == "RV005":
        selected.update(row.label for row in caller_changes(a, b))
    old = markup(a) if code in ("RV001", "RV002", "RV003") else None
    new = markup(b) if old is not None else None
    for k, d in b.declarations.items():
        if d.kind == "$e" and code != "RV007":
            continue
        prev = a.declarations.get(k)
        if not prev or d.kind != prev.kind:
            selected.add(k)
            continue
        if old is not None and new is not None:
            left, right = old[k][1], new[k][1]
            if left.first != right.first or (left.opening is None) != (
                right.opening is None
            ):
                selected.add(k)
            elif code == "RV003" and right.links:
                # An unchanged comment may lose its referent elsewhere.
                if left.links != right.links or any(
                    t and a.has_assertion(t) != b.has_assertion(t)
                    for _, t in right.links
                ):
                    selected.add(k)
        elif code == "RV004" and d.kind == "$p":
            if _match(a, k) != _match(b, k):
                selected.add(k)
        elif code == "RV005" and d.kind == "$p":
            if a.contract(k) != b.contract(k):
                selected.add(k)
        elif code == "RV006" and d.kind == "$p" and b.owner(k):
            if (
                _owner(a, k) != _owner(b, k)
                or a.direct_calls(k) != b.direct_calls(k)
                or any(_owner(a, r) != _owner(b, r) for r in b.direct_calls(k))
            ):
                selected.add(k)
        elif code == "RV007" and b.owner(k):
            if (
                prev.formula != d.formula
                or _owner(a, k) != _owner(b, k)
                or any(a.constant_owner(t) != b.constant_owner(t) for t in d.formula)
            ):
                selected.add(k)
    return frozenset(selected)


def _key(f: Finding) -> tuple[str, ...]:
    # Never use physical locations or a particular witness to an indirect call.
    if isinstance(f, Observation) and "provider" in f.evidence:
        return f.code, f.label, str(f.evidence["provider"]), str(f.evidence["target"])
    if f.code == "RV008":
        return f.code, f.label
    related = f.related.label if f.related else ""
    return f.code, f.label, related, "" if f.code == "RV005" else f.message


def _new_members(f: Observation, before: Report, current: Report) -> Observation | None:
    if f.code == "RV017":
        previous = before.dv_usage.get(f.label)
        old_pairs = set(previous.unused if previous else ())
        pairs = tuple(p for p in current.dv_usage[f.label].unused if p not in old_pairs)
        if not pairs:
            return None
        return replace(
            f,
            message=f"Local replay leaves {len(pairs)} additional $d pairs unused. Other statements may need them.",
            evidence={"unused": pairs},
        )
    previous_bound = before.axiom_bounds.get(f.label, {})
    old = previous_bound.get("excess", ())
    new = f.evidence["excess"]
    via = f.evidence["via"]
    assert isinstance(old, tuple) and isinstance(new, tuple) and isinstance(via, dict)
    added = tuple(k for k in new if k not in old)
    if not added:
        return None
    return replace(
        f,
        message="New axiom bound excess for " + ", ".join(added),
        evidence={"excess": added, "via": {k: via[k] for k in added}},
    )


def compare_snapshot(rule: Rule, ctx: Context, base: Queries) -> None:
    labels = _candidates(base, ctx.facts, ctx.code)
    if labels is not None and not labels:
        return
    before = Report(base.entry, {}, [])
    view = ctx.revisions
    previous = Impact(
        base, prefixes=view.prefixes, caller_limit=view.caller_limit, probe=view.probe
    )
    rule.check(replace(ctx, facts=base, report=before, impact=previous, labels=labels))
    # A target newly introduced by the patch legitimately has no prior probe.
    for code, reason in before.skipped.items():
        target = code.partition(":")[2]
        if target and target not in base.declarations:
            continue
        if ctx.code == "RV008" and all(k not in base.declarations for k in ctx.targets):
            continue
        raise Unavailable(f"Base: {reason}")
    start = len(ctx.report.findings)
    rule.check(replace(ctx, labels=labels))
    counts = Counter(_key(f) for f in before.findings)
    extra: list[Finding] = []
    for f in ctx.report.findings[start:]:
        if isinstance(f, Observation) and f.code in ("RV017", "RV018"):
            member = _new_members(f, before, ctx.report)
            if member:
                extra.append(member)
            continue
        key = _key(f)
        if counts[key]:
            counts[key] -= 1
        else:
            extra.append(f)
    ctx.report.findings[start:] = extra
