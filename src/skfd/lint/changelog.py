"""Compare changes-set.txt and database snapshots with explicit, local inputs."""

from __future__ import annotations

from collections import defaultdict

from skfd.analysis import ChangeLog, Fact, Queries, Unavailable
from skfd.analysis.changelog import Change

from .model import Context, Rule


def _assertions(q: Queries) -> set[str]:
    return {k for k, d in q.declarations.items() if d.kind in ("$a", "$p")}


def _ranges(q: Queries, log: ChangeLog) -> set[str]:
    """Expand forward spans of assertions in a single old mathbox only."""
    covered: set[str] = set()
    for group in log.groups:
        if group.span is None:
            continue
        start, end = group.span
        owner = q.owner(start) if start in q.declarations else None
        if not owner:
            continue
        labels: list[str] = []
        for k, d in q.declarations.items():
            if d.kind not in ("$p", "$a") or (not labels and k != start):
                continue
            here = q.owner(k)
            if (
                here is None
                or here.owner != owner.owner
                or d.site.path != owner.site.path
            ):
                break
            labels.append(k)
            if k == end:
                covered.update(labels)
                break
    return covered


def review_log(ctx: Context) -> None:
    a, b, log = ctx.revisions.base, ctx.facts, ctx.changes
    if a is None or log is None or ctx.report.comparison is None:
        raise Unavailable("Requires --review-base and --review-changes BEFORE AFTER")
    ctx.report.comparison["changes"] = {
        "base": log.base,
        "head": log.head,
        "added_rows": len(log.added),
        "collective_rows": len(log.groups),
    }
    if ctx.code == "RV027":
        by_key: dict[tuple[str, str], dict[str, Change]] = defaultdict(dict)
        for row in log.added:
            if row.new and not row.same:
                by_key[row.date, row.site.label].setdefault(row.new, row)
        for (date, old), dest in by_key.items():
            if len(dest) < 2:
                continue
            first, second, *_ = dest.values()
            ctx.observe(
                second.site,
                f"{old} maps to {len(dest)} distinct new labels on {date}",
                {
                    "date": date,
                    "targets": sorted(dest),
                    "lines": {k: v.site.line for k, v in dest.items()},
                },
                first.site,
            )
        return
    if a.imports or b.imports:
        raise Unavailable("Use linked databases for changes-set coverage")
    before, after = _assertions(a), _assertions(b)
    if ctx.code == "RV028":
        for row in log.added:
            k, new = row.site.label, row.new
            missing = []
            if k not in before:
                missing.append("base")
            if new and new not in after:
                missing.append("current")
            if missing:
                related = (
                    a.declarations.get(k)
                    if k in before
                    else b.declarations.get(new or "")
                )
                ctx.observe(
                    row.site,
                    f"Change {k} to {new or '---'} has no matching assertion in {' and '.join(missing)}",
                    {"date": row.date, "old": k, "new": new, "missing": missing},
                    related.site if related else None,
                )
        return
    recorded = {r.site.label for r in log.added}
    prefixes = tuple(row.prefix for row in log.groups if row.prefix)
    spans = _ranges(a, log)
    notes = [row.site for row in log.groups if row.note]
    uncertain: dict[str, list[str]] = defaultdict(list)
    for k in sorted(before - recorded):
        owner = a.owner(k)
        prior = a.declarations[k].site
        if k not in after and owner is None:
            ctx.observe(
                prior,
                "Removed outside marked mathboxes without a new old-label row",
                {"change": "removed", "table": log.head},
            )
        elif k in after and owner is not None and b.owner(k) is None:
            if k in spans or k.startswith(prefixes):
                continue
            if notes:
                uncertain[owner.owner].append(k)
                continue
            ctx.observe(
                b.declarations[k].site,
                "Moved out of a marked mathbox without a new old-label row",
                {"change": "promoted", "from": owner.owner, "table": log.head},
                prior,
            )
    for name, labels in uncertain.items():
        ctx.observe(
            b.declarations[labels[0]].site,
            f"Compare {len(labels)} moves from {name} with the section notes",
            {
                "change": "group-review",
                "from": name,
                "labels": labels,
                "section_notes": notes,
            },
            notes[0],
        )


LOG_RULES = (
    Rule("RV027", "changes-multiple-targets", (), review_log),
    Rule("RV028", "changes-endpoints", (), review_log),
    Rule("RV029", "changes-coverage", (Fact.OWNERS,), review_log),
)
