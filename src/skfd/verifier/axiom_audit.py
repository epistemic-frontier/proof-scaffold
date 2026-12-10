"""Audit axiom frames, public theorem frames and proof dependencies in a monolith."""

from __future__ import annotations

import argparse
import re
from collections import deque
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path


class AuditError(ValueError):
    """The database violates the audit policy or the self-contained input grammar."""


@dataclass
class Scope:
    hypothesis_labels: list[str] = field(default_factory=list)
    variables: set[str] = field(default_factory=set)
    hypotheses: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)
    disjoint: set[tuple[str, str]] = field(default_factory=set)


@dataclass(frozen=True)
class Frame:
    hypotheses: tuple[tuple[str, tuple[str | int, ...]], ...]
    conclusion: tuple[str | int, ...]
    disjoint: frozenset[tuple[int, int]]


def iter_mm_tokens(source: str) -> Iterator[str]:
    comment = False
    for match in re.finditer(r"[^ \t\r\n\f]+", source):
        token = match.group()
        if token == "$(" and not comment:
            comment = True
        elif token == "$)" and comment:
            comment = False
        elif token in {"$(", "$)"}:
            raise AuditError("invalid comment delimiter")
        elif not comment:
            if not token.isascii() or not token.isprintable():
                raise AuditError("invalid token outside comment")
            yield token
    if comment:
        raise AuditError("unterminated comment")


def _canonical_frame(
    scopes: list[Scope],
    hypotheses: list[tuple[str, tuple[str, ...]]],
    conclusion: tuple[str, ...],
    active_variables: set[str],
) -> Frame:
    mandatory_variables = active_variables.intersection(conclusion)
    for kind, body in hypotheses:
        if kind == "$e":
            mandatory_variables.update(active_variables.intersection(body))

    numbering: dict[str, int] = {}

    def canonical(body: tuple[str, ...]) -> tuple[str | int, ...]:
        return tuple(
            numbering.setdefault(token, len(numbering))
            if token in mandatory_variables
            else token
            for token in body
        )

    mandatory = tuple(
        (kind, canonical(body))
        for kind, body in hypotheses
        if kind == "$e" or body[1] in mandatory_variables
    )
    result = canonical(conclusion)
    pairs = frozenset(
        (min(numbering[x], numbering[y]), max(numbering[x], numbering[y]))
        for scope in scopes
        for x, y in scope.disjoint
        if x in mandatory_variables and y in mandatory_variables
    )
    return Frame(mandatory, result, pairs)


@dataclass
class _Frames:
    axioms: dict[str, Frame] = field(default_factory=dict)
    exports: dict[str, Frame] = field(default_factory=dict)


def _used_labels(proof: tuple[str, ...], mandatory: int) -> Iterator[str]:
    """Read explicit label calls. Saved-formula recalls introduce no new edges."""
    if proof[0] != "(":
        yield from proof
        return
    try:
        end = proof.index(")")
    except ValueError:
        raise AuditError("unterminated compressed table") from None
    slots = mandatory + end - 1
    limit = slots
    prefix = 0
    can_save = False
    if end + 1 == len(proof):
        raise AuditError("empty compressed stream")
    for chunk in proof[end + 1 :]:
        for char in chunk:
            if "U" <= char <= "Y":
                prefix = 5 * prefix + ord(char) - ord("U") + 1
                if 20 * prefix >= limit:
                    raise AuditError("compressed reference out of range")
                can_save = False
            elif "A" <= char <= "T":
                index = 20 * prefix + ord(char) - ord("A")
                if index >= limit:
                    raise AuditError("compressed reference out of range")
                if mandatory <= index < slots:
                    yield proof[1 + index - mandatory]
                prefix = 0
                can_save = True
            elif char == "Z" and can_save:
                limit += 1
                can_save = False
            else:
                raise AuditError("invalid compressed instruction")
    if prefix:
        raise AuditError("incomplete compressed reference")


