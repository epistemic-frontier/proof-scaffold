"""One-theorem environments for normal proof attempts and diagnostic replay."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from itertools import combinations
from types import MappingProxyType

from skfd.verifier.axiom_audit import iter_mm_tokens

Formula = tuple[str, ...]
Pair = tuple[str, str]


@dataclass(frozen=True)
class Hypothesis:
    kind: str
    label: str
    formula: Formula


@dataclass(frozen=True)
class Contract:
    hypotheses: tuple[Hypothesis, ...]
    conclusion: Formula
    disjoint: frozenset[Pair]


@dataclass
class _Scope:
    variables: set[str] = field(default_factory=set)
    hypotheses: list[Hypothesis] = field(default_factory=list)
    disjoint: set[Pair] = field(default_factory=set)


@dataclass(frozen=True)
class TheoremSlice:
    digest: str
    target: str
    conclusion: Formula
    proof: tuple[str, ...]
    constants: frozenset[str]
    variables: frozenset[str]
    disjoint: frozenset[Pair]
    hypotheses: Mapping[str, Hypothesis]
    imports: Mapping[str, Contract]

    @classmethod
    def from_verified(
        cls, data: bytes, target: str, *, verified_sha256: str
    ) -> TheoremSlice:
        """The caller supplies the digest from independent full verification."""
        digest = hashlib.sha256(data).hexdigest()
        if digest != verified_sha256:
            raise ValueError("verified artifact digest mismatch")
        return cls._extract(data, target, digest, None)

    @classmethod
    def for_compressed_replay(
        cls, data: bytes, target: str, normal_proof: tuple[str, ...]
    ) -> TheoremSlice:
        """Diagnostic environment only. Upstream proofs are skipped during extraction."""
        return cls._extract(
            data, target, hashlib.sha256(data).hexdigest(), normal_proof
        )

    @classmethod
    def _extract(
        cls, data: bytes, target: str, digest: str, normal_proof: tuple[str, ...] | None
    ) -> TheoremSlice:
        for env in cls._scan(data, {target}, digest, normal_proof, {}, None):
            return env
        raise ValueError(f"unknown theorem {target}")

    @classmethod
    def _scan(
        cls,
        data: bytes,
        targets: set[str],
        digest: str,
        normal_proof: tuple[str, ...] | None,
        previous: dict[str, Contract],
        edges: dict[str, frozenset[str]] | None,
    ) -> Iterator[TheoremSlice]:
        if b"DEV_STUBBED" in data:
            raise ValueError("a development stub cannot supply a base snapshot")
        tokens = iter_mm_tokens(data.decode("utf-8"))
        scopes = [_Scope()]
        constants: set[str] = set()

        def until(end: str) -> Iterator[str]:
            for token in tokens:
                if token == end:
                    return
                if token.startswith("$"):
                    break
                yield token
            raise ValueError(f"expected {end}")

        for label in tokens:
            scope = scopes[-1]
            if label == "${":
                scopes.append(_Scope())
            elif label == "$}":
                scopes.pop()
            elif label == "$c":
                constants.update(until("$."))
            elif label == "$v":
                scope.variables.update(until("$."))
            elif label == "$d":
                scope.disjoint.update(combinations(sorted(until("$.")), 2))
            elif label.startswith("$"):
                raise ValueError(f"expected a self-contained database, found {label}")
            else:
                kind = next(tokens, "")
                if kind not in {"$f", "$e", "$a", "$p"}:
                    raise ValueError(f"unknown declaration {kind}")
                expr = tuple(until("$=" if kind == "$p" else "$."))
                if kind in {"$f", "$e"}:
                    scope.hypotheses.append(Hypothesis(kind, label, expr))
                    continue
                variables = frozenset(v for s in scopes for v in s.variables)
                hyps = tuple(h for s in scopes for h in s.hypotheses)
                dv = frozenset(pair for s in scopes for pair in s.disjoint)
                proof: tuple[str, ...] = ()
                if kind == "$p":
                    stream = until("$.")
                    if edges is not None or label in targets:
                        proof = tuple(stream)
                    else:
                        for _ in stream:
                            pass
                    if edges is not None:
                        if not proof or proof[0] == "(":
                            raise ValueError("workspace requires verified normal RPN")
                        edges[label] = frozenset(t for t in proof if t in previous)
                if kind == "$p" and label in targets:
                    if normal_proof is not None:
                        if not proof or proof[0] != "(":
                            raise ValueError(
                                "replay target requires a compressed proof"
                            )
                        proof = normal_proof
                    if not proof or proof[0] == "(":
                        raise ValueError("target requires normal RPN")
                    active = {h.label: h for h in hyps}
                    # Restrict edits to the target's original direct imports. Their
                    # definitions precede it, so they cannot depend on this target.
                    imports = {
                        key: previous[key] for key in sorted(set(proof) - active.keys())
                    }
                    yield cls(
                        digest,
                        label,
                        expr,
                        proof,
                        frozenset(constants),
                        variables,
                        dv,
                        MappingProxyType(active),
                        MappingProxyType(imports),
                    )
                needed = variables.intersection(expr).union(
                    *(variables.intersection(h.formula) for h in hyps if h.kind == "$e")
                )
                previous[label] = Contract(
                    tuple(h for h in hyps if h.kind == "$e" or h.formula[1] in needed),
                    expr,
                    frozenset((x, y) for x, y in dv if x in needed and y in needed),
                )

    def dev_text(self, proof: tuple[str, ...]) -> str:
        """Emit an isolated differential-verification input for a closed candidate."""
        visible = self.imports.keys() | self.hypotheses.keys()
        if not proof or any(label not in visible for label in proof):
            raise ValueError("expected a closed proof over visible labels")
        # A provider may use scoped variables no longer active at the target.
        variables = set(self.variables)
        used_imports = sorted(set(proof).intersection(self.imports))
        for label in used_imports:
            variables.update(
                h.formula[1] for h in self.imports[label].hypotheses if h.kind == "$f"
            )
        used_names = visible | variables | self.constants | {self.target}
        lines = ["$( DEV_STUBBED $)", "$c " + " ".join(sorted(self.constants)) + " $."]
        if variables:
            lines.append("$v " + " ".join(sorted(variables)) + " $.")
        counter = 0
        for label in used_imports:
            frame = self.imports[label]
            lines.append("${")
            lines.extend(f"$d {x} {y} $." for x, y in sorted(frame.disjoint))
            for hyp in frame.hypotheses:
                while f"stub.{counter}" in used_names:
                    counter += 1
                lines.append(f"stub.{counter} {hyp.kind} {' '.join(hyp.formula)} $.")
                counter += 1
            lines.extend([f"{label} $a {' '.join(frame.conclusion)} $.", "$}"])
        lines.append("${")
        lines.extend(f"$d {x} {y} $." for x, y in sorted(self.disjoint))
        lines.extend(
            f"{h.label} {h.kind} {' '.join(h.formula)} $."
            for h in self.hypotheses.values()
        )
        lines.extend(
            [
                f"{self.target} $p {' '.join(self.conclusion)} $= {' '.join(proof)} $.",
                "$}",
            ]
        )
        return "\n".join(lines) + "\n"
