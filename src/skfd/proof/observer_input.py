"""Finite cover input and exact arithmetic guard construction for positive class 2."""

from __future__ import annotations

from itertools import permutations
import json
from math import gcd
from .observer_cover import (
    three_phase,
    Cell,
    Rule,
    Action,
    solve,
    orbit_cover,
    cyclic_lift,
)
from .observer_models import phases
from .witness import MAX_BYTES, Row, _array, _idx, _name, _obj, _unique


def _integer(x: object) -> int:
    if type(x) is not int or x.bit_length() > 512:
        raise ValueError("bounded integers expected")
    return x


def positive13(triples: list[tuple[int, int, int]]) -> Row:
    """Condition on the weighted root hypotheses. No inference of initial exhaustiveness."""
    if not triples or len(triples) > 4096 or len(set(triples)) != len(triples):
        raise ValueError("expected distinct normalized roots")
    signs = (1, 1, -1)
    allowed = [p for p in permutations(range(3)) if tuple(signs[i] for i in p) == signs]
    cells: list[Cell] = []
    fail: list[set[int]] = [set(), set(), set()]
    ledger = []
    for n, a, b in triples:
        if not (
            0 < b < n
            and a > 0
            and a % 169 == 0
            and n % 13
            and 4 * a < 5 * n
            and gcd(a, b) == gcd(a, n) == gcd(n, b) == 1
        ):
            raise ValueError("expected positive-weight class 2, in order n,A,B")
        oid = f"2/{n}/{a}/{b}"
        data = ((a, 13), (b, 1), (n, 1))
        for perm in allowed:
            row = len(cells)
            ((u, e), (v, f), (z, _)) = tuple(data[i] for i in perm)
            if u + v <= z:
                fail[0].add(row)
            slot = 1 if e == 13 else 2
            x, y = (u, v) if e == 13 else (v, u)
            power = 1
            while x % (power * 13) == 0:
                power *= 13
            res = (13 * (z - y) - 2 * x) % (13 * power)
            if res:
                fail[slot].add(row)
            cells.append(Cell(oid, f"{int(u+v<=z)}/{slot}/{int(bool(res))}"))
            if slot == 1:
                ledger.append(
                    dict(origin=oid, slack=a + b - n, modulus=13 * power, residue=res)
                )
    rules = [
        Rule(
            "linear",
            "close",
            frozenset(fail[0]),
            "normalized strict triangle implies A+B>n",
        )
    ]
    for i in (1, 2):
        rules.append(
            Rule(
                f"lift:{i}",
                "close",
                frozenset(fail[i]),
                "weighted slot requires 13(n-B)=2A modulo 13^(v13(A)+1)",
            )
        )
    moves = []
    for p in allowed[1:]:
        on_cells = tuple(
            i * len(allowed) + allowed.index(tuple(s[j] for j in p))
            for i in range(len(triples))
            for s in allowed
        )
        moves.append(
            Action(
                "".join(str(i + 1) for i in p),
                on_cells,
                (0, p.index(0) + 1, p.index(1) + 1),
            )
        )
    report = solve(cells, rules, [0, 1], moves)
    return dict(
        model="positive13",
        assumption="weighted root conditions, supplied rows only",
        tested=6,
        sign_preserving=len(allowed),
        ledger=ledger,
        result=report,
        missing_without_swap=solve(cells, rules, [0, 1], [])["missing"],
    )


def inspect(raw: bytes) -> Row:
    if len(raw) > MAX_BYTES:
        raise ValueError("oversize observer input")
    obj = _obj(json.loads(raw, object_pairs_hook=_unique))
    if obj.get("schema") == "skfd.positive13.v1":
        _obj(obj, "schema triples")
        triples = []
        for t in _array(obj["triples"]):
            n, a, b = map(_integer, _array(t, 3))
            triples.append((n, a, b))
        return positive13(triples)
    if obj.get("schema") == "skfd.three-phase-input.v1":
        _obj(obj, "schema j r")
        return three_phase(
            tuple(map(_integer, _array(obj["j"]))),
            tuple(map(_integer, _array(obj["r"]))),
        )
    if obj.get("schema") == "skfd.phases.v1":
        _obj(obj, "schema order boundary")
        return phases(_integer(obj["order"]), boundary=_name(obj["boundary"]))
    if obj.get("schema") == "skfd.cyclic-lift.v1":
        _obj(obj, "schema size modulus moves")
        moves = {}
        for label, entry in _obj(obj["moves"]).items():
            perm, shift = _array(entry, 2)
            moves[_name(label)] = (tuple(map(_integer, _array(perm))), _integer(shift))
        return cyclic_lift(_integer(obj["size"]), _integer(obj["modulus"]), moves)
    if obj.get("schema") == "skfd.guard-orbit.v1":
        _obj(obj, "schema rows support kind evidence turns")
        cells = [
            Cell(str(i), _name(seen)) for i, seen in enumerate(_array(obj["rows"]))
        ]
        seed = Rule(
            "seed",
            _name(obj["kind"]),
            frozenset(_idx(i, len(cells)) for i in _array(obj["support"])),
            _name(obj["evidence"]),
        )
        return orbit_cover(
            cells,
            seed,
            {
                _name(k): tuple(map(_integer, _array(v)))
                for k, v in _obj(obj["turns"]).items()
            },
        )
    frame_keys = None
    if "frame_keys" in obj:
        frame_keys = {
            _name(k): tuple(_name(token) for token in _array(v))
            for k, v in _obj(obj.pop("frame_keys")).items()
        }
    _obj(obj, "schema cells rules seeds actions")
    if obj["schema"] != "skfd.cover-input.v1":
        raise ValueError("unknown cover schema")
    cells = []
    for entry in _array(obj["cells"]):
        origin, seen, w, h = _array(entry, 4)
        cells.append(Cell(_name(origin), _name(seen), _integer(h), _integer(w)))
    rules = []
    for item in _array(obj["rules"]):
        name, kind, indices, cite = _array(item, 4)
        rules.append(
            Rule(
                _name(name),
                _name(kind),
                frozenset(_idx(i, len(cells)) for i in _array(indices)),
                _name(cite),
            )
        )
    actions = []
    for entry in _array(obj["actions"]):
        name, cp, rp, price = _array(entry, 4)
        actions.append(
            Action(
                _name(name),
                tuple(map(_integer, _array(cp))),
                tuple(map(_integer, _array(rp))),
                _integer(price),
            )
        )
    return solve(
        cells,
        rules,
        [_idx(i, len(rules)) for i in _array(obj["seeds"])],
        actions,
        frame_keys=frame_keys,
    )
