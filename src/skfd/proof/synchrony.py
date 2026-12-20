"""Find shared subsequences in checked composition formulas and test phase loss.

Matches are search hints. A witness here does not prove an analytic assertion.
Only frame matching, inlining and Metamath validation can license a proof edit.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from .cost import Entry
from .slice import Contract, Formula
from .witness import Row


def mixed_rank(values: tuple[tuple[int, ...], ...]) -> int:
    """Minimum number of real separated products modulo arbitrary row/column sums."""
    if not values or not values[0] or any(len(row) != len(values[0]) for row in values):
        raise ValueError("expected a nonempty rectangle")
    if max(len(values), len(values[0])) > 32:
        raise ValueError("rectangle budget exceeded")
    base = values[0]
    a = [
        [Fraction(x - row[0] - y + base[0]) for x, y in zip(row, base, strict=True)]
        for row in values
    ]
    rank = 0
    for j in range(1, len(base)):
        p = next((i for i in range(rank, len(a)) if a[i][j]), None)
        if p is None:
            continue
        a[p], a[rank] = a[rank], a[p]
        pivot = [x / a[rank][j] for x in a[rank]]
        for i in range(rank + 1, len(a)):
            if a[i][j]:
                a[i] = [x - a[i][j] * y for x, y in zip(a[i], pivot, strict=True)]
        rank += 1
    return rank


def phase_table(order: int) -> Row:
    """Paired disk rotations with the observed value divided by the nonzero test point."""
    if order not in (2, 4):
        raise ValueError("only signs and quarter turns have rational coordinates")
    roots = ((1, 0), (0, 1), (-1, 0), (0, -1))[:: 4 // order]
    z = range(order)
    real = tuple(tuple(x * u + y * v for u, v in roots) for x, y in roots)
    imag = tuple(tuple(y * u - x * v for u, v in roots) for x, y in roots)
    compatible = []
    for i in z:
        for j in z:
            if (real[i][j], imag[i][j]) != roots[(i - j) % order]:
                raise ValueError("relative phase")
            if real[i][j] == 1 and not imag[i][j]:
                compatible.append([i, j])
    # A 2x2 alternating difference extended by zero elsewhere.
    k = order // 2
    dual = ((0, 0, 1), (0, k, -1), (k, 0, -1), (k, k, 1))
    gap = sum(real[i][j] * w for i, j, w in dual)
    if gap != 4 or compatible != [[i, i] for i in z]:
        raise ValueError("bad phase certificate")
    return dict(
        order=order,
        unit_roots=roots,
        relative_real=real,
        relative_imag=imag,
        compatible=compatible,
        mixed_rank_real=mixed_rank(real),
        mixed_rank_imag=mixed_rank(imag),
        opposite_minor=dual,
        normalized_gap=gap,
    )


def _match(pat: str, actual: Formula) -> dict[str, str] | None:
    p = pat.split()
    if len(p) != len(actual):
        return None
    env: dict[str, str] = {}
    for a, b in zip(p, actual, strict=True):
        if (env.setdefault(a[1:], b) if a.startswith("@") else a) != b:
            return None
    return env


def _between(tokens: Formula, start: int, op: str, cl: str) -> int | None:
    if start >= len(tokens) or tokens[start] != op:
        return None
    depth = 0
    for i in range(start, len(tokens)):
        depth += int(tokens[i] == op) - int(tokens[i] == cl)
        if not depth:
            return i
    return None


def joint(f: Formula, types: dict[str, str]) -> list[Row]:
    """Parse a restricted E.k E.s in {..} E.w in {..} (...) prefix.

    The two observation maps must use the very same unrebound k. A hit
    in a second formula or an adjacent existential is never joined by name.
    """
    if not {"~~>u", "~~>", "o.", "E."}.issubset(f) or len(f) > 8192:
        return []
    ans = []
    for i in range(len(f) - 8):
        if f[i] != "E." or f[i + 2] != "E." or f[i + 4] != "e.":
            continue
        k, s = f[i + 1], f[i + 3]
        a = _between(f, i + 5, "{", "}")
        if a is None or a + 4 >= len(f) or f[a + 1] != "E." or f[a + 3] != "e.":
            continue
        w = f[a + 2]
        b = _between(f, a + 4, "{", "}")
        if (
            b is None
            or len({k, s, w}) != 3
            or any(types.get(x) != "setvar" for x in (k, s, w))
        ):
            continue
        e = _between(f, b + 1, "(", ")")
        if e is None:
            continue
        body = f[b + 1 : e + 1]
        if body[:7] != ("(", "(", k, ":", "NN", "-->", "NN"):
            continue
        # Fail closed on a shadow, extra occurrence or a substituted index.
        if any(
            body[j] in {k, s, w}
            and body[j - 1] in {"E.", "A.", "E!", "E*", "{", "[", "|^|", "U_"}
            for j in range(1, len(body))
        ):
            continue
        if any(
            body[j] in {k, s, w} and body[j + 1] == "e." and body[j - 1] == "("
            for j in range(1, len(body) - 1)
        ):
            continue
        calls = [
            (j, body[j - 1])
            for j in range(2, len(body) - 2)
            if body[j - 2] == "(" and body[j : j + 3] == ("o.", k, ")")
        ]
        if (
            len(calls) != 2
            or body.count(k) != 5
            or body.count(s) != 1
            or body.count(w) != 1
        ):
            continue
        (p, h), (q, back) = calls
        if h == back or any(types.get(x) not in ("class", "setvar") for x in (h, back)):
            continue
        if not (
            "~~>" in body[p:q]
            and "~~>u" in body[q:]
            and s in body[p:q]
            and w in body[q:]
        ):
            continue
        ans.append(
            dict(
                offset=i,
                selector=k,
                forward=h,
                left=back,
                point_limit=s,
                compact_limit=w,
            )
        )
    return ans


_ID = "( @g o. @f ) = ( _I |` @a )"
_SEQ = "( ( @l ` @i ) o. ( @h ` @i ) ) = ( _I |` @a )"
_TRANSFER = "|- ( ( @p /\\ @t e. NN ) -> ( ( ( @l o. @n ) ` @t ) o. ( ( @h o. @n ) ` @t ) ) = ( _I |` @a ) )"


def _transfer(c: Contract, types: dict[str, str]) -> Row | None:
    env = _match(_TRANSFER, c.conclusion)
    hyps = [h.formula for h in c.hypotheses if h.kind == "$e"]
    if not env or len(hyps) != 2:
        return None
    fn = _match("|- ( @p -> @n : NN --> NN )", hyps[0])
    pair = _match("|- ( ( @p /\\ @i e. NN ) -> " + _SEQ + " )", hyps[1])
    if not fn or not pair:
        return None
    if any(val != env.get(name, val) for name, val in (*fn.items(), *pair.items())):
        return None
    env.update(pair)
    if len(set(env.values())) != len(env) or any(
        types.get(env[k]) != ty
        for k, ty in {
            "p": "wff",
            "t": "setvar",
            "i": "setvar",
            "n": "class",
            "l": "class",
            "h": "class",
            "a": "class",
        }.items()
    ):
        return None
    return dict(
        bindings=env,
        common_selector=env["n"],
        forward=env["h"],
        left=env["l"],
        index=env["i"],
        domain=env["a"],
        disjoint=sorted(c.disjoint),
    )


def identify(c: Contract) -> Row | None:
    fields = [c.conclusion, *(h.formula for h in c.hypotheses if h.kind == "$e")]
    if not any("o." in f and ("_I" in f or "~~>u" in f) for f in fields):
        return None
    types = {h.formula[1]: h.formula[0] for h in c.hypotheses if h.kind == "$f"}
    result: Row = {}
    for pos, f in enumerate(fields):
        if "o." not in f:
            continue
        if "_I" in f:
            for pat, role in ((_ID, "left_inverse"), (_SEQ, "indexed_pair")):
                size = len(pat.split())
                for j, t in enumerate(f):
                    if t != "_I" or j < size - 4:
                        continue
                    sub = _match(pat, f[j - size + 4 : j + 4])
                    if sub and all(v in types for v in sub.values()):
                        result.setdefault(role, dict(field=pos, slots=sub))
                        break
        hits = joint(f, types)
        if hits:
            result.setdefault("joint_selector", dict(field=pos, uses=hits))
    candidate = _transfer(c, types)
    if candidate:
        result["transport_rule"] = candidate
    return result or None


@dataclass(frozen=True)
class Selection:
    hits: dict[str, Row]

    def describe(self) -> Row:
        rules = [k for k, r in self.hits.items() if "transport_rule" in r]
        phases = (
            [phase_table(n) for n in (2, 4)]
            if rules and any("joint_selector" in r for r in self.hits.values())
            else []
        )
        return dict(
            schema="skfd.synchrony.v1",
            matches=self.hits,
            rules=rules,
            phase_tests=phases,
        )

    def neighborhood(
        self, entries: Mapping[str, Entry], allowed: Iterable[str]
    ) -> tuple[str, ...]:
        universe = set(allowed)
        chosen = universe.intersection(self.hits)
        if not any(
            "joint_selector" in self.hits[k] or "indexed_pair" in self.hits[k]
            for k in chosen
        ):
            return ()
        for _ in range(2):
            chosen.update(
                {
                    d
                    for k in chosen
                    for d in entries[k].cost.dependencies
                    if d in universe
                }
            )
        return tuple(k for k in entries if k in chosen)


def find(contracts: Iterable[tuple[str, Contract]]) -> Selection:
    return Selection({k: v for k, c in contracts if (v := identify(c))})
