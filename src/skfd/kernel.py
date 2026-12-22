"""Versioned, request-local selection of the optional semantic kernel.

Only capability selection may choose a fallback. No policy in this module
catches operational errors, rule diagnostics or proof rejections.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import lru_cache, partial
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from types import ModuleType
from typing import Literal, cast

from skfd import __version__

Backend = Literal["auto", "python", "native"]
PROTOCOL = 1
SEMANTICS = 1
_EXPORTS = {
    "packed": ("PackedKernel",),
    "review": ("lint",),
    "resident": ("Resident",),
    "review-input": ("lint_input",),
    "frontend": ("frontend", "index_frontend", "project_frontend"),
    "units": ("native_unit", "lir_units"),
    "link": ("link_native", "link_units"),
    "calls": ("count_calls",),
    "edits": ("EditMachine",),
    "replay": ("check_native",),
}
FEATURES = frozenset(_EXPORTS)


class Unavailable(ValueError):
    """A strict request could not acquire its entire capability set."""


@dataclass(frozen=True)
class Selection:
    backend: Literal["python", "native"]
    reason: str
    features: frozenset[str] = frozenset()
    _module: ModuleType | None = field(default=None, repr=False, compare=False)

    @property
    def source(self) -> str:
        if self._module is None:
            return "python"
        return "bundled" if self._module.__name__.startswith("skfd.") else "companion"

    def require_native(self) -> ModuleType:
        if self._module is None:
            raise Unavailable(f"Native kernel unavailable ({self.reason})")
        return self._module


@lru_cache(maxsize=1)
def _probe() -> Selection:
    # Check package metadata before importing any binary. The loaded module
    # is pinned for this process. Upgrades and rollback use a new process.
    if find_spec("skfd.skfd_rpn_experiment") is not None:
        return _validate(
            import_module("skfd.skfd_rpn_experiment"), __version__, legacy=False
        )
    try:
        installed = version("proof-scaffold-native")
    except PackageNotFoundError:
        return Selection("python", "absent")
    if installed != __version__:
        return Selection("python", "distribution-version")
    return _validate(
        import_module("proof_scaffold_native.skfd_rpn_experiment"),
        installed,
        legacy=True,
    )


def _validate(m: ModuleType, installed: str, *, legacy: bool) -> Selection:
    info = getattr(m, "kernel_info", None)
    if info is None:
        # The released 0.3.0 pair predates the handshake. Keep exactly its
        # existing dispatch surface, never assume the new wire protocol.
        if (
            legacy
            and installed == "0.3.0"
            and all(
                callable(getattr(m, k, None))
                for k in ("PackedKernel", "lint", "Resident")
            )
        ):
            return Selection(
                "native", "legacy-0.3.0", frozenset({"packed", "review", "resident"}), m
            )
        return Selection("python", "no-handshake")
    raw = info() if callable(info) else None
    if not isinstance(raw, tuple) or len(raw) != 4:
        return Selection("python", "malformed")
    protocol, semantics, build, items = raw
    if (
        type(protocol) is not int
        or type(semantics) is not int
        or not isinstance(build, str)
        or not isinstance(items, list)
        or not all(isinstance(x, str) and x for x in items)
        or len(set(items)) != len(items)
    ):
        return Selection("python", "malformed")
    if build != installed:
        return Selection("python", "binary-version")
    if protocol != PROTOCOL:
        return Selection("python", "protocol")
    if semantics != SEMANTICS:
        return Selection("python", "semantics")
    available = FEATURES.intersection(items)
    if any(not callable(getattr(m, k, None)) for f in available for k in _EXPORTS[f]):
        return Selection("python", "incomplete")
    return Selection("native", "compatible", available, m)


def negotiate(*required: str, backend: Backend = "auto") -> Selection:
    """Select all required capabilities together, before reading any results."""
    if backend not in ("python", "auto", "native"):
        raise ValueError(f"Unknown backend {backend!r}")
    wanted = frozenset(required)
    if not wanted <= FEATURES:
        raise ValueError(f"Unknown kernel features {sorted(wanted-FEATURES)}")
    if backend == "python":
        return Selection("python", "requested")
    choice = _probe()
    if choice.backend == "native" and not wanted <= choice.features:
        choice = Selection(
            "python",
            "missing:" + ",".join(sorted(wanted - choice.features)),
            choice.features,
        )
    if backend == "native":
        choice.require_native()
    return choice


@contextmanager
def using_kernel(backend: Backend = "auto") -> Iterator[Selection]:
    """Choose the editable checker and uncached call decoder in this context.

    New attempts keep their selected implementation when checked or forked
    later. Existing sessions, graph ownership and policy checks are unchanged.
    """
    from skfd.analysis._calls import call_backend
    from skfd.proof._operations import Engine, OperationAttempt, decode
    from skfd.proof.session import Attempt, attempt_backend

    choice = negotiate("calls", "edits", backend=backend)
    if choice.backend == "python":
        with call_backend(None), attempt_backend(Attempt):
            yield choice
        return

    module = cast(Engine, choice.require_native())

    class BoundAttempt(OperationAttempt):
        @staticmethod
        def engine() -> Engine:
            return module

    with call_backend(partial(decode, module)), attempt_backend(BoundAttempt):
        yield choice
