"""Public read-only analysis protocol and the native source implementation."""

from __future__ import annotations

from .facts import (
    Declaration,
    Fact,
    Origin,
    Queries,
    References,
    Site,
    Unavailable,
    Words,
)
from .snapshot import Snapshot
from .source import analyze

__all__ = [
    "Declaration",
    "Fact",
    "Origin",
    "Queries",
    "References",
    "Site",
    "Snapshot",
    "Unavailable",
    "Words",
    "analyze",
]
