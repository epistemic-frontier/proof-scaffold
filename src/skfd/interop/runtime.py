"""Temporary, closure-specific Python import paths for explicit proof units."""

from __future__ import annotations

import ast
import importlib
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType

from .store import Manifest, locate, validate_name


def source_target(project: Path, target: str, requires: Sequence[str]) -> Path | None:
    path = (project / target).resolve()
    if path.suffix not in (".py", ".mm"):
        if requires:
            raise ValueError("Use --require with a .mm or .py source file")
        return None
    if not path.is_file() and Path(target).name == target and locate(project, target):
        return None
    if path.suffix == ".py" and not requires:
        if not path.is_file():
            return None
        # Keep legacy prove_* / build_proof(mm) scripts on the original path.
        for fn in ast.parse(path.read_bytes(), filename=str(path)).body:
            if (
                isinstance(fn, ast.FunctionDef)
                and fn.name == "build"
                and len(fn.args.args) == 1
            ):
                return path
        return None
    if not path.is_file():
        raise ValueError(f"Missing source {path}")
    validate_name(path.stem)
    return path


@contextmanager
def imports(units: Mapping[str, tuple[Path, Manifest]]) -> Iterator[None]:
    paths: dict[str, Path] = {}
    for folder, m in units.values():
        if m.language != "py":
            continue
        f = folder / m.entry
        if f.parent == folder:
            continue
        if m.module in sys.stdlib_module_names or m.module == "skfd":
            raise ValueError(f"Reserved Python module {m.module}")
        if m.module in paths:
            raise ValueError(f"Two active units own Python module {m.module}")
        paths[m.module] = f.parent.parent
    if not paths:
        yield
        return

    def selected(key: str) -> bool:
        return key.partition(".")[0] in paths

    previous = {k: mod for k, mod in list(sys.modules.items()) if selected(k)}
    old = sys.path[:]
    try:
        for key in previous:
            sys.modules.pop(key, None)
        sys.path[:0] = [str(path) for path in paths.values()]
        importlib.invalidate_caches()
        yield
    finally:
        sys.path[:] = old
        for key in list(sys.modules):
            if selected(key):
                sys.modules.pop(key, None)
        sys.modules.update(previous)


def single_module(name: str, path: Path) -> ModuleType:
    """Load a selected single-file builder directly, with no stale bytecode."""
    mod = ModuleType("_skfd_unit_" + name.replace("-", "_"))
    mod.__file__ = str(path)
    key = mod.__name__
    previous = sys.modules.get(key)
    sys.modules[key] = mod
    try:
        exec(
            compile(path.read_bytes(), str(path), "exec", dont_inherit=True),
            mod.__dict__,
        )
    finally:
        if previous is None:
            sys.modules.pop(key, None)
        else:
            sys.modules[key] = previous
    return mod
