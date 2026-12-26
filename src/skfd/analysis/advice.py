"""Single-edit advice for broken $j usage promises in a linked database."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from skfd.verifier.mmverify import MMError

from .facts import Queries, Site
from .impact import Impact, Support, support
from .transfer import Candidate, Search, templates

Pair = tuple[str, str]
_DEPTH = 16
_SITES = 128


@dataclass(frozen=True)
class Conflict:
    target: str
    forbidden: str
    first_hops: tuple[str, ...]
    guarded_helpers: tuple[str, ...]
    sites: tuple[str, ...]


@dataclass(frozen=True)
class Proposal:
    site: Site
    origin: str
    bridge: tuple[str, ...]
    proof: str
    removes: tuple[str, ...]
    resolves: tuple[Pair, ...]


@dataclass(frozen=True)
class Rejection:
    site: str
    origin: str
    reason: str
    forbidden: tuple[str, ...] = ()
    additional_axioms: int = 0


@dataclass
class Advice:
    donor: str | None
    checked_pairs: int
    conflicts: list[Conflict] = field(default_factory=list)
    proposals: list[Proposal] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    truncated: bool = False
    scope: str = "bounded single-proof search, local replay, no additional $a"


def _broken(view: Impact, g: Support) -> set[Pair]:
    return {(t, a) for t, a in view.usage.promises if g.masks[t] & g.masks[a]}


def _check(
    view: Impact,
    search: Search,
    g: Support,
    broken: set[Pair],
    site: str,
    c: Candidate,
    selected: set[Pair],
) -> Proposal | Rejection:
    q = view.current
    try:
        encoded, calls = search.replay(site, c.proof)
    except (ValueError, MMError) as exc:
        return Rejection(site, c.origin, str(exc))
    bits = 0
    for k in calls:
        bits |= g.masks[k]
    extra = bits & ~g.masks[site]
    if extra:
        banned = tuple(
            sorted(a for t, a in view.usage.promises if t == site and bits & g.masks[a])
        )
        return Rejection(
            site, c.origin, "Expands $a support", banned, extra.bit_count()
        )
    if bits == g.masks[site]:
        return Rejection(site, c.origin, "Unchanged $a support")
    # A single witness path is insufficient in a diamond. Propagate the edit
    # through *every* caller and compare the entire resolvable promise set.
    changed = support(q, g.labels, replace_calls={site: calls})
    after = _broken(view, changed)
    if after - broken or not selected - after:
        return Rejection(site, c.origin, "No net repair across all paths")
    return Proposal(
        q.declarations[site].site,
        c.origin,
        c.bridge,
        encoded,
        g.names(g.masks[site] & ~bits),
        tuple(sorted(selected - after)),
    )


def advise(
    q: Queries, donor: Path | None = None, *, only: set[Pair] | None = None
) -> Advice:
    """Treat each proposal independently. Never edit sources or grant a proof verdict."""
    view = Impact(q)
    broken = _broken(view, view.guards) if only is None or only else set()
    selected = broken if only is None else broken & only
    report = Advice(str(donor) if donor else None, len(view.usage.promises))
    if only is not None and not selected:
        return report
    sites: dict[str, None] = {}
    for target, ax in sorted(selected):
        bit = view.guards.masks[ax]
        hops = tuple(k for k in q.direct_calls(target) if view.guards.masks[k] & bit)
        helpers = tuple(
            k
            for k in q.direct_calls(target)
            if (k, ax) in view.usage.promises and (k, ax) not in broken
        )
        # An effective one-site repair must intersect this witness path.
        path = view.guards.path(q, target, ax)[:-1]
        for k in path[:_DEPTH]:
            if len(sites) < _SITES:
                sites[k] = None
        tried = tuple(k for k in path[:_DEPTH] if k in sites)
        report.truncated |= len(tried) < len(path)
        report.conflicts.append(Conflict(target, ax, hops, helpers, tried))
    hints = templates(donor, set(sites)) if donor is not None else {}
    if not sites:
        return report
    search = Search(q)
    g = support(q, tuple(k for k, d in q.declarations.items() if d.kind == "$a"))
    for site in sites:
        try:
            for candidate in search.candidates(site, hints.get(site)):
                check = _check(view, search, g, broken, site, candidate, selected)
                if isinstance(check, Rejection):
                    report.rejected.append(check)
                else:
                    report.proposals.append(check)
        except ValueError as exc:
            report.truncated |= "budget exhausted" in str(exc)
            report.rejected.append(Rejection(site, "donor", str(exc)))
    report.truncated |= search.truncated
    report.proposals.sort(
        key=lambda p: (-len(p.resolves), -len(p.removes), p.site.label)
    )
    return report
