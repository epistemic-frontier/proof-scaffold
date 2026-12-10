"""Provisional multi-target editing over one independently verified normal monolith."""

from __future__ import annotations

import hashlib
import sys
from collections.abc import Mapping, Set
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import MappingProxyType

from skfd.driver.replay import ReplayReport, ReplaySource, diagnose_compressed
from skfd.verifier import VerificationFailure
from skfd.verifier.aggregate import run_all, summarize
from skfd.verifier.axiom_audit import audit_release

from .dependency_policy import DependencyPolicy
from .integration import (
    _statements,
    compress_committed,
    emit_committed,
    rebuild_committed,
)
from .session import ProofSession
from .slice import Contract, TheoremSlice


class WorkspaceVerificationFailure(ValueError):
    """Both verifier outcomes remain in the message; replay explains the first failure."""

    def __init__(self, message: str, verifier: str, report: ReplayReport):
        super().__init__(
            f"{message}\n{verifier} replay: {report.kind}; evidence: {report.evidence}"
        )
        self.verifier = verifier
        self.report = report


def _normal_source(data: bytes, target: str) -> ReplaySource:
    for statement in _statements(data.decode("utf-8")):
        if statement[:2] == [target, "$p"]:
            start = statement.index("$=")
            return ReplaySource(
                tuple(statement[2:start]), tuple(statement[start + 1 : -1])
            )
    raise ValueError(f"unknown theorem {target}")


class ProofWorkspace:
    def __init__(
        self,
        data: bytes,
        *,
        verified_sha256: str,
        helpers: Mapping[str, Set[str]],
        forbidden_dependencies: Mapping[str, Set[str]] | None = None,
    ):
        """Keys select editable theorems. Values explicitly admit extra assertions."""
        digest = hashlib.sha256(data).hexdigest()
        if digest != verified_sha256:
            raise ValueError("verified artifact digest mismatch")
        self._data = data
        self._digest = digest
        contracts: dict[str, Contract] = {}
        self._edges: dict[str, frozenset[str]] = {}
        self._lock = RLock()
        self._graph_version = 0
        slices = {
            env.target: env
            for env in TheoremSlice._scan(
                data, set(helpers), digest, None, contracts, self._edges
            )
        }
        self._forbidden = {
            root: frozenset(labels)
            for root, labels in (forbidden_dependencies or {}).items()
        }
        self._policy = (
            DependencyPolicy(self._forbidden, contracts.keys(), self._edges)
            if forbidden_dependencies
            else None
        )
        self._sessions: dict[str, ProofSession] = {}
        for target, extra in helpers.items():
            if target not in slices or not set(extra).issubset(contracts):
                raise ValueError(f"unknown target or helper for {target}")
            env = slices[target]
            imports = dict(env.imports)
            imports.update((label, contracts[label]) for label in extra)
            self._sessions[target] = ProofSession(
                replace(env, imports=MappingProxyType(imports)), _workspace=self
            )

    def session(self, target: str) -> ProofSession:
        return self._sessions[target]

    def _snapshot(self) -> tuple[dict[str, tuple[str, ...]], dict[str, frozenset[str]]]:
        with self._lock:
            edits = {
                label: session._proof
                for label, session in self._sessions.items()
                if session._proof != session._env.proof
            }
            return edits, self._edges.copy()

    def emit_full(self, *, compressed: bool = False) -> bytes:
        """Return one consistent, deterministic snapshot of all committed proofs."""
        edits, edges = self._snapshot()
        data = emit_committed(self._data, self._digest, edits, edges)
        return compress_committed(data) if compressed else data

    def verify_full(
        self,
        *,
        knife: Path,
        approved_axioms: str,
        expected_exports: str,
        timeout_sec: int = 60,
        compressed: bool = False,
        evidence_dir: Path = Path("build/workspace-failures"),
    ) -> bytes:
        """Return the exact bytes audited and accepted by both verifiers."""
        edits, edges = self._snapshot()
        normal = emit_committed(self._data, self._digest, edits, edges)
        data = compress_committed(normal) if compressed else normal
        audit_release(
            data.decode("utf-8"),
            approved_axioms,
            expected_exports=expected_exports,
            forbidden_dependencies=self._forbidden,
        )
        with TemporaryDirectory() as directory:
            artifact = Path(directory) / "workspace.mm"
            artifact.write_bytes(data)
            commands = {
                "mmverify": [sys.executable, "-m", "skfd.verifier.mmverify"],
                "knife": [str(knife), "--verify"],
            }
            results = run_all(artifact, commands.items(), timeout_sec)
            failures = [result for result in results if not result.passed]
            if failures:
                message = (
                    summarize(results) + "\n" + "\n".join(r.output for r in failures)
                )
                if not compressed:
                    raise ValueError(message)
                first = failures[0]
                report = diagnose_compressed(
                    artifact,
                    VerificationFailure(message, first.returncode, first.output)
                    if first.completed
                    else OSError(first.output),
                    commands[first.name],
                    lambda label: _normal_source(normal, label),
                    timeout_sec=timeout_sec,
                    evidence_dir=evidence_dir,
                )
                raise WorkspaceVerificationFailure(message, first.name, report)
        rebuilt = rebuild_committed(self._data, self._digest, edits)
        if compressed:
            rebuilt = compress_committed(rebuilt)
        if rebuilt != data:
            raise ValueError(
                f"workspace cold rebuild mismatch: verified sha256={hashlib.sha256(data).hexdigest()}, "
                f"rebuilt sha256={hashlib.sha256(rebuilt).hexdigest()}"
            )
        return data

    def _commit_edges(self, target: str, dependencies: frozenset[str]) -> None:
        if self._edges[target] == dependencies:
            return
        if self._policy is not None:
            self._policy.update(target, dependencies, self._edges)
        self._edges[target] = dependencies
        self._graph_version += 1

    def _cycle_edge(self, target: str, dependencies: frozenset[str]) -> str | None:
        # Existing committed edges are acyclic. Only added edges can close a cycle.
        visited: set[str] = set()
        for helper in sorted(dependencies - self._edges[target]):
            pending = [helper]
            while pending:
                node = pending.pop()
                if node == target:
                    return helper
                if node not in visited:
                    visited.add(node)
                    pending.extend(self._edges.get(node, ()))
        return None
