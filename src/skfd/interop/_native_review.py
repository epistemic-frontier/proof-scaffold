"""Single-file review admission. Python owns source and project policy."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Protocol, cast

from skfd.kernel import negotiate


class Reviewer(Protocol):
    def lint_input(
        self, file: str, source: str, targets: list[str]
    ) -> tuple[int, bytes] | None: ...


def _profile(root: Path, args: argparse.Namespace) -> Path | str:
    if not args.json:
        return "text-output"
    if len(args.sources) != 1:
        return "source-count"
    if (
        args.require
        or args.ignore_inherited
        or args.review_rule
        or getattr(args, "review_base", None)
        or getattr(args, "review_usage", False)
        or getattr(args, "review_changes", None)
        or getattr(args, "review_axiom_prefix", None)
        or getattr(args, "review_dv", None)
        or getattr(args, "review_axiom_bound", None)
    ):
        return "configuration"
    if args.review_cache or args.review_cache_stats:
        return "disk-cache"
    path: Path = root / args.sources[0]
    if path.suffix != ".mm" or path.is_symlink() or not path.is_file():
        return "source-kind"
    path = path.resolve()
    # Never bypass the same project search performed by style_cli._collect.
    for folder in (path.parent, root) if path.is_relative_to(root) else (path.parent,):
        if (folder / "pyproject.toml").is_file():
            return "project"
    return path


def review(
    root: Path, args: argparse.Namespace, targets: tuple[str, ...]
) -> tuple[int, bytes] | str:
    """Return final bytes or a pre-execution reason to select the full resolver."""
    path = _profile(root, args)
    if isinstance(path, str):
        return path
    choice = negotiate("review-input")
    if args.review_backend is None and choice.source == "companion":
        return "companion-opt-in"
    if choice.backend == "python":
        return choice.reason
    # The path supplies provenance only. Rust never reopens a classified input.
    text = path.read_text(encoding="utf-8")
    if len(text) > 0xFFFFFFFF or any(c in text for c in "\x1c\x1d\x1e\x1f"):
        return "input-profile"
    reviewer = cast(Reviewer, choice.require_native())
    result = reviewer.lint_input(str(path), text, list(targets))
    if result is None:
        return "includes"
    status, payload = result
    if (
        type(status) is not int
        or status not in (0, 1)
        or not isinstance(payload, bytes)
        or not payload.endswith(b"\n")
    ):
        raise RuntimeError("Invalid native review response")
    return status, payload
