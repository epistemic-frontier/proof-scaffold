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

from skfd.verifier.aggregate import run_all, summarize
from skfd.verifier.axiom_audit import audit_release

from .integration import compress_committed, emit_committed
from .session import ProofSession
from .slice import Contract, TheoremSlice


class ProofWorkspace:
    def __init__(
        self, data: bytes, *, verified_sha256: str, helpers: Mapping[str, Set[str]]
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

    def emit_full(self, *, compressed: bool = False) -> bytes:
        """Return one consistent, deterministic snapshot of all committed proofs."""
        with self._lock:
            edits = {
                label: session._proof
                for label, session in self._sessions.items()
                if session._proof != session._env.proof
            }
            edges = self._edges.copy()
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
    ) -> bytes:
        """Return the exact bytes audited and accepted by both verifiers."""
        data = self.emit_full(compressed=compressed)
        audit_release(
            data.decode("utf-8"), approved_axioms, expected_exports=expected_exports
        )
        with TemporaryDirectory() as directory:
            artifact = Path(directory) / "workspace.mm"
            artifact.write_bytes(data)
            results = run_all(
                artifact,
                [
                    ("mmverify", [sys.executable, "-m", "skfd.verifier.mmverify"]),
                    ("knife", [str(knife), "--verify"]),
                ],
                timeout_sec,
            )
        if not all(result.passed for result in results):
            failures = "\n".join(
                result.output for result in results if not result.passed
            )
            raise ValueError(f"{summarize(results)}\n{failures}")
        return data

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