def _audit_paths(
    edges: dict[str, frozenset[str]],
    axioms: Collection[str],
    forbidden: Mapping[str, Collection[str]],
) -> None:
    assertions = edges.keys() | set(axioms)
    for root, labels in sorted(forbidden.items()):
        if root not in edges:
            raise AuditError(f"unknown policy theorem: {root}")
        blocked = frozenset(labels)
        unknown = blocked - assertions
        if unknown:
            raise AuditError(f"unknown forbidden assertion: {min(unknown)}")
        pending = deque([root])
        parents = {root: root}
        while pending:
            caller = pending.popleft()
            for dep in sorted(edges.get(caller, ())):
                if dep in blocked:
                    path = [dep, caller]
                    while path[-1] != root:
                        path.append(parents[path[-1]])
                    raise AuditError(
                        "forbidden dependency: " + " -> ".join(reversed(path))
                    )
                if dep not in parents:
                    parents[dep] = caller
                    pending.append(dep)


def _frames(
    source: str,
    *,
    policy: bool,
    export_labels: Collection[str] = (),
    edges: dict[str, frozenset[str]] | None = None,
) -> _Frames:
    if "DEV_STUBBED" in source:
        raise AuditError("development artifact")
    tokens = iter_mm_tokens(source)
    scopes = [Scope()]
    constants: set[str] = set()
    variable_names: set[str] = set()
    labels: set[str] = set()
    frames = _Frames()

    def read_until(end: str) -> tuple[str, ...]:
        body: list[str] = []
        for item in tokens:
            if item == end:
                return tuple(body)
            if "$" in item:
                break
            body.append(item)
        raise AuditError(f"expected {end}")

    for word in tokens:
        scope = scopes[-1]
        if word == "${":
            scopes.append(Scope())
            continue
        if word == "$}":
            if len(scopes) == 1:
                raise AuditError("unexpected scope exit")
            scopes.pop()
            continue
        active = {var for frame in scopes for var in frame.variables}
        if word in {"$c", "$v", "$d"}:
            names = read_until("$.")
            if not names or len(set(names)) != len(names):
                raise AuditError(f"empty or duplicate declaration in {word}")
            if word == "$d":
                if len(names) < 2 or not active.issuperset(names):
                    raise AuditError("invalid disjoint declaration")
                scope.disjoint.update(combinations(names, 2))
            elif word == "$c":
                if len(scopes) > 1 or not (
                    constants | variable_names | labels
                ).isdisjoint(names):
                    raise AuditError("invalid constant declaration")
                constants.update(names)
            else:
                if not (active | constants | labels).isdisjoint(names):
                    raise AuditError("invalid variable declaration")
                scope.variables.update(names)
                variable_names.update(names)
            continue

        if (
            not re.fullmatch(r"[A-Za-z0-9_.-]+", word)
            or word in labels
            or word in constants
            or word in variable_names
        ):
            raise AuditError(f"invalid or duplicate label: {word}")
        labels.add(word)
        kind = next(tokens, "")
        if kind not in {"$a", "$p", "$e", "$f"} or (policy and kind == "$p"):
            raise AuditError(f"{word}: unexpected statement {kind}")
        expr = read_until("$=" if kind == "$p" else "$.")
        if (
            not expr
            or expr[0] not in constants
            or not (constants | active).issuperset(expr)
        ):
            raise AuditError(f"{word}: invalid or out-of-scope expression")
        hypotheses = [h for s in scopes for h in s.hypotheses]
        typed = {h[1][1] for h in hypotheses if h[0] == "$f"}
        used = active.intersection(expr)
        if kind == "$f":
            if len(expr) != 2 or expr[1] not in active or expr[1] in typed:
                raise AuditError(
                    f"{word}: invalid or duplicate active floating hypothesis"
                )
        elif not typed.issuperset(used):
            raise AuditError(f"{word}: missing active floating hypothesis")
        if kind in {"$f", "$e"}:
            scope.hypotheses.append((kind, expr))
            if edges is not None:
                scope.hypothesis_labels.append(word)
        elif kind == "$p":
            proof = read_until("$.")
            if (
                not proof
                or "?" in proof
                or (proof[0] == "(" and any("?" in p for p in proof))
            ):
                raise AuditError(f"{word}: incomplete proof")
            if word in export_labels or (edges is not None and proof[0] == "("):
                frame = _canonical_frame(scopes, hypotheses, expr, active)
                if word in export_labels:
                    frames.exports[word] = frame
                mandatory_count = len(frame.hypotheses)
            else:
                mandatory_count = 0
            if edges is not None:
                active_hyps = {label for s in scopes for label in s.hypothesis_labels}
                calls = set(_used_labels(proof, mandatory_count)) - active_hyps
                for label in calls:
                    if label not in edges and label not in frames.axioms:
                        raise AuditError(f"{word}: unknown proof reference {label}")
                edges[word] = frozenset(calls)
        else:
            frames.axioms[word] = _canonical_frame(scopes, hypotheses, expr, active)
    if len(scopes) != 1:
        raise AuditError("unclosed scope")
    return frames


