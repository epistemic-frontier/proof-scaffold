"""Infer reversals from the syntax of whole propositional inference rules.

The premise positions are observable labels of obligations. They do not
encode intensional proof objects. Semantic matches are never proof steps.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache, reduce
from hashlib import sha256 as digest
from itertools import permutations, product
from operator import and_
from typing import cast

from ._dual_rpn import RPN, Term, leaf
from ._orbit_study import _Case
from ._reversal_fibers import Fiber, infer_fiber
from ._reversal_tautology import _evaluate, _read, entail
from .cost import CostIndex
from .reversal import involutions
from .slice import Contract, Formula
from .sync_study import _emit
from .witness import Perm, Row


@lru_cache(maxsize=6)
def _orders(n: int) -> tuple[Perm, ...]:
    return tuple(
        p
        for p in permutations(range(n))
        if any(i != j for i, j in enumerate(p))
        and all(p[j] == i for i, j in enumerate(p))
    )


def _parse(
    f: Formula, atoms: dict[str, int], allbits: int, *, max_tokens: int = 128
) -> tuple[int, str]:
    """Exact truth vector and tree modulo child exchange at binary nodes."""
    pos = 1

    def pop() -> str:
        nonlocal pos
        if pos >= len(f):
            raise ValueError
        pos += 1
        return f[pos - 1]

    def term() -> tuple[int, str]:
        t = pop()
        if t in atoms:
            return atoms[t], t
        if t == "-.":
            z, s = term()
            return z ^ allbits, "-. " + s
        if t != "(":
            raise ValueError
        a, x = term()
        op = pop()
        b, y = term()
        if pop() != ")":
            raise ValueError
        if op == "->":
            value = (a ^ allbits) | b
        elif op == "<->":
            value = (a ^ b) ^ allbits
        elif op == "\\/":
            value = a | b
        elif op == "/\\":
            value = a & b
        else:
            raise ValueError
        return value, " ".join(("(", min(x, y), op, max(x, y), ")"))

    if not 2 <= len(f) <= max_tokens or f[0] != "|-":
        raise ValueError
    out = term()
    if pos != len(f):
        raise ValueError
    return out


@dataclass(frozen=True)
class Mirror:
    rename: dict[str, str]
    syntax: Row
    truth: Row
    joint: bool
    counterexample: dict[str, bool] | None

    @property
    def mode(self) -> str:
        if self.syntax["count"]:
            return "literal"
        if self.truth["count"]:
            return "needs_equivalence"
        if self.joint:
            return "joint_only"
        return "no_permutation"

    def describe(self) -> Row:
        return dict(
            rename=self.rename,
            mode=self.mode,
            syntax=self.syntax,
            truth=self.truth,
            joint=self.joint,
            counterexample=self.counterexample,
        )


def infer(c: Contract, *, lift: bool = True) -> tuple[Mirror, ...] | None:
    if c.disjoint or not 4 <= len(c.hypotheses) <= 14 or len(c.conclusion) > 128:
        return None
    names = tuple(
        h.formula[1] for h in c.hypotheses if h.kind == "$f" and h.formula[0] == "wff"
    )
    hs = tuple(h.formula for h in c.hypotheses if h.kind == "$e")
    n = len(names)
    if (
        not 2 <= n <= 6
        or not 2 <= len(hs) <= 8
        or len(hs) + n != len(c.hypotheses)
        or len(set(names)) != n
        or any(not s.isidentifier() for s in names)
    ):
        return None
    worlds = range(1 << n)
    bits = (1 << len(worlds)) - 1
    atoms = {
        s: sum(1 << i for i in worlds if i & (1 << j)) for j, s in enumerate(names)
    }
    try:
        target = _parse(c.conclusion, atoms, bits)
        vals = [_parse(h, atoms, bits)[0] for h in hs]
    except ValueError:
        return None
    rows = [tuple(bool(v & (1 << i)) for v in vals) for i in worlds]
    shared = reduce(and_, vals)
    result = []
    public = set(c.conclusion)
    for p in _orders(n):
        sigma = {names[i]: names[j] for i, j in enumerate(p) if i != j}
        if not sigma.keys() & public or any(
            (k in public) != (v in public) for k, v in sigma.items()
        ):
            continue
        if not lift and not sigma.keys() <= public:
            continue

        def change(f: Formula) -> Formula:
            return tuple(sigma.get(x, x) for x in f)

        # Same unordered tree AND same truth table. For instance, a bare
        # reversal of an implication usually fails the second test.
        if _parse(change(c.conclusion), atoms, bits) != target:
            continue
        flip = tuple(sum(((i >> j) & 1) << k for k, j in enumerate(p)) for i in worlds)
        joint = all(
            ((shared >> i) ^ (shared >> j)) & 1 == 0 for i, j in enumerate(flip)
        )
        keys = sorted(set(hs).union(map(change, hs)))
        literal = involutions(
            [tuple(k == h for h in hs) for k in keys],
            tuple(keys.index(change(k)) for k in keys),
        )
        bad = next(
            (
                i
                for i, j in enumerate(flip)
                if shared & (1 << i) and not shared & (1 << j)
            ),
            None,
        )
        failure = (
            None
            if bad is None
            else {name: bool(atoms[name] & (1 << bad)) for name in names}
        )
        result.append(Mirror(sigma, literal, involutions(rows, flip), joint, failure))
    return tuple(result)


def _bridges(r: RPN) -> dict[int, list[str]]:
    by: dict[int, list[str]] = {}
    for k, e in r.entries.items():
        c = e.contract
        if not e.proof_hash or c.disjoint or len(c.conclusion) > 128:
            continue
        n = sum(h.kind == "$e" for h in c.hypotheses)
        if 1 <= n <= 2 and all(
            h.kind == "$e" or h.formula[0] == "wff" for h in c.hypotheses
        ):
            by.setdefault(len(c.conclusion), []).append(k)
    for pool in by.values():
        pool.sort(key=lambda k: (r.entries[k].cost.operations, k))
    return by


def _link(
    r: RPN,
    pool: list[str],
    source: str,
    floats: dict[str, Term],
    given: list[Term],
    want: Formula,
    atomic: bool,
) -> Term | None:
    """Look for an exact typed instance of a unary or binary premise rule."""
    for t in given:
        if t.formula == want:
            return t
    for key in pool:
        if key == source:
            continue
        c = r.entries[key].contract
        es = [h.formula for h in c.hypotheses if h.kind == "$e"]
        if atomic and len(es) != 1:
            continue
        variables = {h.formula[1] for h in c.hypotheses if h.kind == "$f"}

        def match(pattern: Formula, line: Formula, env: dict[str, str]) -> bool:
            if len(pattern) != len(line):
                return False
            for x, y in zip(pattern, line, strict=True):
                if x in variables:
                    if y not in floats or env.setdefault(x, y) != y:
                        return False
                elif x != y:
                    return False
            return True

        binding: dict[str, str] = {}
        if not match(c.conclusion, want, binding):
            continue
        for args in product(given, repeat=len(es)):
            names = binding.copy()
            if (
                all(match(p, a.formula, names) for p, a in zip(es, args, strict=True))
                and names.keys() == variables
            ):
                it = iter(args)
                return r(
                    key,
                    *(
                        floats[names[h.formula[1]]] if h.kind == "$f" else next(it)
                        for h in c.hypotheses
                    ),
                )
    return None


def _proof(
    r: RPN,
    key: str,
    m: Mirror,
    label: str,
    bridges: dict[int, list[str]],
    fiber: Fiber | None = None,
) -> tuple[bytes, list[str]] | None:
    c = r.entries[key].contract
    case = _Case(r, label)
    floats = {
        h.formula[1]: leaf(h.label, *h.formula) for h in c.hypotheses if h.kind == "$f"
    }
    given = [case.hyp(*h.formula[1:]) for h in c.hypotheses if h.kind == "$e"]
    assignment = {x: floats[m.rename.get(x, x)] for x in floats}
    if fiber:
        for x, tokens in fiber.terms.items():
            assignment[x] = _read(r, ("|-", *tokens), floats).term
    profile = m.syntax if m.syntax["count"] else m.truth
    order = cast(list[list[int]], profile["examples"])[0] if profile["count"] else None
    built = []
    links: list[str] = []
    for j, h in enumerate(given):
        want = tuple(
            y
            for x in h.formula
            for y in (assignment[x].body if x in assignment else (x,))
        )
        options = [given[order[j]]] if order is not None else given
        t = _link(
            r, bridges.get(len(want), []), key, floats, options, want, order is not None
        )
        if t is None:
            try:
                t = entail(r, floats, options, want)
            except ValueError:
                return None
            links.append("by_cases")
        elif t not in given:
            links.append(t.proof[-1])
        built.append(t)
    extra = iter(built)
    goal = r(
        key,
        *(
            assignment[h.formula[1]] if h.kind == "$f" else next(extra)
            for h in c.hypotheses
        ),
    )
    if goal.formula != tuple(m.rename.get(x, x) for x in c.conclusion):
        raise ValueError("goal changed")
    return _emit(
        case, "Mirror of " + key + " with the same ordered hypotheses.", goal
    ), links


def _inverse(r: RPN, key: str, m: Mirror, f: Fiber, label: str) -> dict[str, bytes]:
    c = r.entries[key].contract
    env = {
        h.formula[1]: leaf(h.label, *h.formula) for h in c.hypotheses if h.kind == "$f"
    }
    action = {x: f.terms.get(x, (m.rename.get(x, x),)) for x in env}
    units: dict[str, bytes] = {}
    for i, (x, term) in enumerate(f.terms.items()):
        twice = tuple(y for t in term for y in action.get(t, (t,)))
        goal = ("|-", "(", x, "<->", *twice, ")")
        inv = label + "inv" + str(i + 1)
        units[inv] = _emit(
            _Case(r, inv),
            "The synthesized hidden value returns after two reversals.",
            entail(r, env, [], goal),
        )
    return units


def group(c: Contract, matches: tuple[Mirror, ...]) -> list[list[Mirror]]:
    by: dict[tuple[tuple[str, str], ...], list[Mirror]] = {}
    for m in matches:
        visible = tuple((k, v) for k, v in m.rename.items() if k in c.conclusion)
        by.setdefault(visible, []).append(m)
    return list(by.values())


def _obstruction(r: RPN, c: Contract, f: Fiber, label: str) -> bytes:
    """For one public pair, prove the complete signed list of both fibers."""
    public = cast(tuple[str, ...], f.evidence["public"])
    hidden = cast(tuple[str, ...], f.evidence["hidden"])
    bad = cast(dict[str, int], f.evidence["obstruction"])
    counts = cast(list[int], f.evidence["counts"])
    hs = [h.formula[1:] for h in c.hypotheses if h.kind == "$e"]
    body = reduce(lambda x, y: ("(", *x, "/\\", *y, ")"), hs)
    truth, false = r("wtru"), r("wfal")
    literals = {"T.": truth, "F.": false}
    env = {
        "T.": (True, r("id", truth)),
        "F.": (False, r("a1i", r("wn", false), truth, r("fal"))),
    }
    signed: list[tuple[Term, Term]] = []
    for i in (bad["source"], bad["target"]):
        count = 0
        for j in range(1 << len(hidden)):
            bits = i | (j << len(public))
            names = {
                x: ("T." if bits & (1 << k) else "F.")
                for k, x in enumerate(public + hidden)
            }
            expr = _read(r, ("|-", *(names.get(x, x) for x in body)), literals)
            sign, proof = _evaluate(r, truth, expr, env)
            item = expr.term if sign else r("wn", expr.term)
            signed.append((item, r("ax-mp", truth, item, r("tru"), proof)))
            count += int(sign)
        if count != counts[i]:
            raise ValueError("wrong signed fiber size")
    result, derivation = signed[0]
    for term, step in signed[1:]:
        derivation = r("pm3.2i", result, term, derivation, step)
        result = r("wa", result, term)
    return _emit(
        _Case(r, label),
        "All signed premise conjunctions on two fibers, ordered by hidden bits.",
        derivation,
    )


def _score(t: Mirror) -> tuple[int, int]:
    return (
        ("literal", "needs_equivalence", "joint_only", "no_permutation").index(t.mode),
        len(t.rename),
    )


def hints(c: Contract) -> tuple[Row, ...]:
    matches = infer(c)
    if not matches:
        return ()
    rows = []
    for options in group(c, matches):
        best = min(options, key=_score)
        fiber = None if best.joint else infer_fiber(c, best.rename, _parse)
        rows.append(
            dict(
                rename=best.rename,
                transport=fiber.kind if fiber else best.mode,
                private_terms=fiber.terms if fiber else {},
                replay_required=True,
            )
        )
    return tuple(rows)


def study(data: bytes, sha256: str | None = None) -> tuple[Row, bytes]:
    ix = CostIndex.read(data, sha256=sha256)
    r = RPN(ix.entries)
    bridges = _bridges(r)
    rows: list[Row] = []
    proofs: dict[str, bytes] = {}
    modes: Counter[str] = Counter()
    fixed: Counter[str] = Counter()
    replayed: Counter[str] = Counter()
    scanned = eligible = hits = 0
    fibers: Counter[str] = Counter()
    total_bytes = 0
    for k, e in ix.entries.items():
        if not e.proof_hash:
            continue
        scanned += 1
        matches = infer(e.contract)
        if matches is None:
            continue
        eligible += 1
        hits += int(bool(matches))
        for candidates in group(e.contract, matches):
            if len(rows) >= 8192:
                raise ValueError("premise reversal budget exceeded")
            base = next(
                m for m in candidates if m.rename.keys() <= set(e.contract.conclusion)
            )
            fixed[base.mode] += 1
            new = "rvmirror" + str(len(rows) + 1)
            if new in ix.entries:
                raise ValueError("mirror label collision")

            selected = min(candidates, key=_score)
            label = None
            links: list[str] = []
            for choice in sorted(candidates, key=_score):
                if not choice.joint:
                    continue
                trial = _proof(r, k, choice, new, bridges)
                if trial is None:
                    continue
                selected = choice
                label = new
                proofs[new], links = trial
                replayed[choice.mode] += 1
                break
            modes[selected.mode] += 1
            fiber = None
            inverse: dict[str, bytes] = {}
            kind = selected.mode
            if not selected.joint:
                fiber = infer_fiber(e.contract, selected.rename, _parse)
                kind = fiber.kind
                if fiber.terms:
                    trial = _proof(r, k, selected, new, bridges, fiber)
                    if trial is not None:
                        proofs[new], links = trial
                        label = new
                        replayed[kind] += 1
                        if kind in ("conditional", "uniform"):
                            inverse = _inverse(r, k, selected, fiber, new)
                            if any(k in ix.entries or k in proofs for k in inverse):
                                raise ValueError("inverse label collision")
                            proofs.update(inverse)
            obstruction = None
            if fiber and kind in ("lossy", "empty_target"):
                obstruction = new + "obs"
                if obstruction in ix.entries:
                    raise ValueError("obstruction label collision")
                proofs[obstruction] = _obstruction(r, e.contract, fiber, obstruction)
                total_bytes += len(proofs[obstruction])
            fibers[kind] += 1
            if label:
                total_bytes += len(proofs[label]) + sum(map(len, inverse.values()))
            if total_bytes > 32000000:
                raise ValueError("premise proof budget exceeded")
            rows.append(
                dict(
                    source=k,
                    transport=kind,
                    obstruction=obstruction,
                    fiber=fiber.describe() if fiber else None,
                    inverse=list(inverse),
                    proof=label,
                    adapters=links,
                    fixed_mode=base.mode,
                    private={
                        a: b
                        for a, b in selected.rename.items()
                        if a not in e.contract.conclusion
                    },
                    lifts_checked=len(candidates),
                    blocked_lifts=[
                        dict(rename=t.rename, assignment=t.counterexample)
                        for t in candidates
                        if t.counterexample is not None
                    ],
                    **selected.describe(),
                )
            )
    unit = b"".join(proofs.values())
    check = CostIndex.read(data + unit)
    if check.entries.keys() - ix.entries.keys() != proofs.keys() or any(
        not check.entries[k].proof_hash for k in proofs
    ):
        raise ValueError("unexpected mirror contents")
    return dict(
        schema="skfd.premise-reversal.v1",
        input_sha256=ix.sha256,
        joint_sha256=check.sha256,
        unit_sha256=digest(unit).hexdigest(),
        mmverify=True,
        scanned=scanned,
        eligible=eligible,
        hits=hits,
        fixed=dict(fixed),
        modes=dict(modes),
        replayed=dict(replayed),
        appended=len(proofs),
        fibers=dict(fibers),
        mirrors=rows,
    ), unit
