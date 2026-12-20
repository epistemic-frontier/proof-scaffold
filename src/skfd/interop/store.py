"""Content-checked proof units under ordered, explicit SKFD_PATH roots."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

SCHEMA = "skfd.unit.v1"
NAME = r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*"


def validate_name(name: str) -> str:
    if not isinstance(name, str) or not re.fullmatch(NAME, name) or name.endswith("."):
        raise ValueError(f"Invalid proof unit name {name!r}")
    return name


def roots(project: Path) -> list[Path]:
    paths = [
        Path(p).expanduser().resolve()
        for p in os.environ.get("SKFD_PATH", "").split(os.pathsep)
        if p
    ]
    return list(dict.fromkeys([*paths, (project / ".skfd-packages").resolve()]))


def digest(folder: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(
        folder.rglob("*"), key=lambda f: f.relative_to(folder).as_posix()
    ):
        rel = path.relative_to(folder)
        if path.is_symlink():
            raise ValueError(f"Symlinks are not supported in installed units: {rel}")
        if "__pycache__" in rel.parts or path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"Expected a regular file in installed unit: {rel}")
        h.update(rel.as_posix().encode() + b"\0")
        with path.open("rb") as source:
            h.update(hashlib.file_digest(source, "sha256").digest())
    return h.hexdigest()


@dataclass(frozen=True)
class Manifest:
    name: str
    entry: str
    language: Literal["py", "mm"]
    module: str
    dependencies: list[str]
    foundation: bool
    source: str
    revision: str
    requires_dist: list[str]
    sha256: str
    includes: list[dict[str, object]] = field(default_factory=list)
    schema: str = SCHEMA
    dependency_sha256: dict[str, str] = field(default_factory=dict)

    def write(self, directory: Path) -> None:
        (directory / "unit.json").write_text(
            json.dumps(asdict(self), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    @classmethod
    def read(cls, directory: Path) -> Manifest:
        file = directory / "unit.json"
        if directory.is_symlink() or file.is_symlink():
            raise ValueError("Expected an installed directory")
        m = cls(**json.loads(file.read_text(encoding="utf-8")))
        if (
            m.schema != SCHEMA
            or m.name != directory.name
            or m.language not in ("mm", "py")
            or not isinstance(m.dependencies, list)
            or not isinstance(m.dependency_sha256, dict)
            or not m.dependency_sha256.keys() <= set(m.dependencies)
            or not isinstance(m.foundation, bool)
            or not m.entry.endswith("." + m.language)
        ):
            raise ValueError(f"Invalid proof manifest in {directory}")
        validate_name(m.name)
        validate_name(m.module)
        for dep in m.dependencies:
            validate_name(dep)
        payload = directory / "files"
        entry = payload / m.entry
        if (
            payload.is_symlink()
            or not entry.is_file()
            or Path(m.entry).is_absolute()
            or ".." in Path(m.entry).parts
            or not entry.resolve().is_relative_to(payload.resolve())
        ):
            raise ValueError("Invalid proof package entry")
        if digest(payload) != m.sha256:
            raise ValueError(f"Content changed for {m.name} in {directory}")
        return m


def locate(project: Path, name: str) -> Path | None:
    validate_name(name)
    for parent in roots(project):
        unit = parent / name
        if (unit / "unit.json").exists():
            return unit
    return None


def pin_differences(unit: Manifest, units: list[Manifest]) -> list[str]:
    """Advisory only. A proof path does not resolve Python environment requirements."""
    from skfd import __version__

    def normalized(name: str) -> str:
        return re.sub(r"[-_.]+", "-", name).lower()

    versions = {"proof-scaffold": __version__}
    for dep in units:
        if dep.source.startswith(("pypi:", "wheel:")):
            versions[normalized(dep.name)] = dep.revision
    differences = []
    for item in unit.requires_dist:
        pin = re.fullmatch(
            r"([A-Za-z0-9_.-]+)\s*==\s*([A-Za-z0-9_.+!-]+)", item.strip()
        )
        if pin:
            actual = versions.get(normalized(pin[1]))
            # A public == pin also matches a local build of that release.
            # A requested local identifier remains significant. This check
            # is independent of the exact proof payload digests.
            if actual and "+" not in pin[2]:
                selected: str | None = actual.partition("+")[0]
            else:
                selected = actual
            if actual and selected != pin[2]:
                differences.append(f"{unit.name} declares {item}, selected {actual}")
    return differences
