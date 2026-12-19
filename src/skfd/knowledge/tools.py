"""An explicit read-only allowlist, schema and validation shared by HTTP and stdio."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import get_type_hints

from .query import Index, Result

NAMES = (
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
CHOICES = {
    "direction": ["depends_on", "used_by"],
    "mode": ["label", "statement", "wiki"],
}
BOUNDS = {"radius": (0, 50), "limit": (1, 50), "offset": (0, 2**31 - 1)}
TYPES: dict[object, str] = {
    str: "string",
    int: "integer",
    bool: "boolean",
    list[str] | None: "array",
}


def _property(name: str, typ: object) -> Result:
    field: Result = {"type": TYPES[typ]}
    if name in CHOICES:
        field["enum"] = CHOICES[name]
    if name in BOUNDS:
        lo, hi = BOUNDS[name]
        field.update(minimum=lo, maximum=hi)
    if field["type"] == "string":
        field["maxLength"] = 16384 if name == "spec" else 512
    if name == "exclude":
        field.update(items=dict(type="string", maxLength=512), maxItems=32)
    return field


class Tools:
    def __init__(self, index: Index) -> None:
        self.index = index
        self.handlers: dict[str, Callable[..., Result]] = {
            n: getattr(index, n) for n in NAMES
        }
        self.schemas: dict[str, dict[str, Result]] = {}
        self.tools: list[Result] = []
        for n, fn in self.handlers.items():
            params = inspect.signature(fn).parameters
            hints = get_type_hints(fn)
            fields = {k: _property(k, hints[k]) for k in params}
            self.schemas[n] = fields
            required = []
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
        if name not in self.handlers:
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
            if typ == "integer":
                low, high = BOUNDS[k]
                if type(v) is not int or not low <= v <= high:
                    raise ValueError(f"{k} must be in {low}..{high}")
            elif typ == "boolean":
                if not isinstance(v, bool):
                    raise ValueError(f"{k} must be a boolean")
            elif typ == "array":
                if (
                    not isinstance(v, list)
                    or len(v) > 32
                    or not all(isinstance(x, str) and len(x) <= 512 for x in v)
                ):
                    raise ValueError("exclude expects at most 32 labels")
            elif (
                not isinstance(v, str)
                or len(v) > (16384 if k == "spec" else 512)
                or (k in CHOICES and v not in CHOICES[k])
            ):
                raise ValueError(f"Invalid {k}")
            values[k] = v
        try:
            inspect.signature(fn).bind(**values)
        except TypeError as exc:
            raise ValueError(str(exc)) from exc
        with self.index.lock:
            return {"snapshot": self.index.meta["snapshot"], **fn(**values)}
