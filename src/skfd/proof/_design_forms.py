"""Generate alternative expressions for a fixed Boolean transport.

An expression is bound once per (job, group element), including both
sides of every product check. Truth tables certify the candidate class
only. All uses need ordinary Metamath proofs.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache, reduce
from itertools import combinations, product
from operator import and_

from ._coherent_graph import STD, Task, Key, binary, encode, subst
from ._dual_rpn import RPN, leaf
from ._reversal_tautology import _read
from .premise_reversal import _parse
from .slice import Formula
from .witness import Perm


@lru_cache(maxsize=32)
def _env(names: Formula) -> tuple[dict[str, int], int]:
    n = 2 ** len(names)
    return {
        x: sum(1 << i for i in range(n) if i & (1 << j)) for j, x in enumerate(names)
    }, (1 << n) - 1


@lru_cache(maxsize=32768)
def _truth(f: Formula, names: Formula) -> int:
    atoms, bits = _env(names)
    return _parse(("|-", *f), atoms, bits, max_tokens=1024)[0]


def supports(t: Task, goal: Formula) -> tuple[Perm, ...]:
    """All inclusion-minimal ordered supports, including a possible empty one."""
    bits = _env(t.names)[1]
    bad = bits ^ _truth(goal, t.names)
    hs = [_truth(h, t.names) for h in t.hyp]
    found: list[Perm] = []
    for k in range(len(hs) + 1):
        for pick in combinations(range(len(hs)), k):
            if any(set(prev).issubset(pick) for prev in found):
                continue
            if not reduce(and_, (hs[i] for i in pick), bad):
                found.append(pick)
    if not found:
        raise ValueError("no support for a transported premise")
    return tuple(found)


@lru_cache(maxsize=8192)
def forms(pub: Formula, u: str, mask: int) -> tuple[Formula, ...]:
    original = encode(pub, u, mask, True)
    out = [original, encode(pub, u, mask)]
    # Two-variable affine shifts. Both orders preserve the private leaf.
    for a, b in combinations(pub, 2):
        f = binary((a,), "<->", binary((b,), "<->", (u,)))
        if f == original:
            out.append(binary((b,), "<->", binary((a,), "<->", (u,))))
    # A disjunction of two equivalence tests. Orient each independently.
    if len(original) == 17:
        p, q, r, s = (original[i] for i in (3, 5, 9, 11))

        def test(a: str, b: str) -> Formula:
            return binary((a,), "<->", (b,))

        def disj(f: Formula, g: Formula) -> Formula:
            return binary(binary(f, "\\/", g), "<->", (u,))

        if original == disj(test(p, q), test(r, s)):
            for left, right in product(
                (test(p, q), test(q, p)), (test(r, s), test(s, r))
            ):
                out.append(disj(left, right))
    names = (*pub, u)
    n = 1 << len(pub)
    for f in out:
        if _truth(f, names) != (((mask << n) | mask) ^ _env(names)[0][u]):
            raise ValueError("candidate expression changed the lift")
    return tuple(dict.fromkeys(out))


def mapping(t: Task, g: int, form: Formula) -> dict[str, Formula]:
    base: dict[str, Formula] = {
        x: (t.public[i],) for x, i in zip(t.public, t.space.group[g], strict=True)
    }
    base[t.hidden] = form
    return base


def law(t: Task, terms: Sequence[Formula], g: int, h: int) -> Formula:
    return binary(
        subst(terms[g], mapping(t, h, terms[h])), "<->", terms[t.space.table[g][h]]
    )


def guarded_variants(r: RPN, key: Key) -> Formula:
    """G -> (P <-> U), H -> (U <-> Q), with either orientation of each test."""
    if len(key.hypotheses) != 2 or "\\/" not in key.target or len(key.target) != 25:
        return ()
    env = {x: leaf("w" + x, "wff", x) for x in STD}
    a, b = (_read(r, ("|-", *h), env) for h in key.hypotheses)
    if any(f.op != "->" or f.children[1].op != "<->" for f in (a, b)):
        return ()
    g, h = a.children[0].term, b.children[0].term
    p, u = (x.term for x in a.children[1].children)
    v, q = (x.term for x in b.children[1].children)
    if u != v:
        return ()
    s, t = (leaf("@" + str(i), "|-", *z) for i, z in enumerate(key.hypotheses))
    for f, k, x, y, first, other in ((g, h, q, p, s, t), (h, g, p, q, t, s)):
        for rev, flip in product((False, True), repeat=2):
            gh = r("wb", k, f) if rev else r("wb", f, k)
            pq = r("wb", x, y) if flip else r("wb", y, x)
            d = r("wo", gh, pq)
            du = r("wb", d, u)
            if key.target not in (
                r("wi", f, r("wb", x, du)).body,
                r("wi", f, r("wb", du, x)).body,
            ):
                continue
            if f == h:
                first = r("bicomd", f, u, y, first)
            else:
                other = r("bicomd", k, u, x, other)
            xu = r("wb", x, u)
            step = r("com12", gh, f, k, r("biimpr", k, f) if rev else r("biimp", f, k))
            by_guard = r("syl6", f, gh, k, xu, step, other)
            if flip:
                rewrite = r("bibi2d", f, y, u, x, first)
            else:
                rewrite = r(
                    "bitrdi",
                    f,
                    pq,
                    r("wb", u, x),
                    xu,
                    r("bibi1d", f, y, u, x, first),
                    r("bicom", u, x),
                )
            fw = r("jaod", f, gh, xu, pq, by_guard, r("biimpd", f, pq, xu, rewrite))
            bw = r(
                "syl6", f, xu, pq, d, r("biimprd", f, pq, xu, rewrite), r("olc", pq, gh)
            )
            mid = r("impbid", f, d, xu, fw, bw)
            ud = r("wb", u, d)
            rot = r(
                "sylib", f, r("wb", d, xu), r("wb", x, ud), mid, r("birot", d, x, u)
            )
            ans = r("bitrdi", f, x, ud, du, rot, r("bicom", u, d))
            if ans.body != key.target:
                ans = r("bicomd", f, x, du, ans)
            if ans.body != key.target:
                raise ValueError("unexpected guarded formula")
            return ans.proof
    return ()


def support_bridge(r: RPN, key: Key) -> Formula:
    """X -> U and U -> (P <-> Q) imply F -> (other(F) <-> U)."""
    if (
        len(key.hypotheses) != 2
        or tuple(map(len, key.hypotheses)) != (5, 9)
        or len(key.target) != 13
    ):
        return ()
    env = {x: leaf("w" + x, "wff", x) for x in STD}
    a, b, z = (_read(r, ("|-", *f), env) for f in (*key.hypotheses, key.target))
    if a.op != "->" or b.op != "->" or b.children[1].op != "<->" or z.op != "->":
        return ()
    x, u = (v.term for v in a.children)
    f = z.children[0].term
    p, q = (v.term for v in b.children[1].children)
    if f not in (p, q) or x not in (p, q) or b.children[0].term != u or p == q:
        return ()
    y = q if p == f else p
    s, t = (leaf("@" + str(i), "|-", *w) for i, w in enumerate(key.hypotheses))
    fw = r("a1d", f, u, y, s) if x == f else r("a1i", a.term, f, s)
    bw = r("com12", u, f, y, r("biimpd" if f == p else "biimprd", u, p, q, t))
    link = r("impbid", f, y, u, fw, bw)
    if z.children[1].op != "<->":
        return ()
    if z.children[1].children[0].term == f:
        ans = r("2thd", f, f, r("wb", y, u), r("id", f), link)
    else:
        ans = r("bitrd", f, y, u, r("wb", f, u), link, r("pm5.501", f, u))
    return ans.proof if ans.body == key.target else ()
