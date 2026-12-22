"""R22 Linux experiment. One sealed source image per frozen plan, no session state."""

from __future__ import annotations

import mmap
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
from struct import Struct

from . import Backend, Plan

MAGIC = b"SKFDSR22"
NAME = "skfd-033-source"
_HEADER = Struct("<8s32sQQQ")
_FILE = Struct("<QQ")
_ROW = Struct("<8I")


def _table(files: int) -> int:
    return (_HEADER.size + _FILE.size * files + 31) & ~31


@dataclass(frozen=True)
class Handle:
    fd: int
    digest: str
    plan: str


@contextmanager
def publish(engine: Backend, plan: Plan, statements: int) -> Iterator[Handle]:
    """Write the directory, fixed-width rows and physical sources in that order."""
    import fcntl

    shared = import_module("benchmarks.project030.native.shared_worker")
    identity = plan.identity()
    files = len(plan.contents)
    table = _table(files)
    source = table + statements * _ROW.size
    fd = os.memfd_create(NAME, os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
    try:
        with os.fdopen(os.dup(fd), "wb") as output:
            output.write(
                _HEADER.pack(MAGIC, bytes.fromhex(identity), files, statements, source)
            )
            offset = source
            for data in plan.contents:
                output.write(_FILE.pack(offset, len(data)))
                offset += len(data)
            output.write(bytes(table - output.tell()))
            output.write(plan.index(engine, statements))
            for data in plan.contents:
                output.write(data)
            if output.tell() != offset:
                raise ValueError("source image size mismatch")
        fcntl.fcntl(fd, shared.ADD_SEALS, shared.SEALS)
        with mmap.mmap(fd, 0, access=mmap.ACCESS_READ) as buf:
            digest = sha256(buf).hexdigest()
        yield Handle(fd, digest, identity)
    finally:
        os.close(fd)


@dataclass(frozen=True, slots=True)
class Statement:
    file: int
    start: int
    end: int
    line: int
    label_end: int
    opcode: int
    description_start: int
    description_end: int


class Reader:
    """Check the file directory at attach and validate each row on demand."""

    def __init__(self, buf: mmap.mmap, handle: Handle) -> None:
        if len(buf) < _HEADER.size or sha256(buf).hexdigest() != handle.digest:
            raise ValueError("source image digest mismatch")
        magic, plan, files, rows, source = _HEADER.unpack_from(buf)
        if magic != MAGIC or plan.hex() != handle.plan:
            raise ValueError("source plan binding mismatch")
        self._buf = buf
        self.files = int(files)
        self.count = int(rows)
        self._table = _table(self.files)
        if not files or self._table + rows * _ROW.size != source or source > len(buf):
            raise ValueError("invalid source table")
        cursor = source
        for file in range(self.files):
            start, size = self._file(file)
            if start != cursor or size >= 2**32 - 1:
                raise ValueError("invalid file directory")
            cursor += size
        if cursor != len(buf):
            raise ValueError("invalid source extent")

    def _file(self, file: int) -> tuple[int, int]:
        if not 0 <= file < self.files:
            raise ValueError("invalid file id")
        start, size = _FILE.unpack_from(self._buf, _HEADER.size + file * _FILE.size)
        return start, size

    def read(self, file: int, start: int = 0, end: int | None = None) -> bytes:
        offset, size = self._file(file)
        if end is None:
            end = size
        if not 0 <= start <= end <= size:
            raise ValueError("invalid source range")
        return self._buf[offset + start : offset + end]

    def row(self, index: int) -> Statement:
        if not 0 <= index < self.count:
            raise IndexError(index)
        s = Statement(*_ROW.unpack_from(self._buf, self._table + index * _ROW.size))
        _, size = self._file(s.file)
        if not (
            s.line
            and s.start <= s.opcode
            and s.opcode + 2 <= s.end <= size
            and (
                s.start < s.label_end <= s.opcode
                if s.label_end
                else s.start == s.opcode
            )
            and (
                s.description_start < s.description_end <= s.start
                if s.description_end
                else s.description_start == 0
            )
        ):
            raise ValueError("invalid statement span")
        return s


@contextmanager
def attach(handle: Handle, *, private: bool = False) -> Iterator[Reader]:
    import fcntl

    shared = import_module("benchmarks.project030.native.shared_worker")
    if fcntl.fcntl(handle.fd, shared.GET_SEALS) & shared.SEALS != shared.SEALS:
        raise ValueError("unsealed source image")
    access = mmap.ACCESS_COPY if private else mmap.ACCESS_READ
    with mmap.mmap(handle.fd, 0, access=access) as buf:
        reader = Reader(buf, handle)
        if private:
            # A physical copy on every page, with identical layout and bytes.
            for pos in range(0, len(buf), mmap.PAGESIZE):
                buf[pos] = buf[pos]
        yield reader
