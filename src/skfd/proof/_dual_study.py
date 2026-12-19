"""Emit independent, scoped Metamath derivations; never import them into an edit."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from textwrap import fill

from ._dual_diagonal import diagonal
from ._dual_rpn import RPN, Term
from ._extraction import Layout, encode
from .slice import Contract, Hypothesis


def _block(r: RPN, frame: Contract, goals: Sequence[tuple[str, Term]]) -> bytes:
    lines = ["${"]
    lines.extend(f"  $d {a} {b} $." for a, b in sorted(frame.disjoint))
    for h in frame.hypotheses:
        if h.kind == "$e":
            lines.append(
                fill(
                    f"{h.label} $e {' '.join(h.formula)} $.",
                    width=76,
                    initial_indent="  ",
                    subsequent_indent="    ",
                    break_long_words=False,
                )
            )
    for label, out in goals:
        restricted = Contract.from_active(
            frame.hypotheses,
            out.formula,
            frozenset(h.formula[1] for h in frame.hypotheses if h.kind == "$f"),
            frame.disjoint,
        )
        enc = encode(r.entries, restricted, out.proof, True)
        lines.append(
            fill(
                f"{label} $p {' '.join(out.formula)} $=",
                width=76,
                initial_indent="  ",
                subsequent_indent="    ",
                break_long_words=False,
            )
        )
        lines.append(enc.text.decode("ascii").strip("\n") + "$.")
    lines.append("$}")
    return ("\n" + "\n".join(lines) + "\n").encode("ascii")


def extension_study(r: RPN, layout: Layout) -> bytes:
    given, positive, negative, reply = diagonal(r)
    names = set("xzDPGIXY")
    floats = tuple(h for _, h in layout.globals if h.formula[1] in names)
    if len(floats) != len(names):
        raise ValueError("expected the set.mm Tarski variable context")
    ess = tuple(Hypothesis("$e", t.proof[0], t.formula) for t in given)
    dv = frozenset((a, b) if a < b else (b, a) for a in "xz" for b in names if a != b)
    frame = Contract(floats + ess, positive.formula, dv)
    return (
        b"\n$( Nonzero reference segment. Choose after the start, then test a constant choice. $)"
        + _block(
            r, frame, [("dtextend", positive), ("dtdiag", negative), ("dtreply", reply)]
        )
    )


def support_study(r: RPN, frame: Contract, out: Term) -> bytes:
    renames = {
        h.label: f"dtsep.{j}"
        for j, h in enumerate((h for h in frame.hypotheses if h.kind == "$e"), 1)
    }
    renamed = tuple(
        replace(h, label=renames.get(h.label, h.label)) for h in frame.hypotheses
    )
    proof = tuple(renames.get(k, k) for k in out.proof)
    return (
        b"\n$( Common weights imply support at most one, whereas the two rows give four. $)"
        + _block(
            r, replace(frame, hypotheses=renamed), [("dtsep", Term(out.formula, proof))]
        )
    )
