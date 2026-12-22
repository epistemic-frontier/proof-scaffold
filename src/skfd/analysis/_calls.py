"""Optional request-local batch decoder for already resolved, uncached calls."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from .snapshot import CallRow

Input = tuple[list[str | None], list[str] | None]
Decoder = Callable[[list[Input]], list[CallRow]]
_selected: ContextVar[Decoder | None] = ContextVar(
    "resolved_call_decoder", default=None
)


@dataclass
class DecodeError(Exception):
    index: int
    reason: str


@contextmanager
def call_backend(decode: Decoder | None) -> Iterator[None]:
    token = _selected.set(decode)
    try:
        yield
    finally:
        _selected.reset(token)


class Batch:
    """Keep error precedence in statement order. Never publish partial batches."""

    def __init__(self, decode: Decoder) -> None:
        self.decode = decode
        self.labels: list[str] = []
        self.items: list[Input] = []
        self.size = 0

    @classmethod
    def current(cls) -> Batch | None:
        decode = _selected.get()
        return cls(decode) if decode is not None else None

    def append(
        self, label: str, slots: list[str | None], code: list[str] | None
    ) -> bool:
        self.labels.append(label)
        self.items.append((slots, code))
        self.size += len(slots) + sum(map(len, code or ()))
        return len(self.items) >= 128 or self.size >= 32768

    def flush(self, out: dict[str, CallRow]) -> str | None:
        if not self.items:
            return None
        try:
            rows = self.decode(self.items)
            if len(rows) != len(self.items):
                raise RuntimeError("incomplete proof batch")
            out.update(zip(self.labels, rows, strict=True))
        except DecodeError as error:
            return f"{self.labels[error.index]}: {error.reason}"
        finally:
            self.items.clear()
            self.labels.clear()
            self.size = 0
        return None
