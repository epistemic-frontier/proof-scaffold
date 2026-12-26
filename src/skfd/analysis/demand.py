"""Diagnostic replay of a named local proof. Earlier contracts are inputs."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from itertools import combinations

from skfd.proof.session import _advance
from skfd.proof.slice import Contract, Formula, Hypothesis, Pair, TheoremSlice
from skfd.verifier.mmverify import MMError, compressed_indices

from .facts import Demand


def _steps(env: TheoremSlice, frame: Contract) -> Iterator[str | int | None]:
    proof = env.proof
    if proof[:1] != ("(",):
        yield from proof
        return
    end = proof.index(")")
    mandatory = tuple(h.label for h in frame.hypotheses)
    table = proof[1:end]
    if set(mandatory).intersection(table):
        raise ValueError("Repeated mandatory label in compressed table")
    if any(k not in env.imports and k not in env.hypotheses for k in table):
        raise ValueError("Invisible compressed proof reference")
    slots = mandatory + table
    for index in compressed_indices(proof[end + 1 :], len(slots)):
        if index is None:
            yield None
        elif index < len(slots):
            yield slots[index]
        else:
            yield index - len(slots)


def _read(env: TheoremSlice, frame: Contract) -> dict[Pair, tuple[int, str]]:
    reads: dict[Pair, tuple[int, str]] = {}
    stack: list[Formula] = []
    saved: list[Formula] = []
    step = 0
    for token in _steps(env, frame):
        if token is None:
            if not stack:
                raise ValueError("Empty stack on save")
            saved.append(stack[-1])
            continue
        step += 1
        if isinstance(token, int):
            stack.append(saved[token])
        else:
            err = _advance(env, token, stack, step, dv_reads=reads)
            if err:
                raise ValueError(f"{err.code} at step {step} ({token})")
    if stack != [env.conclusion]:
        raise ValueError("Replay did not reach the declared conclusion")
    return reads


def replay(
    label: str,
    frame: Contract,
    proof: list[str],
    variables: frozenset[str],
    hypotheses: Iterable[Hypothesis],
    groups: Iterable[frozenset[str]],
    earlier: Mapping[str, Contract],
) -> Demand | str:
    # This operation is explicitly requested and only concerns one proof.
    # Guard against quadratic expansion of very large ambient declarations.
    pairs: set[Pair] = set()
    budget = 100_000
    for group in groups:
        budget -= len(group) * (len(group) - 1) // 2
        if budget < 0:
            return "Active $d expansion exceeds 100000 pairs"
        pairs.update(combinations(sorted(group), 2))
    env = TheoremSlice(
        "",
        label,
        frame.conclusion,
        tuple(proof),
        frozenset(),
        variables,
        frozenset(pairs),
        {h.label: h for h in hypotheses},
        earlier,
    )
    try:
        reads = _read(env, frame)
        unused = env.disjoint.difference(reads)
        if unused and _read(replace(env, disjoint=frozenset(reads)), frame) != reads:
            return "Reduced replay disagrees"
    except (MMError, ValueError) as exc:
        return str(exc)
    return Demand(tuple((p, *reads[p]) for p in sorted(reads)), tuple(sorted(unused)))
