"""Label operations on the Metamath proof stream, shared by source and LIR."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import TypeVar

from skfd.verifier.mmverify import compressed_indices

Label = TypeVar("Label")


def named_steps(slots: Sequence[Label], code: Sequence[str]) -> Iterator[Label]:
    """Slots include mandatory hypotheses in declaration order before the table.

    A saved-result recall reuses the original computation. It adds no named call.
    """
    for index in compressed_indices(code, len(slots)):
        if index is not None and index < len(slots):
            yield slots[index]
