"""Proof-cost commands with optional exclusive extraction output. Emit one JSON object on stdout."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .witness import Witness


def _witness(args: argparse.Namespace) -> Witness | None:
    path = getattr(args, "witness", None)
    return Witness.read(path.read_bytes()) if path is not None else None


def _inspect(args: argparse.Namespace) -> int:
    # A standalone analysis, with no claim of matching a verified snapshot.
    w = Witness.read(args.spec.read_bytes())
    print(json.dumps({**w.describe(), "snapshot_checked": False}, sort_keys=True))
    return 0


def register(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="action", required=True)
    inspect = sub.add_parser(
        "witness", help="Inspect common fixed points and failed witness lifts"
    )
    inspect.add_argument("spec", type=Path)
    inspect.set_defaults(func=_inspect)
    dual = sub.add_parser(
        "dual",
        help="Compile supported witness obstructions and verify strictly cheaper edits",
    )
    dual.add_argument("database", type=Path)
    dual.add_argument("--sha256")
    dual.add_argument(
        "--output", type=Path, help="New monolith containing accepted edits only"
    )
    dual.add_argument("--study", type=Path, help="Separate append-only study proofs")
    dual.add_argument(
        "--lift-rules",
        action="store_true",
        help="Reconstruct proofs by exact rule instantiation, allowing safe rescheduling of isolated blocks",
    )
    dual.set_defaults(func=_dual)
    lifted = sub.add_parser(
        "lift-study",
        help="Compile the two chart identities and invariant obstructions on a verified database",
    )
    lifted.add_argument("database", type=Path)
    lifted.add_argument("--sha256")
    lifted.add_argument("--output", type=Path, help="Separate append-only lift study")
    lifted.set_defaults(func=_lift_study)
    sync = sub.add_parser(
        "sync-study", help="Verify paired reindexing, transport and a sign obstruction"
    )
    sync.add_argument("database", type=Path)
    sync.add_argument("--sha256")
    sync.add_argument("--output", type=Path, help="Separate ordinary-RPN study")
    sync.set_defaults(func=_sync_study)
    rig = sub.add_parser(
        "rigidity-study",
        help="Compile conditional uniqueness rules and separately test disk observations",
    )
    rig.add_argument("database", type=Path)
    rig.add_argument("--output", type=Path, help="Separate ordinary-RPN study")
    rig.add_argument("--sha256")
    rig.add_argument("--endpoint", default="rmfinal")
    rig.add_argument("--center", default="0")
    rig.add_argument("--radius", default="1/4")
    rig.add_argument("--point", default="1/8")
    rig.add_argument(
        "--slack", nargs="+", default=["1/4", "1/16", "1/256", "1/65536", "0"]
    )
    rig.add_argument("--jets", type=int, default=2)
    rig.add_argument("--window", default="1/2")
    rig.add_argument("--resolution", default="1/100")
    rig.set_defaults(func=_rigidity_study)
    observer = sub.add_parser(
        "observer-cover", help="Select actions and independent guards on a finite model"
    )
    observer.add_argument("spec", type=Path)
    observer.set_defaults(func=_observer_cover)
    charts = sub.add_parser(
        "observer-study",
        help="Compile and verify conditional comparisons of continuous lifts in two closed charts",
    )
    charts.add_argument("database", type=Path)
    charts.add_argument("--sha256")
    charts.add_argument(
        "--output", type=Path, help="New file for the three append-only study proofs"
    )
    charts.set_defaults(func=_observer_study)
    reverse = sub.add_parser(
        "reverse-study",
        help="Infer and verify branch, interval and nonzero multiplier transports",
    )
    reverse.add_argument("database", type=Path)
    reverse.add_argument("--sha256")
    reverse.add_argument(
        "--output", type=Path, help="New file for ordinary-RPN study proofs"
    )
    reverse.add_argument(
        "--premises",
        action="store_true",
        help="Infer premise transports and verify reconstructed rules and fiber certificates",
    )
    reverse.set_defaults(func=_reverse_study)
    coherent = sub.add_parser(
        "coherent-study",
        help="Jointly select finite Boolean lifts and price a verified proof DAG",
    )
    coherent.add_argument("database", type=Path)
    coherent.add_argument(
        "--source", nargs="+", required=True, help="Proved Boolean inference rules"
    )
    coherent.add_argument("--sha256")
    coherent.add_argument(
        "--premise-cost",
        type=int,
        default=0,
        help="Extra price per original premise in each reconstructed support",
    )
    coherent.add_argument(
        "--mode", choices=["coordinates", "admissible", "action"], default="coordinates"
    )
    coherent.add_argument(
        "--encoding", choices=["rules", "polynomial", "factored"], default="rules"
    )
    coherent.add_argument(
        "--sharing",
        choices=["dag", "inline", "separate", "local-then-share"],
        default="dag",
    )
    coherent.add_argument(
        "--also-prove",
        action="append",
        default=[],
        help="Additional WFF, without turnstile, to prove and price in this graph",
    )
    coherent.add_argument(
        "--certificate",
        action="store_true",
        help="Include finite pricing and lift tables",
    )
    coherent.add_argument("--output", type=Path, help="New append-only study file")
    coherent.set_defaults(func=_coherent_study)
    design = sub.add_parser(
        "design-study",
        help="Optimize witness lifts, formulas, minimal supports and shared lemmas",
    )
    design.add_argument("database", type=Path)
    design.add_argument(
        "--source", nargs="+", required=True, help="Proved Boolean inference rules"
    )
    design.add_argument("--sha256")
    design.add_argument(
        "--premise-cost",
        type=int,
        default=0,
        help="Extra price per original premise in each reconstructed support",
    )
    design.add_argument("--forms", choices=["fixed", "all"], default="all")
    design.add_argument("--supports", choices=["first", "all"], default="all")
    design.add_argument(
        "--cuts", choices=["roots", "nested", "patterns"], default="nested"
    )
    design.add_argument(
        "--case-limit",
        type=int,
        default=3000,
        help="Drop indivisible case proofs above this bound only when a cheaper incumbent exists",
    )
    design.add_argument(
        "--pin",
        action="append",
        default=[],
        help="Freeze one coordinate lift by source=ordinal",
    )
    design.add_argument(
        "--action",
        action="store_true",
        help="Also include actions without ambient invariant coordinates",
    )
    design.add_argument(
        "--also-prove",
        action="append",
        default=[],
        help="Additional WFF, without turnstile, to prove and price in this graph",
    )
    design.add_argument(
        "--certificate",
        action="store_true",
        help="Include finite pricing and lift tables",
    )
    design.add_argument("--output", type=Path, help="New append-only study file")
    design.set_defaults(func=_design_study)
    scope = sub.add_parser(
        "scope",
        help="Infer interval bindings, shared selectors, bracket charts, observer covers and composition candidates",
    )
    scope.add_argument("database", type=Path)
    scope.add_argument("--sha256")
    scope.add_argument(
        "--mesh", type=int, default=100, help="endpoint grid denominator (1..100)"
    )
    scope.set_defaults(func=_scope)
    opt = sub.add_parser(
        "optimize",
        help="Discover typed witness alternatives and price shared cuts in ordinary project proofs",
    )
    opt.add_argument("database", type=Path)
    edits = opt.add_mutually_exclusive_group(required=True)
    edits.add_argument("--only", nargs="+", help="explicit project proofs")
    edits.add_argument("--prefix", help="project proof label prefix")
    opt.add_argument("--endpoint", help="report live project cost from this endpoint")
    opt.add_argument(
        "--protect",
        nargs="+",
        default=[],
        help="freeze proofs and their dependency closures",
    )
    opt.add_argument(
        "--lock",
        nargs="+",
        default=[],
        help="preserve these project proof bodies without freezing their dependencies",
    )
    opt.add_argument("--sha256")
    opt.add_argument("--sharing", choices=("none", "logic", "all"), default="logic")
    opt.add_argument(
        "--guard",
        choices=("uniform", "storage"),
        default="uniform",
        help="storage permits reported profile regressions",
    )
    opt.add_argument(
        "--max-sites",
        type=int,
        default=4,
        help="number of callers with alternative coordinates (0..8)",
    )
    opt.add_argument(
        "--max-helpers",
        type=int,
        default=50,
        help="cap on fresh helper proofs (0..4096)",
    )
    opt.add_argument("--helper-prefix", default="skopt")
    opt.add_argument(
        "--output", type=Path, help="write the verified candidate to a fresh file"
    )
    opt.set_defaults(func=_optimize)

    x = sub.add_parser(
        "extract", help="Mine repeated open proofs and check a candidate monolith"
    )
    x.add_argument("database", type=Path)
    x.add_argument("--sha256", help="pin the input monolith")
    x.add_argument("--only", nargs="+", help="allow edits only to these proofs")
    x.add_argument(
        "--protect",
        nargs="+",
        default=[],
        help="freeze these proofs and their prerequisites",
    )
    x.add_argument(
        "--depth", type=int, default=4, help="maximum logical fragment depth (2..12)"
    )
    x.add_argument(
        "--minimum",
        type=int,
        default=None,
        help="minimum benefiting proofs (3, 2 for scopes, 1 for factor cuts)",
    )
    x.add_argument("--limit", type=int, default=3, help="maximum number of new lemmas")
    x.add_argument(
        "--budget", type=int, default=200, help="maximum number of patterns to price"
    )
    x.add_argument(
        "--shrink-bytes",
        action="store_true",
        help="also require actual byte savings per lemma",
    )
    x.add_argument(
        "--knife", type=Path, help="also verify with this metamath-knife executable"
    )
    x.add_argument(
        "--output", type=Path, help="write verified candidate to a new file only"
    )
    x.add_argument(
        "--endpoint",
        help="weight logical calls from this theorem and restrict to its used proofs",
    )
    x.add_argument(
        "--priority",
        choices=("operations", "multiplicity"),
        default="operations",
        help="prefer storage savings or expose frequently duplicated inputs",
    )
    x.add_argument(
        "--max-premise-uses",
        type=int,
        help="reject helpers exceeding this per-slot bound",
    )
    x.add_argument(
        "--witness", type=Path, help="pin a witness tower and its caller scope"
    )
    x.add_argument(
        "--align-roots",
        action="store_true",
        help="also try variable-depth root patterns without a tower",
    )
    x.add_argument(
        "--infer-scopes",
        action="store_true",
        help="discover callers and shared weights from local definitions, without a witness file",
    )
    x.add_argument(
        "--orbit-lemmas",
        action="store_true",
        help="infer scopes and mine action-related rules, including exact axis pairs within a single proof at minimum 2",
    )
    x.add_argument(
        "--lift-lemmas",
        action="store_true",
        help="Include nearby prerequisites of reconstructed charts in orbit extraction",
    )
    x.add_argument(
        "--normal-lemmas",
        metavar="PREFIX",
        help="Use ordinary RPN for callers and helpers, preserve the variable vocabulary and prefix helper labels",
    )
    x.add_argument(
        "--observer-lemmas",
        action="store_true",
        help="Mine repeated context in and next to typed observer-cover interfaces",
    )
    x.add_argument(
        "--rigidity-lemmas",
        choices=("guided", "all"),
        help="Mine repeated context around certified rigidity rules, or in all eligible callers as a control (requires --endpoint)",
    )
    x.add_argument(
        "--sync-lemmas",
        choices=("focused", "combined", "factor"),
        help="Focus on joint selectors, supplement global mining, or abstract a factorization and left inverse within a single proof",
    )
    x.set_defaults(func=_extract)

    t = sub.add_parser(
        "trace", help="Count proof bodies used in the logical expansion of a target"
    )
    t.add_argument("database", type=Path)
    t.add_argument("target")
    t.add_argument("--sha256")
    filters = t.add_mutually_exclusive_group()
    filters.add_argument(
        "--single-reference",
        action="store_true",
        help="show repeated proof bodies with one stored call across reachable bodies",
    )
    filters.add_argument(
        "--labels", nargs="+", help="trace named assertions, including unused ones"
    )
    t.add_argument(
        "--limit",
        type=int,
        default=20,
        help="number of repeated bodies when labels are omitted",
    )
    t.set_defaults(func=_run)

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
        if verb in {"reuse", "advise", "rank"}:
            p.add_argument(
                "--witness", type=Path, help="filter rule choices by witness levels"
            )
        if verb in {"reuse", "diff", "advise"}:
            p.add_argument(
                "--nonincrease",
                action="store_true",
                help="require nonincreasing costs and axiom support against the sketch"
                if verb == "advise"
                else "permit lower uses and smaller axiom support under uniform cost checks",
            )
        if verb == "reuse":
            p.add_argument(
                "--rules", nargs="+", help="restrict the pool of reusable lemmas"
            )
        if verb in {"advise", "rank"}:
            pool = p.add_mutually_exclusive_group(required=True)
            pool.add_argument(
                "--rules", nargs="+", help="explicit earlier derived rules"
            )
            pool.add_argument(
                "--like",
                help="discover rules with the same ordered contract in the permitted prefix",
            )
            if verb == "advise":
                p.add_argument(
                    "--sketch", type=Path, help="plain normal proof labels only"
                )
            p.add_argument(
                "--objective",
                choices=("height", "work", "multiplicity"),
                default="height",
            )


def _emit(action: str, report: dict[str, object]) -> None:
    print(
        json.dumps(
            {"schema": "skfd.proof-cost.v1", "action": action, **report},
            sort_keys=True,
        )
    )


def _run(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify

    from .cost import CostIndex
    from .cost_advice import RuleFamily, advise, change, describe, impact, reuse_rule

    data = args.database.read_bytes()
    witness = _witness(args)
    exit_code = 0
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        if args.action == "trace":
            from .multiplicity import trace

            report = trace(
                data,
                args.target,
                labels=args.labels,
                single_reference=args.single_reference,
                limit=args.limit,
                sha256=args.sha256,
            )
            _emit(args.action, report)
            return 0
        index = CostIndex.read(data, sha256=args.sha256)
        if args.action in {"advise", "rank"}:
            family = (
                RuleFamily.discover(
                    index, args.like, before=getattr(args, "target", None)
                )
                if args.like
                else RuleFamily(index, tuple(args.rules))
            )
        if args.action == "diff":
            after = CostIndex.read(args.after.read_bytes())
            report = impact(index, after, protect=args.protect)
            report["policy"] = "nonincrease" if args.nonincrease else "strict"
            risks = report["regressions" if args.nonincrease else "uniform_risks"]
            if args.guard and (risks or after.operations > index.operations):
                exit_code = 2
        elif args.action == "rank":
            heights = tuple(args.heights) if args.heights is not None else None
            work = tuple(args.work) if args.work is not None else None
            order = family.rank(
                heights=heights, work=work, objective=args.objective, witness=witness
            )
            report = {
                "sha256": index.sha256,
                "objective": args.objective,
                "heights": heights,
                "work": work,
                "ranking": [
                    {
                        "rule": name,
                        "slots": index.entries[name].slots,
                        "uses": index.entries[name].cost.profile.uses,
                        "excess_uses": index.entries[name].cost.profile.excess_uses,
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
                report["policy"] = "nonincrease" if args.nonincrease else "strict"
                helper = reuse_rule(
                    index,
                    args.target,
                    allowed=args.rules,
                    nonincrease=args.nonincrease,
                    witness=witness,
                )
                report["helper"] = helper
                if helper is not None:
                    proposal = advise(
                        index, data, args.target, (helper,), witness=witness
                    )["selected"]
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
                    family.rules,
                    sketch=sketch,
                    witness=witness,
                    nonincrease=args.nonincrease,
                    heights=x,
                    work=y,
                    objective=args.objective,
                )
                report["objective"] = args.objective
                report["rules"] = family.rules
                report["nonincrease"] = args.nonincrease
                report["candidates"] = {
                    name: {
                        "rpn": c.rpn,
                        **describe(c.cost, x, y),
                        "vs_sketch": change(options["sketch"].cost, c.cost),
                    }
                    for name, c in options.items()
                }
        if witness is not None:
            witness.check(index.sha256)
            pool = (
                family.rules
                if args.action in ("rank", "advise")
                else (args.rules or ())
            )
            report["witness"] = {**witness.describe(pool), "snapshot_checked": True}
            if args.action == "advise" and not options:
                report["candidates"] = {"selected": None}
    finally:
        mmverify.verbosity = saved
    _emit(args.action, report)
    return exit_code


def _scope(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .cost import CostIndex
    from .scopes import from_index

    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        idx = CostIndex.read(args.database.read_bytes(), sha256=args.sha256)
        print(json.dumps(from_index(idx, args.mesh).describe(), sort_keys=True))
    finally:
        mmverify.verbosity = saved
    return 0


def _optimize(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .optimize import optimize

    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        result = optimize(
            args.database.read_bytes(),
            sha256=args.sha256,
            only=args.only,
            prefix=args.prefix,
            endpoint=args.endpoint,
            protect=args.protect,
            lock=args.lock,
            sharing=args.sharing,
            max_sites=args.max_sites,
            max_helpers=args.max_helpers,
            guard=args.guard,
            helper_prefix=args.helper_prefix,
        )
    finally:
        mmverify.verbosity = saved
    if args.output is not None:
        with args.output.open("xb") as f:
            f.write(result.data)
    print(json.dumps(result.report, sort_keys=True))
    return 0


def _extract(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify

    from .extract import default_minimum, extract

    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        result = extract(
            args.database.read_bytes(),
            sha256=args.sha256,
            only=args.only,
            protect=args.protect,
            depth=args.depth,
            minimum=args.minimum
            if args.minimum is not None
            else default_minimum(
                args.infer_scopes,
                args.orbit_lemmas,
                args.lift_lemmas,
                args.sync_lemmas,
                args.rigidity_lemmas,
                args.observer_lemmas,
            ),
            infer_scopes=args.infer_scopes,
            orbit_lemmas=args.orbit_lemmas,
            lift_lemmas=args.lift_lemmas,
            normal_lemmas=args.normal_lemmas,
            sync_lemmas=args.sync_lemmas,
            rigidity_lemmas=args.rigidity_lemmas,
            observer_lemmas=args.observer_lemmas,
            limit=args.limit,
            budget=args.budget,
            shrink_bytes=args.shrink_bytes,
            knife=args.knife,
            root=args.endpoint,
            priority=args.priority,
            max_premise_uses=args.max_premise_uses,
            witness=_witness(args),
            align=args.align_roots,
        )
    finally:
        mmverify.verbosity = saved
    if args.output is not None:
        with args.output.open("xb") as f:
            f.write(result.data)
    print(json.dumps(result.report, sort_keys=True))
    return 0


def _dual(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .dual import compile_duals

    paths = [p.resolve() for p in (args.output, args.study) if p]
    if len(set(paths)) != len(paths) or any(p.exists() for p in paths):
        raise ValueError("dual outputs must be distinct new files")
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        result = compile_duals(
            args.database.read_bytes(), sha256=args.sha256, lift_rules=args.lift_rules
        )
    finally:
        mmverify.verbosity = saved
    for path, data in ((args.output, result.data), (args.study, result.study)):
        if path is not None:
            with path.open("xb") as stream:
                stream.write(data)
    print(json.dumps(result.report, sort_keys=True))
    return 0


def _lift_study(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .lift_study import study

    if args.output and args.output.exists():
        raise ValueError("lift study output must be a new path")
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        report, unit = study(args.database.read_bytes(), sha256=args.sha256)
    finally:
        mmverify.verbosity = saved
    if args.output:
        with args.output.open("xb") as f:
            f.write(unit)
    print(json.dumps(report, sort_keys=True))
    return 0


def _sync_study(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .sync_study import study

    if args.output and args.output.exists():
        raise ValueError("synchrony study output must be a new path")
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        report, unit = study(args.database.read_bytes(), sha256=args.sha256)
    finally:
        mmverify.verbosity = saved
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(unit)
    print(json.dumps(report, sort_keys=True))
    return 0


def _rigidity_study(args: argparse.Namespace) -> int:
    from fractions import Fraction
    from skfd.verifier import mmverify
    from .rigidity_study import study, experiment

    if args.output and args.output.exists():
        raise ValueError("rigidity study output must be a new path")
    try:
        model = experiment(
            Fraction(args.radius),
            Fraction(args.point),
            tuple(map(Fraction, args.slack)),
            args.jets,
            Fraction(args.window),
            Fraction(args.resolution),
            Fraction(args.center),
        )
    except ZeroDivisionError as e:
        raise ValueError("zero denominator") from e
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        report, unit = study(
            args.database.read_bytes(), sha256=args.sha256, root=args.endpoint
        )
    finally:
        mmverify.verbosity = saved
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(unit)
    print(json.dumps(dict(report, model=model), sort_keys=True))
    return 0


def _observer_cover(args: argparse.Namespace) -> int:
    from .observer_input import inspect

    print(json.dumps(inspect(args.spec.read_bytes()), sort_keys=True))
    return 0


def _observer_study(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .observer_study import study

    if args.output and args.output.exists():
        raise ValueError("observer study requires a new path")
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        report, unit = study(args.database.read_bytes(), sha256=args.sha256)
    finally:
        mmverify.verbosity = saved
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(unit)
    print(json.dumps(report, sort_keys=True))
    return 0


def _reverse_study(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from . import premise_reversal, reverse_study

    study = premise_reversal.study if args.premises else reverse_study.study

    if args.output and args.output.exists():
        raise ValueError("reverse study requires a new path")
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        report, unit = study(args.database.read_bytes(), sha256=args.sha256)
    finally:
        mmverify.verbosity = saved
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(unit)
    print(json.dumps(report, sort_keys=True))
    return 0


def _coherent_study(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .coherent_study import study

    if args.output and args.output.exists():
        raise ValueError("coherent study requires a new path")
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        report, unit = study(
            args.database.read_bytes(),
            tuple(args.source),
            sha256=args.sha256,
            mode=args.mode,
            encoding=args.encoding,
            sharing=args.sharing,
            also_prove=tuple(args.also_prove),
            certificate=args.certificate,
            premise_cost=args.premise_cost,
        )
    finally:
        mmverify.verbosity = saved
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(unit)
    print(json.dumps(report, sort_keys=True))
    return 0


def _design_study(args: argparse.Namespace) -> int:
    from skfd.verifier import mmverify
    from .design_study import study

    if args.output and args.output.exists():
        raise ValueError("design study requires a new path")
    saved = mmverify.verbosity
    try:
        mmverify.verbosity = 0
        report, unit = study(
            args.database.read_bytes(),
            tuple(args.source),
            sha256=args.sha256,
            forms=args.forms,
            supports=args.supports,
            cuts=args.cuts,
            case_limit=args.case_limit,
            action=args.action,
            pin=tuple(args.pin),
            also_prove=tuple(args.also_prove),
            certificate=args.certificate,
            premise_cost=args.premise_cost,
        )
    finally:
        mmverify.verbosity = saved
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(unit)
    print(json.dumps(report, sort_keys=True))
    return 0
