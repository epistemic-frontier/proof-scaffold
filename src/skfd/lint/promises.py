"""Read set.mm usage conventions separately from evidence of actual calls."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

from skfd.analysis import Fact, Queries, Site, Unavailable
from skfd.analysis.annotations import UsageIndex
from skfd.analysis.impact import Support

from .editorial import credits
from .model import Context, Rule

# Keys deliberately exclude both paths and line numbers. Keep multiplicity.
_Key = tuple[str, ...]
_Problem = tuple[_Key, Site, Site | None, str, dict[str, object]]


def _problems(
    q: Queries, index: UsageIndex, code: str, *, delta: bool
) -> Iterator[_Problem]:
    first: dict[_Key, Site] = {}
    for cmd in index.commands:
        anchor = cmd.source.preceding
        previous = anchor.label if anchor else ""
        site = cmd.site
        target = cmd.target
        if not target:
            if code == "RV023":
                raw = " ".join(cmd.source.text.split())
                yield (
                    (previous, raw),
                    site,
                    anchor,
                    (
                        "Expected one $j usage 'label' avoids 'label' ...; "
                        "with separate quoted labels and a terminating semicolon"
                    ),
                    {"command": raw},
                )
            continue
        if code == "RV022" and not cmd.adjacent:
            yield (
                (previous, target),
                site,
                anchor,
                (
                    f"Usage names {target} after {previous}"
                    if anchor
                    else f"No adjacent assertion before usage of {target}"
                ),
                {"target": target, "preceding": previous or None},
            )
        elif code == "RV024":
            key = (previous, target, *sorted(set(cmd.avoids)))
            if key in first:
                yield (
                    key,
                    site,
                    first[key],
                    "Repeated usage declaration",
                    {"avoids": key[2:]},
                )
            else:
                first[key] = site
            duplicates = sorted(k for k, n in Counter(cmd.avoids).items() if n > 1)
            if delta:
                for name in duplicates:
                    yield (
                        ("$member", target, name),
                        site,
                        anchor,
                        "Repeated avoids member: " + name,
                        {"duplicates": [name]},
                    )
            elif duplicates:
                yield (
                    ("$member", *key, *duplicates),
                    site,
                    anchor,
                    ("Repeated avoids member: " + ", ".join(duplicates)),
                    {"duplicates": duplicates},
                )
        elif code == "RV025":
            missing = sorted(
                {x for x in (target, *cmd.avoids) if not q.has_assertion(x)}
            )
            if delta:
                for name in missing:
                    yield (
                        (target, name),
                        site,
                        anchor,
                        "Unknown assertion in usage: " + name,
                        {"unknown": [name]},
                    )
            elif missing:
                yield (
                    (target, *missing),
                    site,
                    anchor,
                    ("Unknown assertion in usage: " + ", ".join(missing)),
                    {"unknown": missing},
                )


def local_usage(ctx: Context) -> None:
    view = ctx.revisions
    before = (
        Counter(
            row[0]
            for row in _problems(
                view.base, view.prior_usage, ctx.code, delta=ctx.report.delta
            )
        )
        if view.base is not None
        else Counter()
    )
    for key, site, related, msg, details in _problems(
        ctx.facts, view.usage, ctx.code, delta=ctx.report.delta
    ):
        if before[key]:
            before[key] -= 1
        else:
            ctx.observe(site, msg, details, related)


def _violated(index: UsageIndex, support: Support) -> set[tuple[str, str]]:
    return {
        (k, ref) for k, ref in index.promises if support.masks[k] & support.masks[ref]
    }


def _path_evidence(q: Queries, route: tuple[str, ...]) -> dict[str, object]:
    return {
        "path": route,
        "path_sites": tuple(q.declarations[k].site for k in route),
    }


def _incomplete(index: UsageIndex, facts: Queries) -> Iterator[list[_Key]]:
    """Compare unresolved members so fixing one cannot reintroduce another."""
    for cmd in index.commands:
        if not cmd.target:
            yield [("syntax", " ".join(cmd.source.text.split()))]
            continue
        target = facts.declarations.get(cmd.target)
        if target is None or target.kind != "$p":
            yield [("target", cmd.target)]
            continue
        missing: list[_Key] = [
            ("member", cmd.target, ref)
            for ref in dict.fromkeys(cmd.avoids)
            if (cmd.target, ref) not in index.promises
        ]
        if missing:
            yield missing


def check_promises(ctx: Context) -> None:
    view = ctx.revisions
    index = view.usage
    old: set[tuple[str, str]] = set()
    if view.base is not None and (not ctx.report.delta or view.prior_usage.promises):
        old = _violated(view.prior_usage, view.prior_guards)
    broken = (
        _violated(index, view.guards)
        if not ctx.report.delta or index.promises
        else set()
    )
    for k, ref in sorted(broken - old):
        route = view.guards.path(ctx.facts, k, ref)
        site = index.promises[k, ref]
        message = f"Usage forbids {ref}, reached via {route[1]}"
        evidence = {"forbidden": ref, **_path_evidence(ctx.facts, route)}
        if ctx.report.delta and view.base is not None:
            # Keep the obligation as the primary location. Also show the
            # first new invocation along this particular decoded witness.
            if (k, ref) not in view.prior_usage.promises:
                evidence["first_change"] = {"kind": "new-obligation", "site": site}
            else:
                for caller, callee in zip(route, route[1:], strict=False):
                    prev = view.base.declarations.get(caller)
                    if (
                        prev
                        and prev.kind == "$p"
                        and callee in view.base.direct_calls(caller)
                    ):
                        continue
                    changed = ctx.facts.declarations[caller].site
                    message += f". New call {caller} -> {callee} at {changed.path}:{changed.line}"
                    evidence["first_change"] = {
                        "kind": "new-call",
                        "site": changed,
                        "callee": callee,
                    }
                    break
        ctx.observe(site, message, evidence, ctx.facts.declarations[ref].site)
    ctx.report.usage_checks = {
        "commands": len(index.commands),
        "checked_pairs": len(index.promises),
        "violations": len(broken),
        "existing_violations": len(broken & old),
        "incomplete": index.incomplete,
    }
    if ctx.report.delta:
        ctx.report.usage_checks["violations"] = len(broken - old)
        del ctx.report.usage_checks["existing_violations"]

        assert view.base is not None
        prior = Counter(
            k for row in _incomplete(view.prior_usage, view.base) for k in row
        )
        count = 0
        for row in _incomplete(index, ctx.facts):
            count += int(any(not prior[key] for key in row))
            for key in row:
                if prior[key]:
                    prior[key] -= 1
        ctx.report.usage_checks["new_incomplete"] = count
        del ctx.report.usage_checks["incomplete"]
        if count:
            ctx.report.skipped["RV026:current"] = (
                f"{count} additional usage commands not fully checked"
            )
        return
    for side, idx in (
        ("current", index),
        ("base", view.prior_usage if view.base else None),
    ):
        if idx and idx.incomplete:
            ctx.report.skipped[f"{ctx.code}:{side}"] = (
                f"{len(idx.incomplete)} usage commands not fully checked. "
                "Expected one local $p and local $a members"
            )


def _new_record(a: Queries, b: Queries, k: str) -> tuple[str, ...]:
    added = Counter(credits(b, k)) - Counter(credits(a, k))
    return tuple(
        t
        for t in added.elements()
        if t.startswith(("(Revised by ", "(Proof shortened by "))
    )


def history(ctx: Context) -> None:
    view = ctx.revisions
    a, b = view.base, ctx.facts
    if a is None:
        raise Unavailable("Requires --review-base")
    if not view.labels:
        raise Unavailable("No $a labels match the selected prefixes")
    left, right = view.base_support, view.head_support
    for k in sorted(view.changed):
        old, new = left.masks[k], right.masks[k]
        if old == new:
            continue
        added, removed = right.names(new & ~old), left.names(old & ~new)
        records = _new_record(a, b, k)
        data: dict[str, object] = {
            "added": added,
            "removed": removed,
            "new_records": records,
        }
        if ctx.code == "RV030":
            if records:
                continue
            delta = [f"+{k}" for k in added] + [f"-{k}" for k in removed]
            message = (
                f"Edited proof or conclusion changes dependencies ({', '.join(delta)}) "
                "without a new revision or shortening tag"
            )
        else:
            # A disappeared or retyped axiom cannot be named in a new guard.
            missing = tuple(
                r
                for r in removed
                if r in b.declarations
                and b.declarations[r].kind == "$a"
                and (k, r) not in view.usage.promises
            )
            if not missing:
                continue
            message = (
                "Consider recording removed dependencies in $j usage: "
                + ", ".join(missing)
            )
            data["unguarded"] = missing
        data.update(
            added_via=right.via(b, k, new & ~old),
            removed_via=left.via(a, k, old & ~new),
        )
        ctx.observe(b.declarations[k].site, message, data, a.declarations[k].site)


def withdrawn(ctx: Context) -> None:
    view = ctx.revisions
    a, b = view.base, ctx.facts
    if a is None:
        raise Unavailable("Requires --review-base")
    prior = view.prior_usage.promises
    gone = prior.keys() - view.usage.promises.keys()
    if not gone and ctx.report.delta:
        return
    support = view.guards
    for k, ref in sorted(gone):
        d, ax = b.declarations.get(k), b.declarations.get(ref)
        if not d or d.kind != "$p" or not ax or ax.kind != "$a":
            continue
        used = bool(support.masks[k] & support.masks[ref])
        message = "currently used" if used else "still avoided"
        ctx.observe(
            d.site,
            f"Previous usage guard for {ref} absent or invalid ({message})",
            {
                "previously_guarded": ref,
                "currently_used": used,
                **_path_evidence(b, support.path(b, k, ref) if used else ()),
                "new_records": _new_record(a, b, k),
            },
            prior[k, ref],
        )


_LOCAL = (Fact.DIRECTIVES,)
_HISTORY = (Fact.CALLS, Fact.DESCRIPTIONS, Fact.PROOFS)
USAGE = (
    Rule("RV022", "usage-target", _LOCAL, local_usage),
    Rule("RV023", "usage-syntax", _LOCAL, local_usage),
    Rule("RV024", "usage-duplicate", _LOCAL, local_usage),
    Rule("RV025", "usage-labels", (*_LOCAL, Fact.NAMES), local_usage),
    Rule("RV026", "usage-dependency", (*_LOCAL, Fact.CALLS), check_promises),
)
HISTORY = (
    Rule("RV030", "dependency-revision", _HISTORY, history),
    Rule("RV031", "usage-opportunity", (*_HISTORY, Fact.DIRECTIVES), history),
    Rule(
        "RV032",
        "usage-withdrawn",
        (Fact.DIRECTIVES, Fact.CALLS, Fact.DESCRIPTIONS),
        withdrawn,
    ),
)
