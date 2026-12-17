"""Extract proof-constructor documentation once per source file and build."""

from __future__ import annotations

import ast
from pathlib import Path

from skfd.core.origin import OriginRecord


class ProofDocs:
    def __init__(self) -> None:
        self._cache: dict[str, dict[str, str]] = {}

    def lookup(self, origin: OriginRecord | None, label: str) -> str:
        if origin is None or not origin.file.endswith(".py"):
            return ""
        if origin.file not in self._cache:
            docs: dict[str, str] = {}
            try:
                tree = ast.parse(Path(origin.file).read_text(encoding="utf-8"))
                for fn in ast.walk(tree):
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        docs.setdefault(fn.name, ast.get_docstring(fn) or "")
            except (OSError, ValueError, SyntaxError):
                pass
            self._cache[origin.file] = docs
        return self._cache[origin.file].get("prove_" + label.replace(".", "_"), "")
