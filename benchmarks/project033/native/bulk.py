"""One full Rust audit export into R17 Snapshot, then unmodified Python Plan.run."""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from time import perf_counter
from types import MappingProxyType
from typing import cast

from skfd.analysis import Declaration, Fact, Origin, References, Site, Snapshot
from skfd.lint import plan
from skfd.proof.slice import Contract, Hypothesis

Export = Callable[[str], tuple[bytes, list[float]]]


def restore(entry: str, payload: bytes) -> Snapshot:
    declarations: dict[str, Declaration] = {}
    notes: dict[str, tuple[int, str]] = {}
    contracts: dict[str, Contract] = {}
    earlier: dict[str, Site] = {}
    labels: dict[str, Origin] = {}
    constants: dict[str, Origin] = {}
    references: dict[str, References] = {}
    calls: dict[str, tuple[tuple[str, ...], tuple[int, ...]]] = {}
    pool: dict[str, str] = {}
    hyps: dict[str, Hypothesis] = {}

    def intern(s: str) -> str:
        return pool.setdefault(s, s)

    # Only the companion kernel supplies this private, in-memory audit stream.
    for raw in io.BytesIO(payload):
        r = json.loads(raw)
        if r[0] == "C":
            _, token, owner, line = r
            constants[token] = Origin(owner, Site(entry, line, token))
        elif r[0] == "D":
            _, line, name, kind, formula, owner = r
            site = Site(entry, line, intern(name))
            declarations[name] = Declaration(
                site, intern(kind), tuple(map(intern, formula))
            )
            if owner is not None:
                labels[name] = Origin(intern(owner), site)
        elif r[0] == "N":
            _, name, start, text = r
            notes[intern(name)] = (start, text)
        elif r[0] == "F":
            _, name, context, pairs, prior = r
            active = []
            for kind, label, formula in context:
                if label not in hyps:
                    hyps[label] = Hypothesis(
                        intern(kind), intern(label), tuple(map(intern, formula))
                    )
                active.append(hyps[label])
            contracts[intern(name)] = Contract(
                tuple(active),
                declarations[name].formula,
                frozenset((intern(x), intern(y)) for x, y in pairs),
            )
            if prior is not None:
                earlier[intern(name)] = declarations[prior].site
        elif r[0] == "P":
            _, name, packed, refs, invoked = r
            references[intern(name)] = References(packed, tuple(map(intern, refs)))
            calls[intern(name)] = (
                tuple(intern(a) for a, _ in invoked),
                tuple(b for _, b in invoked),
            )
        else:
            raise ValueError(f"Unknown audit row {r[0]}")
    return Snapshot(
        entry=entry,
        imports={},
        compared_imports=(),
        declarations=MappingProxyType(declarations),
        unavailable={
            k: "Not in R18 audit stream"
            for k in (Fact.PROOFS, Fact.DISTINCT, Fact.DIRECTIVES)
        },
        _description_lines=MappingProxyType(notes),
        _exports={},
        _contracts=MappingProxyType(contracts),
        _earlier=MappingProxyType(earlier),
        _labels=MappingProxyType(labels),
        _constants=MappingProxyType(constants),
        _references=MappingProxyType(references),
        _calls=MappingProxyType(calls),
    )


def main(entry: Path, targets: list[str]) -> None:
    export = cast(Export, import_module("skfd_analysis_baseline").export_facts)
    path = str(entry.resolve())
    start = perf_counter()
    payload, stages = export(path)
    exported = perf_counter()
    size = len(payload)
    facts = restore(path, payload)
    del payload
    restored = perf_counter()
    report = plan(targets=targets).run(facts)
    reviewed = perf_counter()
    print(
        json.dumps(
            dict(
                ok=True, files=1, changed=[], diagnostics=[], review=[report.to_dict()]
            )
        )
    )
    done = perf_counter()
    print(
        json.dumps(
            dict(
                stages_s=stages,
                call_s=exported - start,
                bridge_s=exported - start - sum(stages),
                audit_bytes=size,
                restore_s=restored - exported,
                python_review_s=reviewed - restored,
                python_emit_s=done - reviewed,
            )
        ),
        file=sys.stderr,
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
