"""Index the single-command usage comments used in set.mm."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .facts import Directive, Queries, Site

_LABEL = r"[a-zA-Z0-9_.-]+"
_START = re.compile(r"\$j usage(?![A-Za-z0-9_.-])")
_USAGE = re.compile(rf"\$j usage '({_LABEL})' avoids ('{_LABEL}'(?: '{_LABEL}')*) ?;")
_QUOTED = re.compile(rf"'({_LABEL})'")


@dataclass(frozen=True, slots=True)
class UsageCommand:
    source: Directive
    target: str
    avoids: tuple[str, ...]

    @property
    def site(self) -> Site:
        anchor = self.source.preceding
        return Site(
            self.source.path,
            self.source.line,
            self.target or (anchor.label if anchor else "$j"),
        )

    @property
    def adjacent(self) -> bool:
        return (
            self.source.preceding is not None
            and self.source.preceding.label == self.target
        )


@dataclass(frozen=True, slots=True)
class UsageIndex:
    commands: tuple[UsageCommand, ...]
    # Keep one source per promise even when it occurs in several commands.
    promises: Mapping[tuple[str, str], Site]
    incomplete: tuple[Site, ...]


def usage_index(q: Queries) -> UsageIndex:
    commands = []
    promises: dict[tuple[str, str], Site] = {}
    incomplete = []
    for d in q.directives():
        text = " ".join(d.text.split())
        if not _START.match(text):
            continue
        m = _USAGE.fullmatch(text)
        cmd = UsageCommand(
            d, m[1] if m else "", tuple(_QUOTED.findall(m[2])) if m else ()
        )
        commands.append(cmd)
        # Adjacency is a convention (RV022). Always check a resolvable,
        # explicitly named theorem, even when a scope ends before the comment.
        target = q.declarations.get(cmd.target)
        if target is None or target.kind != "$p":
            incomplete.append(cmd.site)
            continue
        missing = False
        for ref in cmd.avoids:
            decl = q.declarations.get(ref)
            if decl is None or decl.kind != "$a":
                missing = True
                continue
            promises.setdefault((cmd.target, ref), cmd.site)
        if missing:
            incomplete.append(cmd.site)
    return UsageIndex(tuple(commands), MappingProxyType(promises), tuple(incomplete))
