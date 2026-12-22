"""Direct provider summaries. A cache entry contains no proof bodies or rules."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

from skfd.interop.store import Manifest
from skfd.proof.slice import Hypothesis

from .cache import AnalysisCache
from .facts import Origin, Site

_MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class Library:
    manifest: Manifest
    assertions: frozenset[str] = frozenset()
    ambient: tuple[Hypothesis, ...] = ()
    constants: frozenset[str] = frozenset()
    labels: Mapping[str, Origin] = field(default_factory=dict)
    symbols: Mapping[str, Origin] = field(default_factory=dict)
    first: Mapping[str, Site] = field(default_factory=dict)

    @property
    def comparable(self) -> bool:
        return self.manifest.language == "mm" and not self.manifest.dependencies


def _pack(lib: Library) -> bytes:
    def origins(table: Mapping[str, Origin]) -> list[tuple[str, str, str, int]]:
        return [(k, v.owner, v.site.path, v.site.line) for k, v in table.items()]

    return json.dumps(
        [
            sorted(lib.assertions),
            [(h.label, h.formula) for h in lib.ambient],
            sorted(lib.constants),
            origins(lib.labels),
            origins(lib.symbols),
            [(k, s.path, s.line, s.label) for k, s in lib.first.items()],
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()


def _unpack(manifest: Manifest, raw: bytes) -> Library:
    names, ambient, constants, labels, symbols, first = json.loads(raw)
    paths: dict[str, str] = {}

    def origins(rows: list[tuple[str, str, str, int]]) -> Mapping[str, Origin]:
        return MappingProxyType(
            {
                k: Origin(owner, Site(paths.setdefault(p, p), n, k))
                for k, owner, p, n in rows
            }
        )

    return Library(
        manifest,
        frozenset(names),
        tuple(Hypothesis("$f", label, tuple(body)) for label, body in ambient),
        frozenset(constants),
        origins(labels),
        origins(symbols),
        MappingProxyType(
            {k: Site(paths.setdefault(p, p), n, label) for k, p, n, label in first}
        ),
    )


class ProviderCache:
    """Replace one generation per installation and projection, atomically."""

    def __init__(
        self,
        cache: AnalysisCache,
        root: Path,
        manifest: Manifest,
        ownership: bool,
        compare: bool,
    ) -> None:
        self.stats = cache.stats
        self.manifest = manifest
        # The current path is observable in related sites. The manifest
        # entry and foundation flag live outside the payload digest.
        slot = json.dumps([str(root), ownership, compare]).encode()
        self.path = cache.directory / f"skfd-provider-v1-{sha256(slot).hexdigest()}.bin"
        self.key = sha256(
            slot
            + json.dumps(
                [
                    manifest.schema,
                    manifest.name,
                    manifest.entry,
                    manifest.sha256,
                    manifest.dependencies,
                    manifest.foundation,
                ]
            ).encode()
        ).digest()

    def load(self) -> Library | None:
        try:
            with self.path.open("rb") as stream:
                if stream.read(32) == self.key:
                    checksum = stream.read(32)
                    raw = stream.read(_MAX_BYTES + 1)
                    if len(raw) <= _MAX_BYTES and sha256(raw).digest() == checksum:
                        lib = _unpack(self.manifest, raw)
                        self.stats.provider_hits += 1
                        return lib
                    self.stats.errors += 1
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, RecursionError):
            self.stats.errors += 1
        self.stats.provider_misses += 1
        return None

    def save(self, lib: Library) -> None:
        try:
            raw = _pack(lib)
            if len(raw) > _MAX_BYTES:
                return
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
                name = Path(tmp.name)
                try:
                    tmp.write(self.key)
                    tmp.write(sha256(raw).digest())
                    tmp.write(raw)
                    tmp.close()
                    os.replace(name, self.path)
                finally:
                    name.unlink(missing_ok=True)
        except OSError:
            self.stats.errors += 1
