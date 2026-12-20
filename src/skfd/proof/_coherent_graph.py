"""Turn a checked rule into a finite menu of ordinary-RPN proof DAGs."""

from __future__ import annotations
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache, reduce
from itertools import combinations
from operator import and_
from . import _coherent_cases
from ._coherent_rules import shorten
from ._dual_rpn import RPN
from .coherent import Space, Lift, Price, Plan, at
from .premise_reversal import _parse, hints
from .slice import Contract, Formula
from .witness import Perm

STD = ("ph", "ps", "ch", "th", "ta")


def binary(a: Formula, op: str, b: Formula) -> Formula:
    return ("(", *a, op, *b, ")")


def subst(f: Formula, m: Mapping[str, Formula]) -> Formula:
    return tuple(t for x in f for t in m.get(x, (x,)))


def size(f: Formula) -> int:
    return sum(x not in ("(", ")") for x in f)


@lru_cache(maxsize=16384)
def encode(visible: Formula, u: str, mask: int, factor: bool = False) -> Formula:
    """Unique square-free Boolean polynomial, encoded in a fixed order."""
    coeff = [at(mask, i) for i in range(1 << len(visible))]
    for bit in range(len(visible)):
        for i in range(len(coeff)):
            if i & (1 << bit):
                coeff[i] ^= coeff[i ^ (1 << bit)]
    out: Formula = (u,)
    for i in reversed(range(1, len(coeff))):
        if coeff[i]:
            vs: list[Formula] = [(x,) for k, x in enumerate(visible) if i & (1 << k)]
            mon = reduce(
                lambda a, b: binary(a, "/\\", b),
                vs,
            )
            out = binary(mon, "<->", out)
    if sum(coeff) % 2:
        out = ("-.", *out)
    if factor:
        alt = compact(visible, u).get(mask)
        if alt and size(alt) < size(out):
            return alt
    return out


@lru_cache(maxsize=128)
def compact(visible: Formula, u: str) -> dict[int, Formula]:
    """A fixed Boolean grammar of products of two two-variable tests."""
    n = 1 << len(visible)
    full = (1 << n) - 1
    atoms = {
        x: sum(1 << i for i in range(n) if at(i, k)) for k, x in enumerate(visible)
    }
    by: dict[int, Formula] = {}
    terms = [(x,) for x in visible] + [
        binary((a,), op, (b,))
        for op in ("<->", "/\\", "\\/", "->")
        for a in visible
        for b in visible
        if a != b
    ]
    for a in terms:
        for b in terms:
            for op in ("\\/", "->", "<->", "/\\"):
                test = binary(a, op, b)
                bits = full ^ _parse(("|-", *test), atoms, full)[0]
                f = binary(test, "<->", (u,))
                if bits not in by or size(f) < size(by[bits]):
                    by[bits] = f
    return by


@dataclass(frozen=True)
class Task:
    label: str
    names: Formula
    public: Formula
    hidden: str
    hyp: tuple[Formula, ...]
    conclusion: Formula
    space: Space
    factor: bool = False

    @classmethod
    def read(cls, label: str, c: Contract) -> Task:
        names = tuple(h.formula[1] for h in c.hypotheses if h.kind == "$f")
        hyp = tuple(h.formula[1:] for h in c.hypotheses if h.kind == "$e")
        pub = tuple(x for x in names if x in c.conclusion)
        private = tuple(x for x in names if x not in pub)
        if not (
            len(private) == 1
            and 2 <= len(pub) <= 4
            and set(names) <= set(STD)
            and 1 <= len(hyp) <= 4
            and not c.disjoint
            and all(h.kind != "$f" or h.formula[0] == "wff" for h in c.hypotheses)
        ):
            raise ValueError(
                "expected one hidden Boolean and up to four public wff variables"
            )
        n = 1 << len(pub)
        atoms = {
            s: sum(1 << i for i in range(2 * n) if i & (1 << j))
            for j, s in enumerate(pub + private)
        }
        f = reduce(
            and_, (_parse(("|-", *h), atoms, (1 << (2 * n)) - 1)[0] for h in hyp)
        )
        fibers = tuple(at(f, i) + 2 * at(f, i + n) for i in range(n))
        group = [tuple(range(len(pub)))]
        for row in hints(c):
            if row["transport"] in ("lossy", "empty_target"):
                continue
            change = row["rename"]
            if not isinstance(change, dict):
                raise ValueError("invalid public action")
            group.append(tuple(pub.index(change.get(x, x)) for x in pub))
        if len(group) < 2:
            raise ValueError("missing reversible public action")
        return cls(
            label,
            names,
            pub,
            private[0],
            hyp,
            c.conclusion[1:],
            Space.build(tuple(group), fibers),
        )

    def mapping(self, g: int, mask: int) -> dict[str, Formula]:
        sub: dict[str, Formula] = {
            x: (self.public[k],)
            for x, k in zip(self.public, self.space.group[g], strict=True)
        }
        sub[self.hidden] = encode(self.public, self.hidden, mask, self.factor)
        return sub


