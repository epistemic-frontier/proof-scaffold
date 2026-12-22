"""Read a proof project's build boundary without executing package code."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .store import NAME, validate_name


def validate_rule_id(code: str) -> str:
    if not isinstance(code, str) or not re.fullmatch(NAME + r"::[A-Za-z0-9_.-]+", code):
        raise ValueError("Expected a unit::rule ID for inherited lint rules")
    return code


@dataclass(frozen=True)
class Project:
    name: str
    entry: str | None
    imports: list[str] | None
    pins: dict[str, str]
    requires_dist: list[str]
    ignored_rules: tuple[str, ...] = ()


def read_project(root: Path, *, review: bool = False) -> Project | None:
    path = root / "pyproject.toml"
    if not path.is_file():
        return None
    if path.is_symlink():
        raise ValueError(f"Symbolic project metadata: {path}")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    pkg = data.get("project", {})
    spec = data.get("tool", {}).get("skfd", {})
    entry = spec.get("entry")
    if entry is not None and (
        not isinstance(entry, str)
        or not entry.endswith(".mm")
        or Path(entry).is_absolute()
        or ".." in Path(entry).parts
    ):
        raise ValueError("tool.skfd.entry must be a relative Metamath file")
    imports = spec.get("build-dependencies")
    if imports is not None:
        if not isinstance(imports, list):
            raise ValueError("Invalid tool.skfd.build-dependencies")
        imports = [validate_name(k) for k in imports]
    pins = spec.get("dependency-sha256", {})
    if not isinstance(pins, dict) or any(
        k not in (imports or [])
        or not isinstance(v, str)
        or not re.fullmatch("[a-f0-9]{64}", v)
        for k, v in pins.items()
    ):
        raise ValueError(
            "Expected tool.skfd.dependency-sha256 to map direct imports to SHA-256 digests"
        )
    lint = spec.get("lint", {}) if review else {}
    if not isinstance(lint, dict):
        raise ValueError("Expected a tool.skfd.lint table")
    ignored = lint.get("ignore-inherited", [])
    if not isinstance(ignored, list):
        raise ValueError(
            "Expected tool.skfd.lint.ignore-inherited to list unit::rule IDs"
        )
    return Project(
        pkg.get("name", ""),
        entry,
        imports,
        pins,
        pkg.get("dependencies", []),
        tuple(map(validate_rule_id, ignored)),
    )


def wheel_project(folder: Path, name: str) -> tuple[Path, Project] | None:
    """Recognize a data-only wheel with a descriptor next to its entry."""
    found = []
    for path in sorted(folder.glob("*/pyproject.toml")):
        if path.parent.is_symlink():
            raise ValueError("Unexpected wheel metadata symlink")
        config = read_project(path.parent)
        if config and config.entry:
            if re.sub("[-_.]+", "-", config.name.lower()) != re.sub(
                "[-_.]+", "-", name.lower()
            ):
                raise ValueError("Proof project name does not match wheel metadata")
            found.append((path.parent, config))
    if len(found) > 1:
        raise ValueError("Multiple proof descriptors in wheel")
    return found[0] if found else None
