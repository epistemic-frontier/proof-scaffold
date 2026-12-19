"""Exact witness constraints for proof search. Models are advice, never proof rules.

A finite layer gives local candidate sets and permutations on a connected
multigraph. An optional last layer solves normalized, shared two-weight tests
over the rationals for each root prefix. Failed lifts never erase a prefix.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, deque
from collections.abc import Collection
from dataclasses import dataclass
from fractions import Fraction
from typing import TypeAlias

Row: TypeAlias = dict[str, object]
Perm: TypeAlias = tuple[int, ...]
Edge: TypeAlias = tuple[int, int]
MAX_BYTES = 262144


def _array(x: object, size: int | None = None) -> list[object]:
    if not isinstance(x, list) or (size is not None and len(x) != size):
        raise ValueError("invalid witness array length or type")
    return x


def _obj(x: object, keys: str | None = None) -> Row:
    if not isinstance(x, dict) or (keys is not None and set(x) != set(keys.split())):
        raise ValueError(f"expected witness object with fields {keys}")
    return x


def _name(x: object) -> str:
    if (
        not isinstance(x, str)
        or not x
        or not x.isprintable()
        or len(x) > 256
        or x.split() != [x]
    ):
        raise ValueError("expected a name without whitespace")
    return x


def _names(x: object) -> tuple[str, ...]:
    names = tuple(_name(v) for v in _array(x))
    if not names or len(set(names)) != len(names):
        raise ValueError("expected nonempty distinct names")
    return names


def _idx(i: object, n: int) -> int:
    if type(i) is not int or not 0 <= i < n:
        raise ValueError("invalid witness index")
    return i


def _permutation(x: object, n: int) -> Perm:
    p = tuple(_idx(i, n) for i in _array(x, n))
    if len(set(p)) != n:
        raise ValueError("noninvertible witness transport")
    return p


def _compose(p: Perm, q: Perm) -> Perm:
    return tuple(p[i] for i in q)


def _inverse(p: Perm) -> Perm:
    out = [0] * len(p)
    for i, j in enumerate(p):
        out[j] = i
    return tuple(out)


@dataclass(frozen=True)
class _Chart:
    names: tuple[str, ...]
    maps: tuple[Perm, ...]
    roots: tuple[int, ...]


def _finite(
    layer: Row, vertices: tuple[str, ...], edges: tuple[Edge, ...], prev: _Chart | None
) -> tuple[_Chart, Row]:
    _obj(layer, "name values allowed maps" + (" parent" if prev else ""))
    names = _names(layer["values"])
    n = len(names)
    if n * (len(edges) + len(vertices)) > 65536:
        raise ValueError("witness layer too large")
    masks = [
        {_idx(i, n) for i in _array(xs)}
        for xs in _array(layer["allowed"], len(vertices))
    ]
    maps = tuple(_permutation(x, n) for x in _array(layer["maps"], len(edges)))
    parent: Perm = ()
    if prev:
        parent = tuple(_idx(i, len(prev.names)) for i in _array(layer["parent"], n))
        for p, q in zip(maps, prev.maps, strict=True):
            if _compose(parent, p) != _compose(q, parent):
                raise ValueError("projection does not commute with transport")
    adj: list[list[tuple[int, Perm, int]]] = [[] for _ in vertices]
    for j, ((a, b), p) in enumerate(zip(edges, maps, strict=True)):
        adj[a].append((b, p, j))
        adj[b].append((a, _inverse(p), j))
    tree = set()
    paths = {0: tuple(range(n))}
    pending = deque([0])
    while pending:
        v = pending.popleft()
        for w, move, j in adj[v]:
            if w not in paths:
                paths[w] = _compose(move, paths[v])
                tree.add(j)
                pending.append(w)
    if len(paths) != len(vertices):
        raise ValueError("witness graph must be connected")
    # Intersect pulled-back permissions before looking at the fundamental loops.
    live = set(range(n))
    if prev:
        parents = set(prev.roots)
        live = {i for i in live if parent[i] in parents}
    for v, allowed in enumerate(masks):
        live = {i for i in live if paths[v][i] in allowed}
    allowed_roots = sorted(live)
    loops = []
    for j, (a, b) in enumerate(edges):
        if j not in tree:
            h = _compose(_inverse(paths[b]), _compose(maps[j], paths[a]))
            fixed = [i for i, x in enumerate(h) if i == x]
            live.intersection_update(fixed)
            loops.append(
                dict(edge=j, permutation=h, fixed=fixed, remaining=sorted(live))
            )
    roots = tuple(sorted(live))
    sections = [[paths[v][i] for v in range(len(vertices))] for i in roots]
    return _Chart(names, maps, roots), dict(
        name=layer["name"],
        kind="finite",
        values=names,
        tree=sorted(tree),
        permitted=allowed_roots,
        loops=loops,
        survivors=roots,
        sections=sections,
        feasible=bool(live),
        obstruction=None
        if live
        else ("no_common_fixed_point" if allowed_roots else "no_allowed_prefix"),
    )


def _rat(x: object) -> Fraction:
    if type(x) is int and x.bit_length() <= 256:
        return Fraction(x)
    if isinstance(x, str) and re.fullmatch(r"-?[0-9]{1,76}(/[1-9][0-9]{0,75})?", x):
        return Fraction(x)
    raise ValueError("expected a bounded integer or exact rational n/d")


def _weights(t: Fraction) -> tuple[str, str]:
    return str(1 - t), str(t)


def _affine(
    tests: list[tuple[Fraction, Fraction, Fraction, Fraction]],
) -> tuple[bool, Row]:
    """Solve s(p-m) = multiplier*t(m-q), s+t=1, 0<=t<=1.

    A constant equation has either zero or all solutions. Two unequal forced
    values give a size-two certificate, including the noninvertible boundary.
    """
    local: list[Row] = []
    chosen: tuple[int, Fraction] | None = None
    conflict: Row | None = None
    for j, (p, m, q, factor) in enumerate(tests):
        a, b = p - m, factor * (m - q)
        if a == b == 0:
            local.append({"free": True})
            continue
        if a + b == 0 or not 0 <= (t := a / (a + b)) <= 1:
            local.append({"impossible": True})
            conflict = {"reason": "local_infeasible", "rows": [j]}
            continue
        local.append(
            dict(root=_weights(t), local=_weights(factor * t / (1 - t + factor * t)))
        )
        if chosen is None:
            chosen = (j, t)
        elif t != chosen[1] and conflict is None:
            i, u = chosen
            interior = 0 < u < 1 and 0 < t < 1
            conflict = dict(
                reason="nonunit_cycle" if interior else "boundary_conflict",
                rows=[i, j],
                gap=str(abs(t - u)),
                multiplier=str(u * (1 - t) / (t * (1 - u))) if interior else None,
            )
    return conflict is None, dict(
        tests=local,
        obstruction=conflict,
        weights=None if conflict else _weights(chosen[1] if chosen else Fraction(1, 2)),
        free=chosen is None and conflict is None,
    )


Coordinate: TypeAlias = tuple[Fraction, Fraction, Fraction]
Frame: TypeAlias = list[Coordinate]


def _chart(first: Frame, next_: Frame) -> Fraction | None:
    """Only infer a change of chart with fixed centre, endpoint and a single
    positive multiplier on the whole starting displacement. Never fit axes separately.
    """
    factor: Fraction | None = None
    for (p, m, q), (r, u, v) in zip(first, next_, strict=True):
        if m != u or q != v:
            return None
        if p == m:
            if r != m:
                return None
            continue
        f = (r - m) / (p - m)
        if f <= 0 or (factor is not None and f != factor):
            return None
        factor = f
    return Fraction(1) if factor is None else factor


def _lifts(layer: Row, prev: _Chart, vertices: tuple[str, ...]) -> tuple[Row, Row]:
    _obj(layer, "name literal frames")
    # Each row is attached to an allowed global section by its root ID.
    carried: list[Row] = []
    raw: list[Row] = []
    good: list[int] = []
    exact: list[int] = []
    live = set(prev.roots)
    for i, row in enumerate(_array(layer["frames"], len(prev.names))):
        frames: list[Frame] = []
        for frame in _array(row, len(vertices)):
            triples = [
                (_rat(a), _rat(b), _rat(c))
                for a, b, c in (_array(x, 3) for x in _array(frame))
            ]
            if not triples or (frames and len(triples) != len(frames[0])):
                raise ValueError("empty frame or inconsistent dimension")
            frames.append(triples)
        if i not in live:
            continue
        triples_all = [(*coord, Fraction(1)) for frame in frames for coord in frame]
        ok, record = _affine(triples_all)
        raw.append(dict(prefix=i, **record))
        if ok:
            exact.append(i)
        # Literal sharing always suffices. Only attempt an inferred positive
        # change of chart if it is actually needed and all frames qualify.
        factors = [Fraction(1)] * len(frames)
        if not ok:
            charts = [_chart(frames[0], frame) for frame in frames]
            if all(f is not None for f in charts):
                factors = [f for f in charts if f is not None]
                ok, record = _affine(
                    [
                        (*coord, f)
                        for frame, f in zip(frames, factors, strict=True)
                        for coord in frame
                    ]
                )
        if ok:
            good.append(i)
        carried.append(dict(prefix=i, factors=[str(f) for f in factors], **record))

    def result(name: object, kind: str, attempts: list[Row], roots: list[int]) -> Row:
        return dict(
            name=name,
            kind=kind,
            attempts=attempts,
            survivors=roots,
            feasible=bool(roots),
            obstruction=None
            if roots
            else ("no_lift" if attempts else "no_allowed_prefix"),
        )

    return result(layer["name"], "affine_transport", carried, good), result(
        layer["literal"], "affine_literal", raw, exact
    )


def _unique(pairs: list[tuple[str, object]]) -> Row:
    out: Row = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key in witness description")
        out[k] = v
    return out


@dataclass(frozen=True)
class Witness:
    """A declared search policy for one snapshot. Every gate names a prefix."""

    sha256: str
    digest: str
    levels: tuple[Row, ...]
    callers: tuple[str, ...]
    through: str | None
    requirements: dict[str, str]
    failures: dict[str, str]

    @classmethod
    def read(cls, data: bytes) -> Witness:
        if len(data) > MAX_BYTES:
            raise ValueError("witness description too large")
        try:
            decoded: object = json.loads(data.decode("utf8"), object_pairs_hook=_unique)
        except RecursionError as exc:
            raise ValueError("witness document nested too deeply") from exc
        spec = _obj(
            decoded,
            "schema sha256 vertices edges layers extract rules",
        )
        pin = _name(spec["sha256"])
        if spec["schema"] != "skfd.witness.v1" or not re.fullmatch("[0-9a-f]{64}", pin):
            raise ValueError("invalid witness schema or snapshot digest")
        vertices = _names(spec["vertices"])
        edges = tuple(
            (_idx(a, len(vertices)), _idx(b, len(vertices)))
            for a, b in (_array(x, 2) for x in _array(spec["edges"]))
        )
        layers = _array(spec["layers"])
        if not 1 <= len(layers) <= 32:
            raise ValueError("expected 1..32 witness levels")
        names: set[str] = set()
        levels: list[Row] = []
        prev = None
        for j, item in enumerate(layers):
            layer = _obj(item)
            name = _name(layer.get("name"))
            if name in names:
                raise ValueError("duplicate witness level")
            names.add(name)
            if "frames" not in layer:
                prev, report = _finite(layer, vertices, edges, prev)
                levels.append(report)
            else:
                if prev is None or j + 1 != len(layers):
                    raise ValueError(
                        "coordinate lift must follow a finite layer and be last"
                    )
                literal = _name(layer.get("literal"))
                if literal in names:
                    raise ValueError("duplicate witness level")
                names.add(literal)
                levels.extend(_lifts(layer, prev, vertices))
        rules: dict[str, str] = {}
        failures: dict[str, str] = {}
        for key, value in _obj(spec["rules"]).items():
            key = _name(key)
            if isinstance(value, str):
                rules[key] = _name(value)
                continue
            query = _obj(value, "blocked reason")
            rules[key] = _name(query["blocked"])
            reason = _name(query["reason"])
            if reason not in {
                "nonunit_cycle",
                "no_common_fixed_point",
                "boundary_conflict",
                "local_infeasible",
            }:
                raise ValueError("unsupported obstruction requirement")
            failures[key] = reason
        callers: tuple[str, ...] = ()
        through = None
        if spec["extract"] is not None:
            bind = _obj(spec["extract"], "callers through")
            callers = _names(bind["callers"])
            through = _name(bind["through"])
        if (through is not None and through not in names) or not set(
            rules.values()
        ) <= names:
            raise ValueError("unknown witness level in binding")
        return cls(
            pin,
            hashlib.sha256(data).hexdigest(),
            tuple(levels),
            callers,
            through,
            rules,
            failures,
        )

    def check(self, digest: str, labels: Collection[str] | None = None) -> None:
        if digest != self.sha256:
            raise ValueError("witness snapshot mismatch")
        if labels is not None and any(
            k not in labels for k in (*self.callers, *self.requirements)
        ):
            raise ValueError("unknown assertion in witness bindings")

    def admits(self, level: str | None) -> bool:
        return any(
            row["name"] == level and row["feasible"] is True for row in self.levels
        )

    def obstruction(self) -> tuple[str, str] | None:
        """Only the first failed lift can justify a negative search hint.

        Every previously viable prefix must fail with the same typed cause.
        Missing or incompatible local masks never count as a counterexample.
        """
        for row in self.levels:
            if row["feasible"]:
                continue
            name = str(row["name"])
            if row["obstruction"] == "no_common_fixed_point":
                return name, "no_common_fixed_point"
            attempts = row.get("attempts")
            if isinstance(attempts, list) and attempts:
                reasons = {a["obstruction"]["reason"] for a in attempts}
                if len(reasons) == 1:
                    return name, reasons.pop()
            return None
        return None

    def allows(self, rule: str) -> bool:
        if rule in self.failures:
            return self.obstruction() == (self.requirements[rule], self.failures[rule])
        return self.admits(self.requirements.get(rule))

    def conflicts(self) -> Row | None:
        """Expose one exact failed prefix per reason at the first failed level."""
        for j, level in enumerate(self.levels):
            if level["feasible"]:
                continue
            attempts = level.get("attempts")
            if not isinstance(attempts, list) or not attempts:
                return None
            parent = next(
                r["values"] for r in reversed(self.levels[:j]) if r["kind"] == "finite"
            )
            assert isinstance(parent, tuple)
            counts: Counter[str] = Counter()
            examples: dict[str, Row] = {}
            for attempt in attempts:
                conflict = attempt["obstruction"]
                reason = conflict["reason"]
                counts[reason] += 1
                if reason not in examples:
                    i = attempt["prefix"]
                    examples[reason] = dict(prefix=i, value=parent[i], **conflict)
            return dict(level=level["name"], counts=dict(counts), examples=examples)
        return None

    def describe(self, rules: Collection[str] = ()) -> Row:
        return dict(
            schema="skfd.witness-report.v1",
            sha256=self.sha256,
            input_sha256=self.digest,
            conflicts=self.conflicts(),
            layers=self.levels,
            deepest=next(
                (r["name"] for r in reversed(self.levels) if r["feasible"]), None
            ),
            first_failure=next(
                (r["name"] for r in self.levels if not r["feasible"]), None
            ),
            extract=None
            if self.through is None
            else dict(
                callers=self.callers,
                through=self.through,
                eligible=self.admits(self.through),
            ),
            rules={
                r: (
                    dict(
                        blocked=self.requirements[r],
                        reason=self.failures[r],
                        eligible=self.allows(r),
                    )
                    if r in self.failures
                    else dict(through=self.requirements.get(r), eligible=self.allows(r))
                )
                for r in sorted(set(rules) | self.requirements.keys())
            },
        )
