"""Compare proof locator bucket widths on both complete inputs for #5436."""

from __future__ import annotations

import argparse
import io
import json
import struct
import zlib
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from static_probe import _AFTER, _BEFORE

from skfd.analysis.blocks import _pieces
from skfd.interop.mm import stream_statements


def proofs(entry: Path, chunk: bytes) -> list[bytes]:
    assert chunk
    with io.StringIO(chunk.decode(), newline=None) as stream:
        return [
            sha256((label + "\n" + " ".join(body)).encode()).digest()
            for _, _, label, op, body in stream_statements(entry, stream)
            if op == "$p"
        ]


def widths(before: Path, after: Path) -> None:
    assert sha256(before.read_bytes()).hexdigest() == _BEFORE
    assert sha256(after.read_bytes()).hexdigest() == _AFTER
    original: list[bytes] = []
    changed: list[bytes] = []
    blocks: set[bytes] = set()
    with before.open("rb") as stream:
        for raw in _pieces(stream):
            original.extend(proofs(before, raw))
            blocks.add(sha256(raw).digest())
    with after.open("rb") as stream:
        for raw in _pieces(stream):
            if sha256(raw).digest() not in blocks:
                changed.extend(proofs(after, raw))
    assert len(original) == 47673 and len(changed) == 925
    assert len(set(changed) - set(original)) == 4
    segment = sha256(b"skfd.static.segment.1\0" + b"".join(original)).digest()
    for bits in (8, 10, 12, 14, 16):
        buckets: dict[int, bytearray] = defaultdict(bytearray)
        for i, digest in enumerate(original):
            prefix = int.from_bytes(digest[:2], "big") >> (16 - bits)
            buckets[prefix].extend(struct.pack("<32s32sH", digest, segment, i))
        wanted = {int.from_bytes(d[:2], "big") >> (16 - bits) for d in changed}
        sizes = {k: 32 + len(zlib.compress(v, level=1)) for k, v in buckets.items()}
        print(
            json.dumps(
                dict(
                    bits=bits,
                    records=len(buckets),
                    value_bytes=sum(sizes.values()),
                    requested=len(wanted),
                    read_bytes=sum(sizes.get(k, 0) for k in wanted),
                    entries_decoded=sum(len(buckets.get(k, b"")) // 66 for k in wanted),
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    widths(args.before, args.after)