@dataclass(frozen=True)
class AuditCounts:
    axioms: int
    exports: int


def policy_labels(policy: str) -> frozenset[str]:
    """Return assertion labels from a validated frame manifest."""
    return frozenset(_frames(policy, policy=True).axioms)


def audit_release(
    source: str,
    approved: str,
    *,
    expected_exports: str | None = None,
    forbidden_dependencies: Mapping[str, Collection[str]] | None = None,
) -> AuditCounts:
    """Check approved axioms, required theorem frames and optional dependency rules."""
    expected = _frames(approved, policy=True).axioms
    exports = (
        _frames(expected_exports, policy=True).axioms
        if expected_exports is not None
        else {}
    )
    edges: dict[str, frozenset[str]] | None = {} if forbidden_dependencies else None
    actual = _frames(source, policy=False, export_labels=exports, edges=edges)
    for label in sorted(actual.axioms.keys() | expected.keys()):
        if label not in expected:
            raise AuditError(f"unapproved axiom: {label}")
        if label not in actual.axioms:
            raise AuditError(f"missing axiom: {label}")
        if expected[label] != actual.axioms[label]:
            raise AuditError(f"changed axiom frame: {label}")
    for label in sorted(exports):
        if label not in actual.exports:
            raise AuditError(f"missing theorem export: {label}")
        if exports[label] != actual.exports[label]:
            raise AuditError(f"changed theorem export frame: {label}")
    if edges is not None and forbidden_dependencies:
        _audit_paths(edges, actual.axioms, forbidden_dependencies)
    return AuditCounts(len(actual.axioms), len(actual.exports))


def audit(source: str, approved: str) -> int:
    """Require exactly the axioms in the independently maintained declaration file."""
    return audit_release(source, approved).axioms


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--approved", type=Path, required=True)
    parser.add_argument(
        "--expected-exports",
        type=Path,
        help="Declaration-only file of required public theorem frames",
    )
    parser.add_argument(
        "--forbid",
        nargs=2,
        action="append",
        default=[],
        metavar=("THEOREM", "ASSERTION"),
        help="Reject a transitive proof dependency (repeatable)",
    )
    args = parser.parse_args()
    forbidden: dict[str, set[str]] = {}
    for theorem, assertion in args.forbid:
        forbidden.setdefault(theorem, set()).add(assertion)
    try:
        counts = audit_release(
            args.database.read_text(encoding="utf-8"),
            args.approved.read_text(encoding="utf-8"),
            expected_exports=args.expected_exports.read_text(encoding="utf-8")
            if args.expected_exports is not None
            else None,
            forbidden_dependencies=forbidden,
        )
    except (AuditError, OSError, UnicodeError) as error:
        check = (
            "release"
            if forbidden
            else ("release frame" if args.expected_exports is not None else "axiom")
        )
        parser.exit(1, f"{check} audit failed: {error}\n")
    print(f"Audited {counts.axioms} axiom frames")
    if forbidden:
        print(f"Audited forbidden dependencies for {len(forbidden)} theorems")
    if args.expected_exports is not None:
        print(f"Audited {counts.exports} public theorem frames")


if __name__ == "__main__":
    main()
