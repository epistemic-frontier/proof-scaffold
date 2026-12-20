"""Price alpha-equivalent proof fragments with shared definitions charged once."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from textwrap import fill
from typing import Literal

from ._coordinates import Term, Terms
from ._extraction import Edit, splice

Sharing = Literal["none", "logic", "all"]


@dataclass(slots=True)
class Group:
    term: Term
    children: tuple[int, ...]
    insert: int
    order: tuple[int, ...]
    call: int
    legal: bool
    body: int = 0
    price: int = 0
    uses: int = 0


def _wrap(tokens: list[str]) -> str:
    return fill(
        " ".join(tokens),
        width=78,
        initial_indent="    ",
        subsequent_indent="      ",
        break_long_words=False,
        break_on_hyphens=False,
    )


class SharingPlan:
    """Index alternatives together, then reprice each choice of caller roots."""

    def __init__(self, terms: Terms, mode: Sharing):
        self.terms = terms
        self.mode = mode
        self.ids: dict[Term, int] = {}
        self.keys: dict[tuple[object, ...], int] = {}
        self.groups: list[Group] = []

    def add(self, label: str, root: Term) -> None:
        # Traverse in source order so that every helper is available to all
        # callers, even if the first caller is an unselected alternative.
        insert = self.terms.layout.proofs[label].insert
        pending = [root]
        while pending:
            t = pending[-1]
            if t in self.ids:
                pending.pop()
                continue
            if missing := [c for c in t.children if c not in self.ids]:
                pending.extend(reversed(missing))
                continue
            pending.pop()
            vpos = {v: i for i, v in enumerate(t.variables)}
            epos = {e: i for i, e in enumerate(t.essentials)}
            floats = self.terms.floats
            key: tuple[object, ...]
            if t.label in self.terms.leaves:
                # The maps on each edge preserve repeated variables, their
                # types, ordered hypothesis identities and sharing patterns.
                key = (
                    self.terms.leaves[t.label].kind,
                    tuple(
                        (floats[x].formula[0], vpos[x]) if x in vpos else x
                        for x in t.formula
                    ),
                )
            else:
                key = (
                    t.label,
                    tuple(
                        (
                            self.ids[c],
                            tuple(vpos[x] for x in c.variables),
                            tuple(epos[e] for e in c.essentials),
                        )
                        for c in t.children
                    ),
                )
            if key not in self.keys:
                self.keys[key] = len(self.groups)
                call = 1 + len(vpos) + len(epos)
                legal = (
                    bool(t.children)
                    and t.size > call
                    and t.available <= insert
                    and (self.mode == "all" or t.formula[0] == "|-")
                )
                if legal:
                    mandatory = set(t.formula)
                    for e in t.essentials:
                        mandatory.update(self.terms.leaves[e].formula)
                    legal = mandatory.issuperset(t.variables)
                order = (
                    tuple(
                        sorted(
                            range(len(t.variables)),
                            key=lambda i: self.terms.positions[
                                floats[t.variables[i]].label
                            ],
                        )
                    )
                    if legal
                    else ()
                )
                self.groups.append(
                    Group(
                        t,
                        tuple(self.ids[c] for c in t.children),
                        insert,
                        order,
                        call,
                        legal,
                    )
                )
            self.ids[t] = self.keys[key]

    def price(self, roots: dict[str, Term], limit: int) -> tuple[int, frozenset[int]]:
        """Iterate the cut set to a fixed point or cycle. Keep the cheapest plan."""
        best = sum(t.size for t in roots.values())
        cuts: frozenset[int] = frozenset()
        winner = cuts
        if self.mode == "none" or limit == 0:
            return best, winner
        groups = self.groups
        calls = [self.ids[t] for t in roots.values()]
        seen: set[frozenset[int]] = set()
        for _ in range(12):
            if cuts in seen:
                break
            seen.add(cuts)
            for i, g in enumerate(groups):
                g.body = 1 + sum(groups[c].price for c in g.children)
                g.price = g.call if i in cuts else g.body
                g.uses = 0
            total = sum(groups[i].price for i in calls) + sum(
                groups[i].body for i in cuts
            )
            if (total, len(cuts)) < (best, len(winner)):
                winner, best = cuts, total
            for i in calls:
                groups[i].uses += 1
            proposals = []
            for i in reversed(range(len(groups))):
                g = groups[i]
                gain = g.uses * (g.body - g.call) - g.body
                if g.legal and gain > 0:
                    proposals.append((-gain, i))
                for c in g.children:
                    groups[c].uses += 1 if i in cuts else g.uses
            cuts = frozenset(i for _, i in sorted(proposals)[:limit])
        return best, winner

    def render(
        self,
        raw: bytes,
        original: dict[str, Term],
        roots: dict[str, Term],
        cuts: frozenset[int],
        prefix: str,
    ) -> tuple[bytes, list[str]]:
        layout = self.terms.layout
        names: dict[int, str] = {}
        serial = 0
        for i in sorted(cuts):
            while True:
                serial += 1
                name = f"{prefix}{serial}"
                if name not in layout.occupied and all(
                    f"{name}.{j+1}" not in layout.occupied
                    for j in range(len(self.groups[i].term.essentials))
                ):
                    break
            names[i] = name

        def emit(
            term: Term, renamed: dict[str, str], definition: bool = False
        ) -> list[str]:
            todo: list[Term | str] = [term]
            out = []
            while todo:
                t = todo.pop()
                if isinstance(t, str):
                    out.append(renamed.get(t, t))
                    continue
                group = self.ids.get(t)
                if (
                    group is not None
                    and group in names
                    and not (definition and t is term)
                ):
                    out.extend(
                        self.terms.floats[t.variables[j]].label
                        for j in self.groups[group].order
                    )
                    out.extend(renamed.get(k, k) for k in t.essentials)
                    out.append(names[group])
                else:
                    todo.append(t.label)
                    todo.extend(reversed(t.children))
            return out

        edits: list[Edit] = []
        blocks: dict[int, list[str]] = defaultdict(list)
        for i, name in names.items():
            g = self.groups[i]
            t = g.term
            rename = {k: f"{name}.{j+1}" for j, k in enumerate(t.essentials)}
            lines = ["${"] + [f"  $d {x} {y} $." for x, y in sorted(t.dv)]
            lines.extend(
                _wrap([v, "$e", *self.terms.leaves[k].formula, "$."])
                for k, v in rename.items()
            )
            lines.extend(
                [
                    _wrap([name, "$p", *t.formula, "$="]),
                    _wrap([*emit(t, rename, True), "$."]),
                    "$}",
                ]
            )
            blocks[g.insert].append("\n".join(lines))
        for pos, text in blocks.items():
            edits.append((pos, pos, ("\n\n" + "\n\n".join(text) + "\n").encode()))
        for label, root in roots.items():
            steps = emit(root, {})
            if root is original[label] and steps == list(root.steps()):
                continue
            span = layout.proofs[label]
            edits.append((span.start, span.end, ("\n" + _wrap(steps) + " ").encode()))
        return splice(raw, edits), list(names.values())
