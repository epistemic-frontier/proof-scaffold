"""Bounded proof templates. Every proposed body is replayed in the receiving library."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from skfd.interop.mm import IncludeGraph
from skfd.linker.emit.compressed import compress
from skfd.proof.slice import Contract, Formula, TheoremSlice
from skfd.verifier.mmverify import MMError

from .demand import _read, _steps
from .facts import Fact, Queries
from .source import Source

# Donor saves may encode an exponentially large proof. Limit both the result
# and total intermediate work, including arguments copied by a bridge.
_MAX_BODY = 4096
_MAX_WORK = 131072
_MAX_CHOICES = 16


@dataclass(frozen=True)
class Template:
    frame: Contract
    steps: tuple[str | int | None, ...]
    calls: dict[str, Contract]


@dataclass(frozen=True)
class Candidate:
    origin: str
    proof: tuple[str, ...]
    bridge: tuple[str, ...] = ()


def _env(
    frame: Contract, proof: tuple[str, ...], imports: Mapping[str, Contract]
) -> TheoremSlice:
    return TheoremSlice(
        "",
        "",
        frame.conclusion,
        proof,
        frozenset(),
        frozenset(h.formula[1] for h in frame.hypotheses if h.kind == "$f"),
        frame.disjoint,
        {h.label: h for h in frame.hypotheses},
        imports,
    )


def templates(path: Path, wanted: set[str]) -> dict[str, Template | str]:
    """Read a prefix as untrusted hints. Keep only the selected proof streams."""
    if path.is_symlink() or not path.is_file() or path.suffix != ".mm":
        raise ValueError(f"Expected a regular .mm donor file: {path}")
    if not wanted:
        return {}
    path = path.resolve()
    source = Source(path, {}, {Fact.FRAMES})
    out: dict[str, Template | str] = {}
    try:
        for _, _, label, op, body in source.statements(IncludeGraph(path.parent)):
            if op != "$p" or label not in wanted:
                continue
            if "$=" not in body or label not in source.contracts:
                raise ValueError(f"Missing proof or frame in donor: {label}")
            proof = tuple(body[body.index("$=") + 1 :])
            frame = source.contracts[label]
            env = _env(frame, proof, source.contracts)
            try:
                steps = tuple(islice(_steps(env, frame), _MAX_BODY + 1))
            except (ValueError, MMError) as exc:
                # Optional dummy hypotheses are outside this template language.
                out[label] = f"Unsupported donor proof ({exc})"
                continue
            if len(steps) > _MAX_BODY:
                out[label] = "Donor step budget exhausted"
            else:
                calls = {
                    k: source.contracts[k]
                    for k in steps
                    if isinstance(k, str) and k in source.contracts and k != label
                }
                out[label] = Template(frame, steps, calls)
            if len(out) == len(wanted):
                break
    except MMError as exc:
        raise ValueError(f"Invalid donor: {exc}") from exc
    return out


def _expand(
    t: Template, frame: Contract, missing: str, bridge: tuple[str, ...]
) -> tuple[str, ...]:
    binding = {
        h.label: k.label
        for h, k in zip(t.frame.hypotheses, frame.hypotheses, strict=True)
    }
    stack: list[tuple[str, ...]] = []
    saved: list[tuple[str, ...]] = []
    work = _MAX_WORK
    for step in t.steps:
        if step is None:
            if not stack:
                raise ValueError("Empty donor save")
            saved.append(stack[-1])
        elif isinstance(step, int):
            stack.append(saved[step])
        elif step in binding:
            stack.append((binding[step],))
        else:
            if step not in t.calls:
                raise ValueError(f"Unknown donor operand {step}")
            args = t.calls[step].hypotheses
            start = len(stack) - len(args)
            if start < 0:
                raise ValueError("Donor stack underflow")
            if step == missing:
                by_name = {h.label: stack[start + i] for i, h in enumerate(args)}
                parts = [by_name.get(k, (k,)) for k in bridge]
            else:
                parts = [*stack[start:], (step,)]
            size = sum(map(len, parts))
            work -= size
            if size > _MAX_BODY or work < 0:
                raise ValueError("Template expansion budget exhausted")
            stack[start:] = [tuple(k for part in parts for k in part)]
    if len(stack) != 1:
        raise ValueError("Expected one donor result")
    return stack[0]


class Search:
    """Exact conclusions, positional template inputs, one missing call schema."""

    def __init__(self, q: Queries) -> None:
        self.q = q
        self.truncated = False
        self.order = {k: i for i, k in enumerate(q.declarations)}
        self.peers: dict[Formula, list[str]] = defaultdict(list)
        self.lengths: dict[tuple[str, int], list[str]] = defaultdict(list)
        for k, d in q.declarations.items():
            if d.kind in ("$a", "$p") and d.formula:
                self.peers[d.formula].append(k)
                self.lengths[d.formula[0], len(d.formula)].append(k)

    def earlier(self, label: str, site: str) -> bool:
        d = self.q.declarations.get(label)
        return bool(
            d and d.kind in ("$a", "$p") and self.order[label] < self.order[site]
        )

    def _leaf(
        self, site: str, frame: Contract, goal: Formula
    ) -> Iterator[tuple[str, ...]]:
        """Solve an extra essential input by one earlier assertion under a typed renaming."""
        inputs = {h.formula: h.label for h in frame.hypotheses if h.kind == "$f"}
        for k in self.lengths[goal[0], len(goal)]:
            if not self.earlier(k, site):
                break
            f = self.q.contract(k)
            if any(h.kind != "$f" for h in f.hypotheses):
                continue
            variables = {h.formula[1] for h in f.hypotheses}
            subst: dict[str, str] = {}
            for x, y in zip(f.conclusion, goal, strict=True):
                if (subst.setdefault(x, y) if x in variables else x) != y:
                    break
            else:
                args = [(h.formula[0], subst[h.formula[1]]) for h in f.hypotheses]
                if all(a in inputs for a in args):
                    yield (*(inputs[a] for a in args), k)

    def _bridges(
        self, site: str, f: Contract, name: str = ""
    ) -> Iterator[tuple[str, ...]]:
        args = {(h.kind, h.formula): (h.label,) for h in f.hypotheses}
        choices = [k for k in self.peers[f.conclusion] if self.earlier(k, site)]
        # Prefer the closest name for a missing lemma and preserve declaration
        # order for ties. The name has no role in validation.
        choices.sort(key=lambda k: -len(k) if name.startswith(k) else 0)
        for k in choices:
            hyps = self.q.contract(k).hypotheses
            absent = [h for h in hyps if (h.kind, h.formula) not in args]
            if not absent:
                yield (*(args[h.kind, h.formula][0] for h in hyps), k)
            elif len(absent) == 1 and absent[0].kind == "$e":
                for leaf in self._leaf(site, f, absent[0].formula):
                    yield (
                        *(p for h in hyps for p in args.get((h.kind, h.formula), leaf)),
                        k,
                    )

    def _limit(self, choices: Iterator[tuple[str, ...]]) -> Iterator[tuple[str, ...]]:
        yield from islice(choices, _MAX_CHOICES)
        if next(choices, None) is not None:
            self.truncated = True

    def candidates(self, site: str, t: Template | str | None) -> Iterator[Candidate]:
        frame = self.q.contract(site)
        for proof in self._limit(self._bridges(site, frame)):
            yield Candidate(proof[-1], proof)
        if isinstance(t, str):
            raise ValueError(t)
        if t is None:
            return
        if frame.conclusion != t.frame.conclusion or [
            (h.kind, h.formula) for h in frame.hypotheses
        ] != [(h.kind, h.formula) for h in t.frame.hypotheses]:
            raise ValueError("Different donor conclusion or hypotheses")
        missing = [k for k in t.calls if not self.earlier(k, site)]
        if len(missing) > 1:
            raise ValueError("Several missing donor calls: " + ", ".join(missing[:4]))
        if not missing:
            yield Candidate("donor", _expand(t, frame, "", ()))
            return
        key = missing[0]
        found = False
        for bridge in self._limit(self._bridges(site, t.calls[key], key)):
            found = True
            yield Candidate("donor", _expand(t, frame, key, bridge), (key, *bridge))
        if not found:
            raise ValueError(f"No local bridge for {key}")

    def replay(self, site: str, proof: tuple[str, ...]) -> tuple[str, set[str]]:
        """Encode, then check the actual emitted bytes with target contracts only."""
        frame = self.q.contract(site)
        mandatory = tuple(h.label for h in frame.hypotheses)
        refs = set(proof).difference(mandatory)
        imports = {}
        for k in sorted(refs):
            if not self.earlier(k, site):
                raise ValueError(f"Invisible or later reference {k}")
            if "(New usage is discouraged.)" in " ".join(
                w for _, w in self.q.description(k)
            ):
                raise ValueError(f"New usage discouraged for {k}")
            imports[k] = self.q.contract(k)
        labels = list(dict.fromkeys((*mandatory, *proof)))
        ids = {k: i for i, k in enumerate(labels)}
        arity = {
            i: len(imports[k].hypotheses) if k in imports else 0 for k, i in ids.items()
        }
        table, code = compress(
            [ids[k] for k in proof],
            [ids[k] for k in mandatory],
            arity,
            lambda i: ("", labels[i], "Label"),
        )
        encoded = ("(", *(labels[i] for i in table), ")", code)
        _read(_env(frame, encoded, imports), frame)
        return " ".join(encoded), refs
