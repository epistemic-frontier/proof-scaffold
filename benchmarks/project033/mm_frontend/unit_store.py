"""R23 Linux experiment. A single writer keeps a bounded set of sealed IR images."""

from __future__ import annotations

import mmap
import os
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
from threading import Lock

from . import Plan
from .unit import native
from .unit_image import Reader, Sessions

NAME = "skfd-033-unit"
PREFIX = 64


@dataclass(frozen=True)
class Handle:
    fd: int
    plan: str
    digest: str


@dataclass(frozen=True)
class Revision:
    serial: int
    handle: Handle
    reused: bool


def _create(plan: Plan, pin: str) -> Handle:
    import fcntl

    shared = import_module("benchmarks.project030.native.shared_worker")
    # Only a self-contained ordinary source can supply a monolith digest.
    source = (
        sha256(plan.contents[0]).digest()
        if len(plan.contents) == 1
        and not plan.edges
        and b"DEV_STUBBED" not in plan.contents[0]
        else bytes(32)
    )
    fd = os.memfd_create(NAME, os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
    try:
        with os.fdopen(os.dup(fd), "wb") as out:
            out.write(bytes.fromhex(pin))
            out.write(source)
            out.write(native(plan))
        fcntl.fcntl(fd, shared.ADD_SEALS, shared.SEALS)
        with mmap.mmap(fd, 0, access=mmap.ACCESS_READ) as buf:
            Reader(buf, PREFIX)
            digest = sha256(buf).hexdigest()
        return Handle(fd, pin, digest)
    except BaseException:
        os.close(fd)
        raise


class Store:
    """Fixed source profile, book/library, one kernel build, no persistent cache."""

    def __init__(self, capacity: int = 2) -> None:
        if capacity < 1:
            raise ValueError("invalid image capacity")
        self._capacity = capacity
        self._cache: OrderedDict[str, Handle] = OrderedDict()
        self._serial = 0
        self._closed = False
        self._lock = Lock()

    def publish(self, plan: Plan, *, expected: int) -> Revision:
        with self._lock:
            if self._closed or expected != self._serial:
                raise ValueError("closed or stale generation")
            pin = plan.identity()
            hit = pin in self._cache
            # Build and seal before changing the visible generation or evicting.
            if not hit:
                self._cache[pin] = _create(plan, pin)
            self._cache.move_to_end(pin)
            while len(self._cache) > self._capacity:
                _, retired = self._cache.popitem(last=False)
                os.close(retired.fd)
            self._serial += 1
            return Revision(self._serial, self._cache[pin], hit)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            while self._cache:
                os.close(self._cache.popitem()[1].fd)


@dataclass(frozen=True)
class View:
    reader: Reader
    artifact: str

    def sessions(self, verified_sha256: str) -> Sessions:
        return Sessions(self.reader, self.artifact, verified_sha256=verified_sha256)


@contextmanager
def attach(handle: Handle) -> Iterator[View]:
    import fcntl

    shared = import_module("benchmarks.project030.native.shared_worker")
    # The host must pass the expected identity out of band. A reused descriptor
    # number alone never authorizes a different revision.
    with os.fdopen(os.dup(handle.fd), "rb") as copy:
        if fcntl.fcntl(copy.fileno(), shared.GET_SEALS) & shared.SEALS != shared.SEALS:
            raise ValueError("unsealed unit image")
        with mmap.mmap(copy.fileno(), 0, access=mmap.ACCESS_READ) as buf:
            if (
                sha256(buf).hexdigest() != handle.digest
                or buf[:32].hex() != handle.plan
            ):
                raise ValueError("unit image binding mismatch")
            raw = buf[32:PREFIX]
            reader = Reader(buf, PREFIX)
            reader._artifact = raw.hex() if raw != bytes(32) else ""
            yield View(reader, reader._artifact)
