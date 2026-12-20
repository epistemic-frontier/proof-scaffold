"""Read and install proofscaffold-prove from the same distribution as the CLI."""

from __future__ import annotations

import os
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

_NAME = "proofscaffold-prove"


def _bundled_pages() -> dict[Path, bytes]:
    source = files("skfd").joinpath("skills", _NAME)
    pages = {Path("SKILL.md"): source.joinpath("SKILL.md").read_bytes()}
    for ref in source.joinpath("references").iterdir():
        if ref.is_file() and ref.name.endswith(".md"):
            pages[Path("references", ref.name)] = ref.read_bytes()
    return pages


def check_installation(root: Path) -> dict[str, list[str]]:
    """Check every managed page byte for byte, ignoring user-added files."""
    issues: dict[str, list[str]] = {"missing": [], "different": []}
    for name, expected in sorted(_bundled_pages().items()):
        path = root / name
        if not path.is_file():
            issues["missing"].append(name.as_posix())
        elif path.read_bytes() != expected:
            issues["different"].append(name.as_posix())
    return issues


def skill_topics() -> dict[str, str]:
    """Resolve topics from package resources only, never from a user-supplied path."""
    return {
        ("overview" if path == Path("SKILL.md") else path.stem): data.decode("utf-8")
        for path, data in _bundled_pages().items()
    }


def install_skill(root: Path, *, host: str, force: bool) -> Path:
    parent = root / {"codex": ".agents", "claude": ".claude"}[host] / "skills"
    dest = parent / _NAME
    pages = _bundled_pages()
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as temp:
        stage = Path(temp) / _NAME
        for name, data in pages.items():
            page = stage / name
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_bytes(data)
        if not dest.exists() and not dest.is_symlink():
            try:
                stage.rename(dest)
                return dest
            except OSError:
                if not dest.is_dir():
                    raise

        changes = []
        for name, data in pages.items():
            path = dest / name
            if path.is_file() and path.read_bytes() == data:
                continue
            if dest.is_symlink() or path.parent.is_symlink() or path.is_symlink():
                raise ValueError(f"skill path is a symlink: {path}")
            if path.exists() and (not force or not path.is_file()):
                raise ValueError(
                    f"existing file differs: {path} (use --force to update bundled files)"
                )
            changes.append(name)
        for name in changes:
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / name, dest / name)
    return dest
