"""Project 030 integration policy over actual assertion references."""

from __future__ import annotations

from collections import ChainMap, deque
from collections.abc import Mapping, Set


class ForbiddenDependency(ValueError):
    def __init__(self, path: tuple[str, ...]) -> None:
        self.path = path
        super().__init__("forbidden dependency: " + " -> ".join(path))


class DependencyPolicy:
    def __init__(
        self,
        forbidden: Mapping[str, Set[str]],
        assertions: Set[str],
        edges: Mapping[str, frozenset[str]],
    ) -> None:
        self._rules = {root: frozenset(labels) for root, labels in forbidden.items()}
        self._callers: dict[str, set[str]] = {}
        for root, labels in sorted(self._rules.items()):
            if root not in edges:
                raise ValueError(f"unknown policy theorem: {root}")
            unknown = labels.difference(assertions)
            if unknown:
                raise ValueError(f"unknown forbidden assertion: {min(unknown)}")
            self._audit(root, edges)
        for caller, deps in edges.items():
            for dep in deps:
                self._callers.setdefault(dep, set()).add(caller)

    def _audit(self, root: str, edges: Mapping[str, frozenset[str]]) -> None:
        """Report a deterministic shortest path through one or more proof edges."""
        forbidden = self._rules[root]
        if not forbidden:
            return
        parents = {root: root}
        pending = deque([root])
        while pending:
            node = pending.popleft()
            for dep in sorted(edges.get(node, ())):
                if dep in forbidden:
                    path = [dep, node]
                    while path[-1] != root:
                        path.append(parents[path[-1]])
                    raise ForbiddenDependency(tuple(reversed(path)))
                if dep not in parents:
                    parents[dep] = node
                    pending.append(dep)

    def update(
        self,
        target: str,
        dependencies: frozenset[str],
        edges: dict[str, frozenset[str]],
    ) -> None:
        """Validate the overlay before updating reverse edges under the workspace lock."""
        added = dependencies - edges[target]
        if added:
            affected = {target}
            pending = [target]
            while pending:
                for caller in self._callers.get(pending.pop(), ()):
                    if caller not in affected:
                        affected.add(caller)
                        pending.append(caller)
            overlay = ChainMap({target: dependencies}, edges)
            for root in sorted(affected.intersection(self._rules)):
                self._audit(root, overlay)
        for dep in edges[target] - dependencies:
            self._callers[dep].remove(target)
        for dep in added:
            self._callers.setdefault(dep, set()).add(target)
