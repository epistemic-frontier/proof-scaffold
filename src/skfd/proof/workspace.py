"""Provisional multi-target editing over one independently verified normal monolith."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Set
from dataclasses import replace
from threading import RLock
from types import MappingProxyType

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
