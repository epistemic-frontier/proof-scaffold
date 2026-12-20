"""Bounded classical fallback for premise reconstruction.

Every split and every signed evaluation is materialized in ordinary RPN.
There is no truth-table oracle in the verified proof.
"""

from __future__ import annotations

from dataclasses import dataclass

from ._dual_rpn import RPN, Term
from .slice import Formula


@dataclass(frozen=True)
class _Expr:
    term: Term
    op: str
    children: tuple[_Expr, ...] = ()


def _read(r: RPN, f: Formula, atoms: dict[str, Term]) -> _Expr:
    pos = 1

    def parse() -> _Expr:
        nonlocal pos
        token = f[pos]
        pos += 1
        if token in atoms:
            return _Expr(atoms[token], token)
        if token == "-.":
            a = parse()
            return _Expr(r("wn", a.term), token, (a,))
        if token != "(":
            raise ValueError("unsupported formula")
        a = parse()
        op = f[pos]
        pos += 1
        b = parse()
        if f[pos] != ")":
            raise ValueError("unclosed formula")
        pos += 1
        rule = {"->": "wi", "<->": "wb", "/\\": "wa", "\\/": "wo"}[op]
        return _Expr(r(rule, a.term, b.term), op, (a, b))

    x = parse()
    if f != ("|-", *x.term.body):
        raise ValueError("formula changed")
    return x


def _evaluate(
    r: RPN, p: Term, expr: _Expr, env: dict[str, tuple[bool, Term]]
) -> tuple[bool, Term]:
    op = expr.op
    if not expr.children:
        return env[op]
    left = expr.children[0]
    a = left.term
    x, left_proof = _evaluate(r, p, left, env)
    if op == "-.":
        return (False, r("notnotd", p, a, left_proof)) if x else (True, left_proof)
    right = expr.children[1]
    b = right.term
    if op == "->" and not x:
        return True, r("pm2.21d", p, a, b, left_proof)
    if op == "\\/" and x:
        return True, r("orcd", p, a, b, left_proof)
    if op == "/\\" and not x:
        return False, r("nsyl", p, a, expr.term, left_proof, r("simpl", a, b))
    y, h = _evaluate(r, p, right, env)
    if op == "->":
        return (
            (True, r("a1d", p, b, a, h))
            if y
            else (False, r("jcnd", p, a, b, left_proof, h))
        )
    if op == "/\\":
        return (
            (True, r("jca", p, a, b, left_proof, h))
            if y
            else (False, r("nsyl", p, b, expr.term, h, r("simpr", a, b)))
        )
    if op == "\\/":
        if y:
            return True, r("olcd", p, b, a, h)
        na, nb = r("wn", a), r("wn", b)
        return False, r(
            "sylibr",
            p,
            r("wa", na, nb),
            r("wn", expr.term),
            r("jca", p, na, nb, left_proof, h),
            r("ioran", a, b),
        )
    if op != "<->":
        raise ValueError("unsupported connective")
    if x == y:
        return True, r("2thd" if x else "2falsed", p, a, b, left_proof, h)
    c, d, s, t = (a, b, left_proof, h) if x else (b, a, h, left_proof)
    return False, r(
        "nsyl",
        p,
        r("wi", c, d),
        expr.term,
        r("jcnd", p, c, d, s, t),
        r("biimp" if x else "biimpr", a, b),
    )


def entail(
    r: RPN,
    atoms: dict[str, Term],
    given: list[Term],
    want: Formula,
    *,
    max_tokens: int = 128,
) -> Term:
    """Prove H1 -> ... -> Hk -> target by cases, then discharge H1,...,Hk."""
    formula = _read(r, want, atoms)
    for h in reversed(given):
        e = _read(r, h.formula, atoms)
        formula = _Expr(r("wi", e.term, formula.term), "->", (e, formula))
    variables = [x for x in atoms if x in formula.term.body]
    if not 1 <= len(variables) <= 6 or len(formula.term.body) > max_tokens:
        raise ValueError("case budget")

    def split(p: Term | None, env: dict[str, tuple[bool, Term]]) -> Term:
        if len(env) == len(variables):
            if p is None:
                raise ValueError("empty assignment")
            sign, proof = _evaluate(r, p, formula, env)
            if not sign:
                raise ValueError("premises do not entail the requested obligation")
            return proof
        name = variables[len(env)]
        a = atoms[name]
        branches = []
        for bit, literal in ((True, a), (False, r("wn", a))):
            if p is None:
                branches.append(split(literal, {name: (bit, r("id", literal))}))
            else:
                change = {
                    k: (
                        b,
                        r(
                            "adantr",
                            p,
                            atoms[k] if b else r("wn", atoms[k]),
                            literal,
                            g,
                        ),
                    )
                    for k, (b, g) in env.items()
                }
                change[name] = (bit, r("simpr", p, literal))
                branches.append(split(r("wa", p, literal), change))
        if p is None:
            return r("pm2.61i", a, formula.term, *branches)
        return r("pm2.61dan", p, a, formula.term, *branches)

    proof = split(None, {})
    for h in given:
        first, formula = formula.children
        proof = r("ax-mp", first.term, formula.term, h, proof)
    return proof