@dataclass(frozen=True)
class Key:
    hypotheses: tuple[Formula, ...]
    target: Formula
    law: bool

    @property
    def arity(self) -> int:
        return len(
            {s for f in (*self.hypotheses, self.target) for s in f if s.isidentifier()}
        )


@dataclass(frozen=True)
class Use:
    key: int
    args: Formula
    support: Perm


@dataclass(frozen=True)
class Node:
    key: Key
    rule: str
    price: Price
    template: Formula = ()


def _direct(key: Key) -> tuple[str, int] | None:
    h, t = key.hypotheses, key.target
    if h == (t,):
        return "given", 1
    if not h and len(t) % 2 == 1 and t[0] == "(":
        mid = len(t) // 2
        if t[mid] == "<->" and t[1:mid] == t[mid + 1 : -1]:
            return "biid", size(t[1:mid]) + 1
    if len(h) == 1:
        f = h[0]
        if len(f) == 5 and f[2] == "<->" and t == ("(", f[3], "<->", f[1], ")"):
            return "bicomi", 4
        if (
            len(f) == 9
            and f[2] == "->"
            and f[5] == "<->"
            and t == (*f[:4], f[6], "<->", f[4], ")", ")")
        ):
            return "bicomd", 5
    return None


def _library(r: RPN) -> dict[tuple[tuple[Formula, ...], Formula], Formula]:
    """Already proved rules, up to a bijection of their mandatory wff variables."""
    found: dict[tuple[tuple[Formula, ...], Formula], Formula] = {}
    for label, entry in r.entries.items():
        c = entry.contract
        if (
            not entry.proof_hash
            or c.disjoint
            or c.conclusion[0] != "|-"
            or len(c.conclusion) > 1024
            or len(c.hypotheses) > 9
        ):
            continue
        fs = tuple(
            h.formula[1]
            for h in c.hypotheses
            if h.kind == "$f" and h.formula[0] == "wff"
        )
        hs = tuple(
            h.formula[1:]
            for h in c.hypotheses
            if h.kind == "$e" and h.formula[0] == "|-"
        )
        if not 1 <= len(fs) <= len(STD) or len(fs) + len(hs) != len(c.hypotheses):
            continue
        names = tuple(
            dict.fromkeys(
                x for f in (*hs, c.conclusion[1:]) for x in f if x.isidentifier()
            )
        )
        if set(names) != set(fs):
            continue
        ren = {x: (STD[i],) for i, x in enumerate(names)}
        k = tuple(subst(h, ren) for h in hs), subst(c.conclusion[1:], ren)
        args = iter("@" + str(j) for j in range(len(hs)))
        proof = tuple(
            "w" + ren[h.formula[1]][0] if h.kind == "$f" else next(args)
            for h in c.hypotheses
        )
        found.setdefault(k, (*proof, label))
    return found


