"""A conservative reader for restricted set.mm formulas, independent of labels.

This is an interpreted fragment, not a grammar supplied by the MM kernel.
Introduce fresh slots at binders, not at variable names. Never infer that
two different expansions of a definition must choose the same witnesses.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import TypeAlias

from .slice import Contract, Formula
from .witness import Row

Point: TypeAlias = tuple[Fraction, Fraction]
Term: TypeAlias = int | Point
Call: TypeAlias = tuple[Term, Term, Term]  # left, through, right
Blocks: TypeAlias = tuple[tuple[int, ...], ...]
AND = "/\\"


class Outside(ValueError):
    """No semantic claim outside the recognized fragment."""


def require(test: bool, reason: str = "unsupported formula") -> None:
    if not test:
        raise Outside(reason)


def _split(body: Formula, op: str) -> list[Formula]:
    parts = []
    stack: list[str] = []
    delim = {"(": ")", "<.": ">.", "{": "}"}
    i = 0
    for j, t in enumerate(body):
        if t in delim:
            stack.append(delim[t])
        elif t in delim.values():
            require(bool(stack) and stack.pop() == t)
        elif not stack and t == op:
            parts.append(body[i:j])
            i = j + 1
    require(not stack)
    parts.append(body[i:])
    return parts


def _conj(body: Formula) -> list[Formula]:
    if body[:1] == ("(",) and body[-1:] == (")",):
        depth = 0
        for token in body[:-1]:
            depth += int(token == "(") - int(token == ")")
            if depth == 0:
                return [body]
        parts = _split(body[1:-1], AND)
        if len(parts) > 1:
            return [leaf for p in parts for leaf in _conj(p)]
    return [body]


def _integer(f: Formula) -> Fraction:
    neg = f[:1] == ("-u",)
    value = f[1:] if neg else f
    require(len(value) == 1 and value[0] in tuple("0123456789"), "unsupported literal")
    return Fraction(int(value[0]) * (-1 if neg else 1))


def _term(f: Formula, env: dict[str, int]) -> Term:
    if len(f) == 1 and f[0] in env:
        return env[f[0]]
    require(f[:1] == ("<.",) and f[-1:] == (">.",), "unbound or nonliteral point")
    parts = _split(f[1:-1], ",")
    require(len(parts) == 2)
    return _integer(parts[0]), _integer(parts[1])


def _weight_blocks(body: Formula, args: Formula, variables: set[str]) -> Blocks:
    """Validate every atom, including normalization, under its own quantifiers."""
    groups = []
    axes = []
    i, j, k = args
    for part in _conj(body):
        require(
            len(part) > 8
            and part[0:4:2] == ("E.", "e.")
            and part[3:5] == ("RR", "E.")
            and part[6:8] == ("e.", "RR"),
            "expected consecutive real existentials",
        )
        s, t = part[1], part[5]
        require(
            {s, t} <= variables and len({s, t, i, j, k}) == 5,
            "captured interval argument",
        )
        atoms = _conj(part[8:])
        for text in (f"0 <_ {s}", f"0 <_ {t}", f"( {s} + {t} ) = 1"):
            target = tuple(text.split())
            require(target in atoms, "missing normalization")
            atoms.remove(target)
        block = []
        for axis, proj in enumerate(("1st", "2nd")):
            lhs = f"( ( {s} x. ( {proj} ` {i} ) ) + ( {t} x. ( {proj} ` {j} ) ) )"
            target = tuple(f"{lhs} = ( {proj} ` {k} )".split())
            if target in atoms:
                atoms.remove(target)
                block.append(axis)
        require(
            bool(block) and not atoms, "unrecognized coordinate or extra constraint"
        )
        groups.append(tuple(block))
        axes.extend(block)
    require(sorted(axes) == [0, 1], "incomplete interval definition")
    return tuple(sorted(groups))


def _disk(f: Formula, domain: str, variables: set[str]) -> int:
    require(len(f) >= 9)
    x, y = f[5], f[7]
    require(x != y and {x, y} <= variables)
    r = f[-3]
    expected = rf"|- {domain} = {{ <. {x} , {y} >. | ( {x} e. RR /\ {y} e. RR /\ ( ( {x} ^ 2 ) + ( {y} ^ 2 ) ) < {r} ) }}"
    require(
        f == tuple(expected.split()) and r in tuple("123456789"),
        "unrecognized point domain",
    )
    return int(r)


def _metric(f: Formula, domain: str, variables: set[str], square: int) -> str:
    require(len(f) > 12)
    op, i, j = f[1], f[4], f[8]
    require(i != j and {i, j} <= variables)

    def g(a: str, b: str) -> str:
        return f"( {square} - ( ( ( 1st ` {a} ) x. ( 1st ` {b} ) ) + ( ( 2nd ` {a} ) x. ( 2nd ` {b} ) ) ) )"

    text = f"|- {op} = ( {i} e. {domain} , {j} e. {domain} |-> ( ( {g(i,j)} ^ 2 ) / ( {g(i,i)} x. {g(j,j)} ) ) )"
    require(f == tuple(text.split()), "missing or unsupported metric")
    return op


def relevant(c: Contract) -> bool:
    return any(
        h.kind == "$e"
        and "|->" in h.formula
        and "E." in h.formula
        and "1st" in h.formula
        and "RR" in h.formula
        for h in c.hypotheses
    )


@dataclass(frozen=True)
class Problem:
    square: int
    blocks: Blocks
    negative: bool
    prefix: tuple[str, ...]
    calls: tuple[Call, ...]
    comparison: tuple[int, ...]
    guard: tuple[int, ...]

    def scope(self) -> Row:
        # Point IDs are de Bruijn levels. Local IDs are (expansion, binder block).
        return dict(
            polarity="search_under_negation" if self.negative else "positive",
            points=[
                dict(
                    slot=i,
                    kind=q,
                    universal_inputs=[j for j in range(i) if self.prefix[j] == "A."]
                    if q == "E."
                    else [],
                )
                for i, q in enumerate(self.prefix)
            ],
            intervals=[
                dict(
                    site=i,
                    arguments=[
                        t if isinstance(t, int) else list(map(str, t)) for t in call
                    ],
                    point_inputs=sorted({t for t in call if isinstance(t, int)}),
                    weights=[
                        dict(slots=[f"{i}.{j}.0", f"{i}.{j}.1"], axes=block)
                        for j, block in enumerate(self.blocks)
                    ],
                )
                for i, call in enumerate(self.calls)
            ],
            metric_inputs=self.comparison,
            distinct=self.guard,
            radius_squared=self.square,
        )


def _read(c: Contract) -> Problem:
    formulas = [h.formula for h in c.hypotheses if h.kind == "$e"]
    require(len(formulas) in (2, 3), "extra assumptions")
    variables = {
        h.formula[1]
        for h in c.hypotheses
        if h.kind == "$f" and h.formula[0] == "setvar"
    }
    classes = {
        h.formula[1] for h in c.hypotheses if h.kind == "$f" and h.formula[0] == "class"
    }
    source = [f for f in formulas if "|->" in f and "E." in f]
    require(
        len(source) == 1 and len(source[0]) > 20,
        "missing or ambiguous interval definition",
    )
    f = source[0]
    op, i, domain, j, k = f[1], f[4], f[6], f[8], f[13]
    expect = f"|- {op} = ( {i} e. {domain} , {j} e. {domain} |-> {{ {k} e. {domain} |"
    header = tuple(expect.split())
    require(
        f[: len(header)] == header
        and f[-2:] == ("}", ")")
        and {i, j, k} <= variables
        and len({i, j, k}) == 3
    )
    require(op != domain and {op, domain} <= classes)
    blocks = _weight_blocks(f[len(header) : -2], (i, j, k), variables)
    formulas.remove(f)
    disks = [d for d in formulas if d[:2] == ("|-", domain)]
    require(len(disks) == 1, "missing point domain")
    square = _disk(disks[0], domain, variables)
    formulas.remove(disks[0])
    metric = None
    if formulas:
        metric = _metric(formulas[0], domain, variables, square)
        require(metric in classes - {op, domain})

    require(c.conclusion[:1] == ("|-",))
    body = c.conclusion[1:]
    negative = body[:1] == ("-.",)
    if negative:
        body = body[1:]
    env: dict[str, int] = {}
    prefix: list[str] = []
    guard: tuple[int, ...] = ()
    while body:
        if body[0] in {"E.", "A."}:
            require(
                len(body) > 4 and body[2:4] == ("e.", domain) and body[1] in variables,
                "unsupported quantifier",
            )
            env[body[1]] = len(prefix)
            prefix.append(body[0])
            body = body[4:]
        elif (
            len(body) > 6
            and body[0] == "("
            and body[2] == "=/="
            and body[4] == "->"
            and body[-1] == ")"
        ):
            require(not guard and body[1] in env and body[3] in env)
            guard = (env[body[1]], env[body[3]])
            body = body[5:-1]
        else:
            break

    calls: list[Call] = []
    comparison: tuple[int, ...] = ()
    for leaf in _conj(body):
        parts = _split(leaf, "e.")
        if len(parts) == 2:
            rhs = parts[1]
            require(rhs[:1] == ("(",) and rhs[-1:] == (")",))
            ends = _split(rhs[1:-1], op)
            require(len(ends) == 2, "unrecognized interval call")
            calls.append(
                (_term(ends[0], env), _term(parts[0], env), _term(ends[1], env))
            )
        else:
            require(not comparison and len(leaf) == 11 and metric is not None)
            require(
                leaf[::2] == ("(", metric, ")", "(", metric, ")") and leaf[5] == "="
            )
            names = (leaf[1], leaf[3], leaf[7], leaf[9])
            require(all(n in env for n in names))
            comparison = tuple(env[n] for n in names)
    require(bool(calls) and (metric is None) == (not comparison))
    return Problem(
        square, blocks, negative, tuple(prefix), tuple(calls), comparison, guard
    )


def parse(c: Contract) -> Problem:
    require(
        len(c.conclusion) < 1024 and all(len(h.formula) < 1024 for h in c.hypotheses),
        "formula budget",
    )
    try:
        return _read(c)
    except RecursionError as e:
        raise Outside("formula nesting budget") from e
