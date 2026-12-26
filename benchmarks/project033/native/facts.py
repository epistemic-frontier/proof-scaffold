"""Write an audit stream for one accepted single-file snapshot, outside timings."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path

from skfd.analysis import Fact, Snapshot, analyze


def rows(facts: Snapshot) -> Iterator[list[object]]:
    if (
        facts.unavailable.keys() - {Fact.PROOFS, Fact.DISTINCT, Fact.DIRECTIVES}
        or facts.imports
    ):
        raise ValueError(f"Need all local facts: {facts.unavailable}")
    for token in sorted(facts._constants):
        origin = facts.constant_owner(token)
        assert origin is not None
        yield ["C", token, origin.owner, origin.site.line]
    for name, decl in facts.declarations.items():
        here = facts.owner(name)
        yield [
            "D",
            decl.site.line,
            name,
            decl.kind,
            decl.formula,
            here.owner if here else None,
        ]
        if decl.kind == "$e":
            continue
        start, note = facts._description_lines[name]
        yield ["N", name, start, note]
        frame = facts.contract(name)
        assert frame.conclusion == decl.formula
        earlier = facts.earlier(name)
        yield [
            "F",
            name,
            [(h.kind, h.label, h.formula) for h in frame.hypotheses],
            sorted(frame.disjoint),
            earlier.label if earlier else None,
        ]
        if decl.kind == "$p":
            refs = facts.references(name)
            yield [
                "P",
                name,
                refs.compressed,
                refs.labels,
                list(facts.direct_calls(name).items()),
            ]


if __name__ == "__main__":
    for row in rows(analyze(Path(sys.argv[1]))):
        print(json.dumps(row))