class Bank:
    def __init__(self, r: RPN | None = None) -> None:
        self.r = r
        self.library = _library(r) if r else {}
        self.nodes: list[Node] = []
        self.indices: dict[Key, int] = {}

    def use(
        self, hyp: tuple[Formula, ...], support: Perm, target: Formula, law: bool
    ) -> Use:
        names = tuple(
            dict.fromkeys(
                x
                for f in (*(hyp[i] for i in support), target)
                for x in f
                if x.isidentifier()
            )
        )
        rename = {s: (STD[j],) for j, s in enumerate(names)}
        key = Key(
            tuple(subst(hyp[i], rename) for i in support), subst(target, rename), law
        )
        if key not in self.indices:
            if len(self.nodes) >= 50000:
                raise ValueError("certificate menu budget")
            short = _direct(key)
            rule, ops = (
                short
                if short
                else ("cases", _coherent_cases.count(key.hypotheses, key.target))
            )
            template: Formula = ()
            if not short and self.r:
                template = shorten(
                    self.r, key.hypotheses, key.target, STD[: len(names)]
                )
                if template and len(template) < ops:
                    rule, ops = "equivalence", len(template)
            prior = self.library.get((key.hypotheses, key.target))
            if prior and len(prior) < ops:
                rule, ops, template = "existing", len(prior), prior
            self.indices[key] = len(self.nodes)
            self.nodes.append(
                Node(
                    key, rule, Price(ops, len(names) + len(support) + 1, law), template
                )
            )
        return Use(self.indices[key], names, support)

    def prices(self) -> list[Price]:
        return [x.price for x in self.nodes]


class Menu:
    """One complete comparison per nonidentity ordered pair, plus original callers."""

    def __init__(self, task: Task, bank: Bank, *, premise_cost: int = 0):
        if type(premise_cost) is not int or premise_cost < 0:
            raise ValueError("expected a nonnegative premise charge")
        self.premise_cost = premise_cost
        self.task = task
        self.bank = bank
        self.lifts = task.space.enumerate()
        if not self.lifts:
            raise ValueError("no coherent lift")
        self.moves = range(1, len(task.space.group))
        self.parts: dict[tuple[int, int], tuple[int, tuple[Use, ...]]] = {}
        self.products: dict[tuple[int, int, int, int, int], Use] = {}
        self.plans = tuple(self.plan(i, lift) for i, lift in enumerate(self.lifts))

    def support(self, want: Formula) -> Perm:
        """First minimum-cardinality support in the original premise order."""
        t = self.task
        n = 1 << len(t.names)
        full = (1 << n) - 1
        atoms = {
            x: sum(1 << i for i in range(n) if i & (1 << k))
            for k, x in enumerate(t.names)
        }
        bad = full ^ _parse(("|-", *want), atoms, full, max_tokens=1024)[0]
        hs = [_parse(("|-", *h), atoms, full)[0] for h in t.hyp]
        for k in range(1 + len(hs)):
            for subset in combinations(range(len(hs)), k):
                if not reduce(and_, (hs[i] for i in subset), bad):
                    return subset
        raise ValueError("action does not transport an essential premise")

    def move(self, g: int, v: int) -> tuple[int, tuple[Use, ...]]:
        k = g, v
        if k not in self.parts:
            t = self.task
            m = t.mapping(g, v)
            needed = tuple(subst(h, m) for h in t.hyp)
            uses = tuple(
                self.bank.use(t.hyp, self.support(w), w, False) for w in needed
            )
            toll = self.premise_cost * sum(len(o.support) for o in uses)
            self.parts[k] = (1 + sum(size(w) for w in m.values()) + toll, uses)
        return self.parts[k]

    def law(self, g: int, h: int, masks: Perm) -> Use:
        t = self.task
        gh = t.space.table[g][h]
        key = g, h, masks[g], masks[h], masks[gh]
        if key not in self.products:
            a = subst(
                encode(t.public, t.hidden, masks[g], t.factor), t.mapping(h, masks[h])
            )
            b = encode(t.public, t.hidden, masks[gh], t.factor)
            self.products[key] = self.bank.use((), (), binary(a, "<->", b), True)
        return self.products[key]

    def plan(self, i: int, lift: Lift) -> Plan:
        direct = 0
        uses: Counter[int] = Counter()
        for g in self.moves:
            n, links = self.move(g, lift.masks[g])
            direct += n
            uses.update(o.key for o in links)
            for h in self.moves:
                uses[self.law(g, h, lift.masks).key] += 1
        return Plan(i, direct, tuple(sorted(uses.items())))
