"""Immutable snapshots of the dated DONE rows in two explicit changes-set tables."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .facts import Site

_DATE = re.compile(r"[0-9]{1,2}-[A-Za-z]{3}-[0-9]{2}(?:[0-9]{2})?")
_LABEL = re.compile(r"[a-zA-Z0-9_.-]+")
_RANGE = re.compile(r"~ ([A-Za-z0-9_.-]+) to ~ ([A-Za-z0-9_.-]+)(?:\s|:|$)")


@dataclass(frozen=True, slots=True)
class Change:
    site: Site
    date: str
    new: str | None
    same: bool

    @property
    def key(self) -> tuple[str, str, str | None, bool]:
        return self.date, self.site.label, self.new, self.same


@dataclass(frozen=True, slots=True)
class Collective:
    """A prefix, an inclusive old-label range, or an unbounded section note."""

    site: Site
    date: str
    prefix: str = ""
    span: tuple[str, str] | None = None
    note: str = ""

    @property
    def key(self) -> tuple[str, str, tuple[str, str] | None, str]:
        return self.date, self.prefix, self.span, self.note


def _rows(
    path: Path, logical: Path | None = None
) -> tuple[list[Change], list[Collective]]:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected regular changes table: {path}")
    rows = []
    groups = []
    done = False
    for line, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if raw.strip() == "DONE:":
            done = True
            continue
        cols = raw.split(None, 3)
        if not done or len(cols) < 3 or not _DATE.fullmatch(cols[0]):
            continue
        date, old, dest = cols[:3]
        date = date.removeprefix("0") if date[1] != "-" else date
        site = Site(str(logical or path), line, old)
        same = dest.lower() in ("[same]", "[--same--]")
        if old.endswith("*") and _LABEL.fullmatch(old[:-1]) and same:
            groups.append(Collective(site, date, prefix=old[:-1]))
        elif old == "~":
            if match := _RANGE.match(" ".join(raw.split()[1:])):
                groups.append(Collective(site, date, span=(match[1], match[2])))
        elif not old.strip("-") and not dest.strip("-") and len(cols) == 4:
            text = " ".join(cols[3].split())
            if re.match(r"Moved? ", text, re.IGNORECASE):
                groups.append(Collective(site, date, note=text))
        elif (
            _LABEL.fullmatch(old)
            and old.strip("-")
            and (same or _LABEL.fullmatch(dest))
        ):
            target = old if same else dest if dest.strip("-") else None
            rows.append(Change(site, date, target, same))
    if not done:
        raise ValueError(f"Missing DONE: heading in {logical or path}")
    return rows, groups


@dataclass(frozen=True)
class ChangeLog:
    base: str
    head: str
    added: tuple[Change, ...]
    groups: tuple[Collective, ...] = ()

    @classmethod
    def compare(
        cls, base: Path, head: Path, *, logical: Path | None = None
    ) -> ChangeLog:
        """Cancel unchanged row keys including multiplicity, ignoring label-row notes."""
        old, prior_groups = _rows(base, logical)
        new, current_groups = _rows(head, logical)
        prior = Counter(r.key for r in old)
        added = []
        for row in new:
            if prior[row.key]:
                prior[row.key] -= 1
            else:
                added.append(row)
        counts = Counter(g.key for g in prior_groups)
        groups = []
        for item in current_groups:
            if counts[item.key]:
                counts[item.key] -= 1
            else:
                groups.append(item)
        return cls(
            str(logical or base), str(logical or head), tuple(added), tuple(groups)
        )
