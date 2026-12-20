"""An explicit read-only allowlist, schema and validation shared by HTTP and stdio."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Literal, get_args, get_origin, get_type_hints, Any

from skfd.verifier import mmverify
from .proofs import PROOF_NAMES, ProofQueries

from .query import Index, Result

INDEX_NAMES = (
    "index_info",
    "search",
    "assertion",
    "proof_neighbors",
    "mm_context",
    "concepts",
    "concept_path",
    "theory_candidates",
    "witness",
    "witness_scopes",
)
NAMES = INDEX_NAMES + PROOF_NAMES
CHOICES = {
    "direction": ["depends_on", "used_by"],
    "mode": ["label", "statement", "wiki"],
}
BOUNDS = {
    "max_sites": (0, 8),
    "max_helpers": (0, 4096),
    "radius": (0, 50),
    "limit": (1, 50),
    "offset": (0, 2**31 - 1),
    "premise_cost": (0, 10**6),
    "case_limit": (1, 100000),
    "budget": (1, 2000),
    "depth": (2, 12),
    "minimum": (1, 10000),
    "max_premise_uses": (0, 10**6),
}
LENGTHS = {
    "spec": 16384,
    "task": 65536,
    "approved_axioms": 131072,
    "expected_exports": 131072,
    "responses": 65536,
    "also_prove": 2048,
}
ARRAY_LIMITS = {
    "sources": 12,
    "pin": 12,
    "rpn": 65536,
    "sketch": 65536,
    "only": 4096,
    "protect": 4096,
    "lock": 4096,
    "labels": 256,
    "rules": 256,
    "work": 256,
    "heights": 256,
}
TYPES = {str: "string", int: "integer", bool: "boolean"}


def _property(name: str, typ: Any) -> Result:
    if type(None) in get_args(typ):
        typ = next(t for t in get_args(typ) if t is not type(None))
    if get_origin(typ) is Literal:
        return dict(type="string", enum=list(get_args(typ)), maxLength=512)
    if get_origin(typ) is list:
        item = get_args(typ)[0]
        return dict(
            type="array",
            items=(
                dict(type="integer", minimum=0, maximum=2**53 - 1)
                if item is int
                else dict(type="string", maxLength=LENGTHS.get(name, 512))
            ),
            maxItems=ARRAY_LIMITS.get(name, 32),
        )
    field: Result = {"type": TYPES[typ]}
    if name in CHOICES:
        field["enum"] = CHOICES[name]
    if typ is int:
        lo, hi = BOUNDS[name]
        field.update(minimum=lo, maximum=hi)
    if typ is str:
        field["maxLength"] = LENGTHS.get(name, 512)
    return field


def _valid(value: object, field: dict[str, Any]) -> bool:
    if field["type"] == "array":
        return (
            isinstance(value, list)
            and len(value) <= field["maxItems"]
            and all(_valid(v, field["items"]) for v in value)
        )
    if field["type"] == "integer":
        return type(value) is int and field["minimum"] <= value <= field["maximum"]
    if field["type"] == "boolean":
        return type(value) is bool
    return (
        isinstance(value, str)
        and len(value) <= field["maxLength"]
        and ("enum" not in field or value in field["enum"])
    )


class Tools:
    def __init__(self, index: Index) -> None:
        self.index = index
        self.proofs = ProofQueries(index)
        self.handlers: dict[str, Callable[..., Result]] = {
            n: getattr(index if n in INDEX_NAMES else self.proofs, n) for n in NAMES
        }
        self.schemas: dict[str, dict[str, Result]] = {}
        self.tools: list[Result] = []
        for n, fn in self.handlers.items():
            params = inspect.signature(fn).parameters
            hints = get_type_hints(fn)
            fields = {k: _property(k, hints[k]) for k in params}
            self.schemas[n] = fields
            required = []
            if n in PROOF_NAMES:
                fields["snapshot"] = dict(
                    type="string",
                    maxLength=64,
                    description="Use index_info.snapshot from this session.",
                )
                required.append("snapshot")
            for k, p in params.items():
                if p.default is inspect.Parameter.empty:
                    required.append(k)
                elif p.default is not None:
                    fields[k]["default"] = p.default
            self.tools.append(
                dict(
                    name=n,
                    description=fn.__doc__,
                    annotations=dict(
                        readOnlyHint=True,
                        destructiveHint=False,
                        idempotentHint=True,
                        openWorldHint=False,
                    ),
                    inputSchema=dict(
                        type="object",
                        properties=fields,
                        required=required,
                        additionalProperties=False,
                    ),
                    outputSchema=dict(
                        type="object",
                        properties={"snapshot": {"type": "string"}},
                        required=["snapshot"],
                        additionalProperties=True,
                    ),
                )
            )

    def call(self, name: str, args: Result, *, http: bool = False) -> Result:
        if name not in self.handlers or (http and name not in INDEX_NAMES):
            raise ValueError("Unknown tool")
        fn = self.handlers[name]
        values: Result = {}
        for k, v in args.items():
            if k not in self.schemas[name]:
                raise ValueError(f"Unknown argument: {k}")
            typ = self.schemas[name][k]["type"]
            if http and isinstance(v, str):
                if typ == "integer":
                    v = int(v)
                elif typ == "boolean" and v in ("true", "false"):
                    v = v == "true"
            if not _valid(v, self.schemas[name][k]):
                raise ValueError(f"Invalid {k}")
            values[k] = v
        snapshot = self.index.meta["snapshot"]
        if name in PROOF_NAMES and values.pop("snapshot", None) != snapshot:
            raise ValueError("Expected current snapshot from index_info")
        try:
            inspect.signature(fn).bind(**values)
        except TypeError as exc:
            raise ValueError(str(exc)) from exc
        with self.index.lock:
            if name in INDEX_NAMES:
                return {"snapshot": snapshot, **fn(**values)}
            saved = mmverify.verbosity
            try:
                mmverify.verbosity = 0
                report = self.proofs.bound_report(fn(**values))
                return {
                    **report,
                    "snapshot": snapshot,
                    "source_sha256": self.proofs.digest,
                }
            except (
                mmverify.MMError,
                KeyError,
                IndexError,
                OverflowError,
                RecursionError,
                TypeError,
            ) as exc:
                raise ValueError(f"Rejected {name} request: {exc}") from exc
            finally:
                mmverify.verbosity = saved
