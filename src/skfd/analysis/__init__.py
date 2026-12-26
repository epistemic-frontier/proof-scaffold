"""Public read-only analysis protocol and the native source implementation."""

from __future__ import annotations

from .cache import AnalysisCache
from .facts import (
    Declaration,
    Demand,
    Distinct,
    Fact,
    Origin,
    Queries,
    References,
    Site,
    Unavailable,
    Words,
    callers_for,
)
from .snapshot import Snapshot
from .source import analyze

__all__ = [
    "AnalysisCache",
    "Declaration",
    "Demand",
    "Distinct",
    "Fact",
    "Origin",
    "Queries",
    "References",
    "Site",
    "Snapshot",
    "Unavailable",
    "Words",
    "analyze",
    "callers_for",
]
