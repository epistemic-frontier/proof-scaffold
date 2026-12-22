"""Label operations on the Metamath proof stream, shared by source and LIR."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import TypeVar

from skfd.verifier.mmverify import compressed_indices

Label = TypeVar("Label")


def named_steps(slots: Sequence[Label | None], code: Sequence[str]) -> Iterator[Label]:
    """Slots include mandatory hypotheses in declaration order before the table.

    A saved-result recall reuses the original computation. It adds no named call.
    Pass None in slots whose indices must count but whose labels are unwanted.
    """
    size = len(slots)
    for index in compressed_indices(code, size):
        if index is not None and index < size:
            label = slots[index]
            if label is not None:
                yield label
