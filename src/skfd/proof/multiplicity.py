"""Count uses of shared derivations in one verified theorem's logical expansion."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection

from ._extraction import Collector
from .cost import CostIndex


def trace(
    data: bytes,
    root: str,
    *,
    labels: Collection[str] | None = None,
    limit: int = 20,
    single_reference: bool = False,
    sha256: str | None = None,
) -> dict[str, object]:
    """Count every marked proof body each time its result is used.

    The body work of a parent includes its descendants. These rows describe
    overlapping contributions, never an additive estimate of possible savings.
    """
    if limit <= 0 or isinstance(labels, str):
        raise ValueError("expected positive limit and a collection of labels")
    if labels is not None and single_reference:
        raise ValueError("single_reference conflicts with explicit labels")
    reader = Collector((), root=root, track_references=True)
    db = CostIndex._checked(data, sha256, reader)
    counts = reader.expanded_calls()
    stored: Counter[str] = Counter()
    for k in counts:
        if k in reader.references:
            stored.update(reader.references[k])
    entries = db.entries
    if labels is None:

        def repeated(k: str) -> int:
            return (counts[k] - 1) * entries[k].cost.profile.work

        options = (
            k
            for k, n in counts.items()
            if n > 1
            and entries[k].proof_hash
            and (not single_reference or stored[k] == 1)
        )
        selected = sorted(options, key=lambda k: (-repeated(k), k))[:limit]
    else:
        selected = list(dict.fromkeys(labels))
        for k in selected:
            if k not in entries or entries[k].contract.conclusion[0] != "|-":
                raise ValueError(f"expected a logical assertion: {k}")

    parents: dict[str, list[dict[str, int | str]]] = {k: [] for k in selected}
    for caller, children in reader.routes.items():
        if not (n := counts.get(caller)):
            continue
        for k, uses in children.items():
            if k in parents:
                parents[k].append(
                    {
                        "caller": caller,
                        "caller_count": n,
                        "uses_per_body": uses,
                        "contribution": n * uses,
                    }
                )
    rows = []
    for k in selected:
        n = counts.get(k, 0)
        e = entries[k]
        rows.append(
            {
                "label": k,
                "stored_calls": stored[k],
                "expanded_calls": n,
                "via": parents[k],
                "slots": e.slots,
                "uses": e.cost.profile.uses,
                "intrinsic_work": e.cost.profile.work,
                "repeated_body_work": max(0, n - 1) * e.cost.profile.work,
            }
        )
    return {
        "sha256": db.sha256,
        "target": root,
        "single_reference": single_reference,
        "rows": rows,
        "expanded_work": entries[root].cost.profile.work,
        "height": entries[root].cost.profile.height(),
        "reachable_logical_labels": len(counts),
    }
