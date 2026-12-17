"""Read-only proof-cost commands. Emit one JSON object on stdout."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def register(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="action", required=True)
    for verb in ("profile", "rank", "advise", "reuse", "diff"):
        p = sub.add_parser(verb)
        p.set_defaults(func=_run)
        p.add_argument("database", type=Path)
        p.add_argument("--sha256", help="pin the input monolith")
        if verb == "diff":
            p.add_argument("after", type=Path)
            p.add_argument(
                "--protect", nargs="+", default=[], help="freeze these derivations too"
            )
            p.add_argument(
                "--guard",
                action="store_true",
                help="exit 2 on uniform risks or increased total operations",
            )
        else:
            if verb != "rank":
                p.add_argument("target")
            p.add_argument("--heights", nargs="+", type=int)
            p.add_argument("--work", nargs="+", type=int)
        if verb == "reuse":
            p.add_argument(
                "--rules", nargs="+", help="restrict the pool of reusable lemmas"
            )
        if verb in {"advise", "rank"}:
            p.add_argument(
                "--rules", nargs="+", required=True, help="earlier derived rules"
            )
            if verb == "advise":
                p.add_argument(
                    "--sketch", type=Path, help="plain normal proof labels only"
                )
            p.add_argument("--objective", choices=("height", "work"), default="height")


def _run(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify

    from .cost import CostIndex
    from .cost_advice import RuleFamily, advise, change, describe, impact, reuse_rule

    data = args.database.read_bytes()
    exit_code = 0
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        index = CostIndex.read(data, sha256=args.sha256)
        if args.action == "diff":
            after = CostIndex.read(args.after.read_bytes())
            report = impact(index, after, protect=args.protect)
            if args.guard and (
                report["uniform_risks"] or after.operations > index.operations
            ):
                exit_code = 2
        elif args.action == "rank":
            family = RuleFamily(index, tuple(args.rules))
            heights = tuple(args.heights) if args.heights is not None else None
            work = tuple(args.work) if args.work is not None else None
            order = family.rank(heights=heights, work=work, objective=args.objective)
            report = {
                "sha256": index.sha256,
                "objective": args.objective,
                "heights": heights,
                "work": work,
                "ranking": [
                    {
                        "rule": name,
                        "slots": index.entries[name].slots,
                        "height": index.entries[name].cost.profile.height(heights),
                        "expanded_work": index.entries[name].cost.profile.expanded(
                            work
                        ),
                    }
                    for name in order
                ],
            }
        else:
            e = index.entries[args.target]
            x = tuple(args.heights) if args.heights is not None else (0,) * len(e.slots)
            y = tuple(args.work) if args.work is not None else (0,) * len(e.slots)
            report = {
                "sha256": index.sha256,
                "target": args.target,
                "slots": e.slots,
                "heights": x,
                "work": y,
                "contract": e.contract.anchors(args.target).contract_digest,
            }
            if args.action == "profile":
                report.update(describe(e.cost, x, y))
            elif args.action == "reuse":
                helper = reuse_rule(index, args.target, allowed=args.rules)
                report["helper"] = helper
                if helper is not None:
                    proposal = advise(index, data, args.target, (helper,))["selected"]
                    report["rpn"] = proposal.rpn
                    report.update(describe(proposal.cost, x, y))
                    report["vs_original"] = change(e.cost, proposal.cost)
            else:
                sketch = (
                    tuple(args.sketch.read_text(encoding="utf8").split())
                    if args.sketch
                    else None
                )
                options = advise(
                    index,
                    data,
                    args.target,
                    tuple(args.rules),
                    sketch=sketch,
                    heights=x,
                    work=y,
                    objective=args.objective,
                )
                report["objective"] = args.objective
                report["candidates"] = {
                    name: {
                        "rpn": c.rpn,
                        **describe(c.cost, x, y),
                        "vs_sketch": change(options["sketch"].cost, c.cost),
                    }
                    for name, c in options.items()
                }
    finally:
        mmverify.verbosity = saved
    print(
        json.dumps(
            {"schema": "skfd.proof-cost.v1", "action": args.action, **report},
            sort_keys=True,
        )
    )
    return exit_code
