"""Recognize typed rigidity rules. Hints never authorize a proof edit."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from .cost import Entry
from .slice import Contract
from .witness import Row


@dataclass(frozen=True)
class Schema:
    conclusion: str
    premises: tuple[str, ...]
    dv: tuple[str, ...] = ()

    def bind(self, c: Contract) -> dict[str, str] | None:
        """Match a whole ordered frame up to a bijective renaming of variables."""
        types = {h.formula[1]: h.formula[0] for h in c.hypotheses if h.kind == "$f"}
        fs = (c.conclusion, *(h.formula for h in c.hypotheses if h.kind == "$e"))
        if len(fs) != 1 + len(self.premises):
            return None
        env: dict[str, str] = {}
        for text, f in zip((self.conclusion, *self.premises), fs, strict=True):
            pattern = text.split()
            if len(pattern) != len(f):
                return None
            for token, word in zip(pattern, f, strict=True):
                if token == "ph" or (len(token) == 1 and token.isalpha()):
                    typ = (
                        "wff"
                        if token == "ph"
                        else ("class" if token.isupper() else "setvar")
                    )
                    if types.get(word) != typ or env.setdefault(token, word) != word:
                        return None
                elif token != word or word in types:
                    return None
        if len(env) != len(types) or set(env.values()) != set(types):
            return None
        expected = {frozenset(env[x] for x in pair.split()) for pair in self.dv}
        if {frozenset(p) for p in c.disjoint} != expected:
            return None
        return env


EXTREME = Schema(
    "|- ( ph -> F : A -1-1-onto-> B )",
    (
        "|- ( ph -> F : A -1-1-> B )",
        "|- ( ph -> F e. C )",
        "|- ( ph -> M : C --> RR )",
        "|- ( ph -> A. g e. C ( M ` g ) <_ ( M ` F ) )",
        r"|- ( ( ph /\ y e. ( B \ ran F ) ) -> E. g e. C ( M ` F ) < ( M ` g ) )",
    ),
    ("g C", "g F", "g M", "y B", "y F", "y ph"),
)
INVERSE = Schema(
    "|- ( ph -> `' F = G )",
    (
        "|- ( ph -> F : A -1-1-onto-> B )",
        "|- ( ph -> G : B --> CC )",
        "|- ( ph -> ( G o. F ) = ( _I |` A ) )",
    ),
)
COVER = Schema(
    "|- ( ph -> M = N )",
    (
        "|- B = U. C",
        "|- Y = U. K",
        "|- ( ph -> F e. ( C CovMap J ) )",
        "|- ( ph -> K e. Conn )",
        "|- ( ph -> K e. N-Locally Conn )",
        "|- ( ph -> O e. Y )",
        "|- ( ph -> M e. ( K Cn C ) )",
        "|- ( ph -> N e. ( K Cn C ) )",
        "|- ( ph -> ( F o. M ) = ( F o. N ) )",
        "|- ( ph -> ( M ` O ) = ( N ` O ) )",
    ),
)

D = "( 0 ( ball ` ( abs o. - ) ) 1 )"
FAMILY = Schema(
    f"|- ( ph -> E. f e. C ( f : A -1-1-onto-> {D} /\\ 0 < ( M ` f ) ) )",
    (
        f"|- C = {{ d e. ( {D} ^m A ) | ( ( d ` 0 ) = 0 /\\ A C_ dom ( CC _D d ) /\\ E. l e. ( {D} ^m {D} ) ( {D} C_ dom ( CC _D l ) /\\ ( l o. d ) = ( _I |` A ) ) ) }}",
        "|- M = ( h e. C |-> ( abs ` ( h ` X ) ) )",
        "|- ( ph -> A e. ( TopOpen ` CCfld ) )",
        "|- ( ph -> ( ( TopOpen ` CCfld ) |`t A ) e. SConn )",
        f"|- ( ph -> A C_ {D} )",
        "|- ( ph -> 0 e. A )",
        "|- ( ph -> X e. A )",
        "|- ( ph -> X =/= 0 )",
        r"|- ( ph -> ( z e. ( CC \ { 0 } ) |-> ( z ^ 2 ) ) e. ( ( ( TopOpen ` CCfld ) |`t ( CC \ { 0 } ) ) CovMap ( ( TopOpen ` CCfld ) |`t ( CC \ { 0 } ) ) ) )",
        "|- ( ph -> ran M e. ( Clsd ` ( topGen ` ran (,) ) ) )",
    ),
    (
        "d A",
        "d l",
        "l A",
        "f A",
        "f C",
        "f M",
        "f ph",
        "f X",
        "f z",
        "f d",
        "f l",
        "f h",
        "h A",
        "h C",
        "h X",
        "h ph",
        "h z",
        "z A",
        "z X",
    ),
)


PUNCT = r"( CC \ { 0 } )"
TOP = "( TopOpen ` CCfld )"
SQ = f"( z e. {PUNCT} |-> ( z ^ 2 ) )"
PC = f"( {TOP} |`t {PUNCT} )"
POINTED = Schema(
    f"|- ( ph -> E! f e. ( ( {TOP} |`t A ) Cn {PC} ) ( ( {SQ} o. f ) = G /\\ ( f ` O ) = P ) )",
    (
        f"|- ( ph -> A e. {TOP} )",
        f"|- ( ph -> ( {TOP} |`t A ) e. SConn )",
        "|- ( ph -> O e. A )",
        "|- ( ph -> G e. ( A -cn-> CC ) )",
        "|- ( ph -> -. 0 e. ran G )",
        f"|- ( ph -> {SQ} e. ( {PC} CovMap {PC} ) )",
        "|- ( ph -> P e. CC )",
        "|- ( ph -> ( P ^ 2 ) = ( G ` O ) )",
    ),
    ("f ph", "f A", "f G", "f O", "f P", "f z", "z P"),
)


def identify(c: Contract) -> tuple[str, dict[str, str]] | None:
    f = c.conclusion
    if f[:1] != ("|-",):
        return None
    if "E!" in f:
        loc = POINTED.bind(c)
        if loc:
            return "pointed_unique", loc
    if "-1-1-onto->" in f:
        which = ("disk_family", FAMILY) if "E." in f else ("maximal_onto", EXTREME)
    elif len(f) == 9 and f[4] == "`'":
        which = ("inverse_recovery", INVERSE)
    elif len(f) == 8 and f[5] == "=" and len(c.hypotheses) == 20:
        which = ("equal_lifts", COVER)
    else:
        return None
    role, schema = which
    binding = schema.bind(c)
    return (role, binding) if binding else None


@dataclass(frozen=True)
class Landmarks:
    hits: dict[str, tuple[str, dict[str, str]]]

    def roles(self) -> dict[str, list[str]]:
        roles: dict[str, list[str]] = {}
        for k, (role, _) in self.hits.items():
            roles.setdefault(role, []).append(k)
        return roles

    def choices(self) -> list[Row]:
        # These plans concern *different* fibers. Do not infer uniqueness
        # of the whole pair from uniqueness over a given forward map.
        roles = self.roles()
        plans: list[Row] = []
        for fiber, rule, needs, additional in (
            ("lift_given_projection", "compare_one_value", ("equal_lifts",), 1),
            ("square_root_given_base_value", "unique", ("pointed_unique",), 0),
            ("left_inverse_given_bijection", "recover", ("inverse_recovery",), 0),
            (
                "left_inverse_given_improvable_maximizer",
                "recover_via_onto",
                ("maximal_onto", "inverse_recovery"),
                0,
            ),
            ("unrestricted_normalized_pair", "unknown", ("disk_family",), None),
        ):
            if all(k in roles for k in needs):
                plans.append(
                    dict(
                        fiber=fiber,
                        rule=rule,
                        upper_bound=additional,
                        requires=[roles[k] for k in needs],
                    )
                )
        return plans

    def describe(self) -> Row:
        return dict(
            schema="skfd.rigidity.v1",
            roles=self.roles(),
            conditional_plans=self.choices(),
            slots={k: v for k, (_, v) in self.hits.items()},
            advisory=True,
        )

    def corridor(
        self, entries: Mapping[str, Entry], root: str
    ) -> tuple[Row, tuple[str, ...]]:
        """Propagate evidence through dependencies, including protected rules.

        Stop at the first common consumers. Retain their paths and one
        prerequisite layer. A common consumer alone proves no new identity.
        """
        if root not in entries:
            raise ValueError("missing rigidity endpoint")
        required = {"pointed_unique", "maximal_onto", "inverse_recovery", "disk_family"}
        active = {root}
        for k in reversed(tuple(entries)):
            if k in active:
                active.update(entries[k].cost.dependencies)
        evidence: dict[str, set[str]] = {}
        joins = []
        for k, e in entries.items():
            if k not in active:
                continue
            deps = [evidence[v] for v in e.cost.dependencies if v in evidence]
            marks = {v for dep in deps for v in dep}
            if k in self.hits:
                marks.add(self.hits[k][0])
            if marks:
                evidence[k] = marks
            if required <= marks and all(not required <= v for v in deps):
                joins.append(k)
        path = set(joins)
        for k in reversed(evidence):
            if k in path:
                path.update(x for x in entries[k].cost.dependencies if x in evidence)
        fringe = {v for k in path for v in entries[k].cost.dependencies}
        pool = tuple(k for k in entries if k in path or k in fringe)
        return dict(
            joins=joins,
            paths=[k for k in entries if k in path],
            required=sorted(required),
            roles=self.roles(),
        ), pool


def find(contracts: Iterable[tuple[str, Contract]]) -> Landmarks:
    return Landmarks({k: v for k, c in contracts if (v := identify(c))})
