"""CLI for project-aware lint and source formatting."""

from __future__ import annotations

import argparse
import difflib
import json
import sys
import tempfile
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import asdict, replace
from pathlib import Path

from skfd.analysis import AnalysisCache, ChangeLog
from skfd.analysis._calls import call_backend
from skfd.lint import DELTA_RULES, PREVIEW, RULES, Report
from skfd.lint.changes import CHANGE_RULES
from skfd.lint.changelog import LOG_RULES
from skfd.lint.model import Finding, Observation
from skfd.lint.promises import HISTORY, USAGE

from .project import read_project, validate_rule_id
from .review_patch import ReviewPatch, Version, materialize
from .store import Manifest, locate, validate_name
from .style import Analysis, Issue, format_mm, format_python, replace_source

_SKIP = {
    ".git",
    ".venv",
    ".skfd-packages",
    "build",
    "target",
    "dist",
    "__pycache__",
    "node_modules",
}


def _sources(folder: Path) -> list[Path]:
    src = folder / "src"
    base = src if src.is_dir() and not src.is_symlink() else folder
    return sorted(
        p
        for p in base.rglob("*")
        if p.suffix in {".mm", ".py"}
        and not any(n in _SKIP or n.startswith(".") for n in p.relative_to(base).parts)
        and p.is_file()
        and not p.is_symlink()
    )


def _collect(a: Analysis, args: argparse.Namespace, target: str) -> None:
    paired = a.capture or a.baseline is not None
    path = a.root / target
    if path.is_symlink():
        raise ValueError(f"Use a regular source path, not a symlink: {path}")
    path = path.resolve()
    lint = args.cmd == "lint"
    for code in a.ignore_inherited:
        validate_rule_id(code)
    imports = (
        [validate_name(k) for k in args.require] if lint and args.require else None
    )
    if path not in a.overlay and not path.exists() and Path(target).name == target:
        unit = locate(a.root, target)
        if unit:
            if not lint and not (args.check or args.diff):
                raise ValueError("Format the source checkout, not an installed unit")
            m = Manifest.read(unit)
            if paired and m.language != "mm":
                raise ValueError("Comparison requires a Metamath entry")
            if imports is not None:
                raise ValueError("--require is for source files")
            base = unit / "files"
            if m.language == "mm":
                a.metamath(
                    base / m.entry, base, m.dependencies, m.dependency_sha256, lint
                )
            else:
                a.python(base / m.entry, m.dependencies)
            return
    if path not in a.overlay and not path.exists():
        raise ValueError(f"Source not found: {path}")
    folder = path if path.is_dir() else path.parent
    project = read_project(
        folder, review=a.review and (not a.review_rules or a.inherit_delta)
    )
    if project is None and folder != a.root and folder.is_relative_to(a.root):
        project = read_project(
            a.root, review=a.review and (not a.review_rules or a.inherit_delta)
        )
    if imports is None and project:
        imports = project.imports
    if path.is_dir() and project and project.entry:
        entry = folder / project.entry
        if entry.resolve() != entry or not entry.is_file():
            raise ValueError(f"Invalid project entry {entry}")
        a.metamath(
            entry, folder, imports or [], project.pins, lint, project.ignored_rules
        )
        return
    if paired and (path.is_dir() or path.suffix != ".mm"):
        raise ValueError(
            "Comparison requires a single .mm file or a project with an entry"
        )
    sources = _sources(path) if path.is_dir() else [path]
    if not sources:
        raise ValueError(f"No Metamath or Python sources under {target}")
    for source in sources:
        if source in a.files:
            continue
        if source.suffix == ".mm":
            a.metamath(
                source,
                folder,
                imports or [],
                project.pins if project else {},
                lint,
                project.ignored_rules if project else (),
            )
        elif source.suffix == ".py":
            if lint:
                a.python(source, imports)
            else:
                a.files.add(source)
        else:
            raise ValueError(f"Unsupported source {source}")


def _print_review(report: Report) -> None:
    if report.delta:
        print(
            f"Delta review of {report.entry} found {len(report.findings)} new advisories"
        )
    else:
        print(
            f"Review {report.entry}: {report.theorems} $p, "
            f"{len(report.axiomatic_statements)} $a, {len(report.findings)} advisories"
        )
    if report.comparison:
        info = report.comparison
        print(f"  Against {info['base']} ({info['common_theorems']} common theorems)")
        if "axiom_delta_edited" in info:
            print(
                f"  Axiom deltas: {info['axiom_delta_edited']} edited, "
                f"{info['axiom_delta_unchanged_body']} with unchanged $p body"
            )
        if "caller_deltas" in info and info.get("caller_limit") is not None:
            print(
                f"  Caller changes: {info['caller_deltas']} total. "
                f"RV011 selects theorems with at most {info['caller_limit']} callers on either side. "
                "Use --review-caller-limit all to include every changed theorem."
            )
    if report.usage_checks is not None:
        usage = report.usage_checks
        if report.delta:
            print(
                f"  New usage violations={usage['violations']} across {usage['checked_pairs']} checked pairs"
            )
        else:
            print(
                f"  $j usage: commands={usage['commands']}, checked pairs={usage['checked_pairs']}, "
                f"violations={usage['violations']} (existing={usage['existing_violations']})"
            )
    if report.advice is not None:
        info_advice = report.advice
        print(
            f"  Advice ({info_advice.scope}). Verify the full database after editing."
        )
        for conflict in info_advice.conflicts:
            print(
                f"    {conflict.target} uses {conflict.forbidden} through {', '.join(conflict.first_hops)}"
            )
            if conflict.guarded_helpers:
                print(
                    f"      Direct calls already honoring this guard include {', '.join(conflict.guarded_helpers)}"
                )
        for option in info_advice.proposals:
            pairs = ", ".join(f"{t}/{ax}" for t, ax in option.resolves)
            print(
                f"    {option.site.label} at {option.site.path}:{option.site.line} ({option.origin}) resolves {pairs}"
            )
            if option.bridge:
                print(
                    f"      Bridge for {option.bridge[0]} using donor formal arguments: {' '.join(option.bridge[1:])}"
                )
            print(f"      $= {option.proof} $.")
        for reject in info_advice.rejected:
            why = " ".join(reject.forbidden)
            print(
                f"    Rejected {reject.site} ({reject.origin}) {reject.reason} {why}".rstrip()
            )
        if info_advice.conflicts and not info_advice.proposals:
            print(
                "    No replacement within the search limits. This does not establish necessity."
            )
        if info_advice.truncated:
            print("    Search reached a site, depth, choice or proof size limit.")
    for code, reason in report.skipped.items():
        print(f"  Skipped {code} ({reason})")
    for code, item in report.inherited.items():
        print(
            f"  {code} ({item['status']}) {item['kind']}={item['value']} @{item['sha256'][:12]}"
        )
    for label, result in report.dv_usage.items():
        print(
            f"  {label} local $d evidence: {len(result.used)} used, {len(result.unused)} unused"
        )
    for label, evidence in report.axiom_bounds.items():
        status = "exceeded" if evidence["excess"] else "within bound"
        print(f"  {label} axiom support: {status}")
    if report.usage:
        for t in report.usage.targets:
            print(
                f"  {t.label} local proof closure: {t.theorems} $p, "
                f"{t.axiomatic_statements} $a, {t.additional} additional assertions"
            )
        used = sum(t.additional for t in report.usage.targets)
        roots = {t.label for t in report.usage.targets}
        uncalled = sum(
            name not in roots and not callers
            for name, callers in report.usage.callers.items()
        )
        print(
            f"  Selected proofs reach {used} of {len(report.usage.callers)} local assertions."
        )
        if len(report.usage.callers) > used:
            print(
                f"  Outside these proofs, {uncalled} assertions have no local caller."
            )
    if report.compared_imports and "RV004" not in report.skipped:
        print(
            "  RV004 compares local proofs and these imports: "
            + (", ".join(report.compared_imports) or "(none)")
        )
    # A full database can have thousands of $a sites or matching frames.
    limit = 5
    for site in report.axiomatic_statements[:limit]:
        print(f"  {site.path}:{site.line}: $a {site.label}")
    groups: dict[str, list[Finding]] = defaultdict(list)
    for f in report.findings:
        groups[f.code].append(f)
    for code, findings in sorted(groups.items()):
        print(f"  {code} ({len(findings)})")
        if code == "RV029" and len(findings) > limit:
            # Large OLD cleanups can otherwise crowd out unrelated changes.
            def old_removal(item: Finding) -> bool:
                return (
                    item.label.endswith("OLD")
                    and isinstance(item, Observation)
                    and item.evidence.get("change") == "removed"
                )

            count = sum(map(old_removal, findings))
            if count > 1:
                print(
                    f"    Includes {count} removals ending in OLD. Showing other changes first."
                )
                findings = sorted(findings, key=old_removal)
        for f in findings[:limit]:
            other = f" ({f.related.path}:{f.related.line})" if f.related else ""
            print(f"    {f.path}:{f.line}: {code} {f.label}: {f.message}{other}")
    if len(report.axiomatic_statements) > limit or any(
        len(v) > limit for v in groups.values()
    ):
        print(f"  Showing up to {limit} per group. Use --json for every location.")


def _delta_entries(
    a: Analysis, args: argparse.Namespace, patch: ReviewPatch | None
) -> None:
    """Run one pair per entry. Never share a baseline or a change log across entries."""
    if patch and not patch.entries:
        return
    targets = args.sources or ([str(p) for p in patch.entries] if patch else [])
    if not targets or (not patch and len(targets) != 1):
        raise ValueError("--review-delta needs a base and one head entry")
    logs = tuple(r.code for r in LOG_RULES)
    reached: set[Path] = set()
    for target in targets:
        path = a.root / target
        if not args.sources and path in reached:
            continue
        before = patch.before if patch else Version()
        after = patch.after if patch else Version()
        rules = a.review_rules
        changes = a.changes
        if (
            patch
            and path.name == "set.mm"
            and (a.inherit_delta or set(logs).intersection(rules))
        ):
            changes = patch.changes(path)
            if changes:
                a.files.add(path.with_name("changes-set.txt"))
                if a.inherit_delta:
                    rules = (*rules, *logs)
        if set(logs).intersection(rules) and not changes:
            raise ValueError("Changes review requires changes-set.txt for this entry")
        old = replace(
            a,
            issues=[],
            files=set(),
            reports=[],
            review_rules=rules,
            overlay=before.files,
            absent=before.absent,
            capture=True,
            advice=False,
        )
        _collect(old, args, target if patch else args.review_delta)
        if old.issues or old.snapshot is None:
            raise ValueError(
                f"Cannot establish a static baseline for {target}. Check the base separately."
            )
        current = replace(
            a,
            files=set(),
            review_rules=rules,
            changes=changes,
            overlay=after.files,
            absent=after.absent,
            baseline=old.snapshot,
        )
        _collect(current, args, target)
        if a.issues:
            return
        reached.update(old.files | current.files)
        a.files.update(current.files)
        if patch and a.reports:
            report = a.reports[-1]
            if report.comparison is not None:
                report.comparison.update(
                    input="patch",
                    supplied_side="head" if args.patch_head else "base",
                    ignored_files=patch.ignored,
                )
        del old, current
    if patch:
        missing = sorted(
            str(k)
            for k in patch.after.files
            if k not in reached
            and k not in a.files
            and not (k.name == "changes-set.txt" and k.with_name("set.mm") in reached)
        )
        if missing:
            raise ValueError(
                "Patch paths outside selected entries: " + ", ".join(missing)
            )


def _run(args: argparse.Namespace) -> int:
    if args.cmd != "lint" or args.review_patch is None:
        return _local(args)
    root = (args.root or Path.cwd()).resolve()
    with tempfile.TemporaryDirectory(prefix="skfd-review-") as temp:
        try:
            if args.review_patch == "-":
                raw = (
                    sys.stdin.buffer.read()
                    if hasattr(sys.stdin, "buffer")
                    else sys.stdin.read().encode()
                )
            else:
                raw = (root / args.review_patch).read_bytes()
            # A standalone file outside the current project carries its own include root.
            if not args.root and len(args.sources) == 1:
                entry = (root / args.sources[0]).absolute()
                if not entry.is_relative_to(root):
                    root = entry.parent.resolve()
            patch = materialize(raw, root, Path(temp), head=args.patch_head)
        except (OSError, ValueError) as exc:
            return _local(args, patch_error=str(exc))
        return _local(args, patch=patch)


def _local(
    args: argparse.Namespace, *, patch: ReviewPatch | None = None, patch_error: str = ""
) -> int:
    targets = tuple(dict.fromkeys(args.review_target)) if args.cmd == "lint" else ()
    rules = tuple(args.review_rule) if args.cmd == "lint" else ()
    delta = args.cmd == "lint" and (
        args.review_delta is not None or args.review_patch is not None
    )
    defaults = delta and not rules and not args.review_usage
    if defaults:
        rules = DELTA_RULES
    base = (args.review_base or args.review_delta) if args.cmd == "lint" else None
    prefixes = tuple(args.review_axiom_prefix) if args.cmd == "lint" else ()
    probe = tuple(args.review_dv) if args.cmd == "lint" else ()
    bounds = tuple(args.review_axiom_bound) if args.cmd == "lint" else ()
    limit = args.review_caller_limit if args.cmd == "lint" else None
    tables = args.review_changes if args.cmd == "lint" else None
    donor = args.review_donor if args.cmd == "lint" else None
    advice = args.cmd == "lint" and (args.review_advice or donor is not None)
    if args.cmd == "lint" and (args.review_usage or (advice and not delta)):
        rules = (*rules, *(r.code for r in USAGE))
        if base is not None or patch:
            rules = (*rules, *(r.code for r in HISTORY))
    if delta and advice and "RV026" not in rules:
        rules = (*rules, "RV026")
    log_codes = tuple(r.code for r in LOG_RULES)
    if tables and not set(rules).intersection(log_codes):
        rules = (*rules, *log_codes)
    if base is not None and not rules:
        rules = CHANGE_RULES
    if probe:
        rules = (*rules, "RV017")
    if bounds:
        rules = (*rules, "RV018")
    cache = (
        AnalysisCache(args.review_cache)
        if args.cmd == "lint" and args.review_cache
        else None
    )
    a = Analysis(
        (args.root or Path.cwd()).resolve(),
        review=args.cmd == "lint"
        and (
            args.review
            or args.review_backend is not None
            or bool(targets)
            or bool(rules)
            or bool(args.ignore_inherited)
            or cache is not None
        ),
        cache=cache,
        ignore_inherited=tuple(args.ignore_inherited) if args.cmd == "lint" else (),
        review_rules=rules,
        axiom_prefixes=prefixes or ("ax-",),
        probe=probe,
        bounds=bounds,
        caller_limit=None if limit == "all" else int(limit or "2"),
        review_targets=targets,
        advice=advice,
        delta=delta,
        inherit_delta=defaults,
    )
    if patch_error:
        a.issues.append(Issue(args.review_patch, 1, "SK001", patch_error))
    if args.cmd == "lint" and args.patch_head and args.review_patch is None:
        a.issues.append(Issue(".", 1, "SK001", "--patch-head requires --review-patch"))
    if args.cmd == "lint" and args.fail_on_new and not delta:
        a.issues.append(
            Issue(
                ".",
                1,
                "SK001",
                "--fail-on-new requires --review-delta or --review-patch",
            )
        )
    if patch and tables:
        a.issues.append(
            Issue(
                ".",
                1,
                "SK001",
                "Supply changes-set.txt hunks in the patch or compare two local files",
            )
        )
    if delta and args.review_backend == "native":
        a.issues.append(
            Issue(".", 1, "SK001", "Delta review requires the Python backend")
        )
    if advice:
        if donor is not None:
            a.donor = a.root / donor
        if not patch and (
            len(args.sources) != 1 or Path(args.sources[0]).suffix != ".mm"
        ):
            a.issues.append(
                Issue(".", 1, "SK001", "Advice requires one linked .mm entry")
            )
        if args.review_backend == "native":
            a.issues.append(
                Issue(".", 1, "SK001", "Proof advice requires the Python backend")
            )
    if not patch and set(rules).intersection(log_codes):
        if not tables or base is None:
            a.issues.append(
                Issue(
                    ".",
                    1,
                    "SK001",
                    "RV027-RV029 require --review-base and --review-changes BEFORE AFTER",
                )
            )
        else:
            try:
                a.changes = ChangeLog.compare(a.root / tables[0], a.root / tables[1])
                a.files.update(a.root / p for p in tables)
            except (ValueError, OSError) as exc:
                a.issues.append(Issue(".", 1, "SK001", str(exc)))
    if limit is not None and "RV011" not in rules:
        a.issues.append(
            Issue(
                ".", 1, "SK001", "--review-caller-limit requires RV011 or --review-base"
            )
        )
    if prefixes and not set(rules).intersection(
        ("RV010", "RV012", "RV018", "RV030", "RV031")
    ):
        a.issues.append(
            Issue(
                ".",
                1,
                "SK001",
                "--review-axiom-prefix requires RV010, RV012, RV018, RV030, RV031 or --review-base",
            )
        )
    if (
        not delta
        and base is not None
        and (
            len(args.sources) > 1
            or not set(rules).intersection(
                r.code for r in PREVIEW if r.code not in ("RV017", "RV018")
            )
        )
    ):
        a.issues.append(
            Issue(
                str(base),
                1,
                "SK001",
                "--review-base needs one entry and a comparison rule",
            )
        )
    explicit = args.cmd == "lint" and args.review_backend is not None
    if args.cmd == "lint":
        reason = "requested" if explicit else "default"
        if delta:
            reason = "delta"
        elif advice:
            reason = "proof-advice"
        elif not a.issues and a.review and args.review_backend != "python":
            from ._native_review import review

            try:
                outcome = review(a.root, args, targets)
            except UnicodeDecodeError as exc:
                # UTF-8 failed before native analysis. Preserve MM001 and the
                # regular JSON structure, without executing a second parser.
                path = (a.root / args.sources[0]).resolve()
                a.files.add(path)
                a.issues.append(Issue(str(path), 1, "MM001", str(exc)))
                outcome = "encoding"
            except OSError as exc:
                a.issues.append(Issue(args.sources[0], 1, "SK001", str(exc)))
                outcome = "io"
            if isinstance(outcome, tuple):
                status, payload = outcome
                if args.show_backend:
                    print("review backend=native reason=compatible", file=sys.stderr)
                sys.stdout.write(payload.decode("ascii"))
                return status
            reason = outcome
            if args.review_backend == "native" and not a.issues:
                target = args.sources[0] if args.sources else "."
                a.issues.append(
                    Issue(target, 1, "SK001", f"Native review unavailable ({reason})")
                )
        if args.show_backend:
            backend = "unavailable" if a.issues else "python"
            print(f"review backend={backend} reason={reason}", file=sys.stderr)

    if delta and not a.issues:
        try:
            with call_backend(None) if explicit else nullcontext():
                _delta_entries(a, args, patch)
        except (ValueError, OSError, TypeError) as exc:
            a.issues.append(Issue(str(base or args.review_patch), 1, "SK001", str(exc)))
        if a.issues:
            a.reports.clear()
    elif not a.issues:
        with call_backend(None) if explicit else nullcontext():
            if base is not None:
                old = Analysis(
                    a.root,
                    review=True,
                    cache=cache,
                    review_rules=rules,
                    axiom_prefixes=a.axiom_prefixes,
                    probe=probe,
                    bounds=bounds,
                    capture=True,
                )
                try:
                    _collect(old, args, base)
                    a.issues.extend(old.issues)
                    a.baseline = old.snapshot
                    if not a.issues and a.baseline is None:
                        raise ValueError("Missing base snapshot")
                except (ValueError, OSError, TypeError) as exc:
                    a.issues.append(Issue(base, 1, "SK001", str(exc)))
            for target in [] if a.issues else args.sources or ["."]:
                try:
                    _collect(a, args, target)
                except (ValueError, OSError, TypeError) as exc:
                    a.issues.append(Issue(target, 1, "SK001", str(exc)))
    if args.cmd == "format" and args.width is not None and not 24 <= args.width <= 1000:
        a.issues.append(Issue(".", 1, "FMT001", "Width must be between 24 and 1000"))
    changed: dict[Path, tuple[bytes, bytes]] = {}
    if args.cmd == "format" and not a.issues:
        for path in sorted(a.files):
            try:
                if not (args.check or args.diff) and any(
                    (p / "unit.json").is_file() and (p / "files").is_dir()
                    for p in path.parents
                ):
                    raise ValueError("Cannot edit installed units in place")
                data = path.read_bytes()
                result = (
                    format_mm(data, args.width)
                    if path.suffix == ".mm"
                    else format_python(path, data, args.width)
                )
                if data != result:
                    changed[path] = (data, result)
            except (OSError, ValueError, SyntaxError) as exc:
                a.issues.append(Issue(str(path), 1, "FMT001", str(exc)))
        if not a.issues:
            for path, (before, after) in changed.items():
                if args.diff:
                    for line in difflib.unified_diff(
                        before.decode().splitlines(True),
                        after.decode().splitlines(True),
                        fromfile=str(path),
                        tofile=str(path),
                    ):
                        sys.stdout.write(line if line.endswith("\n") else line + "\n")
                elif args.check:
                    if not args.json:
                        print(f"Would format {path}")
                else:
                    replace_source(path, before, after)
    ok = not a.issues and not (changed and (args.check or args.diff))
    if delta and args.fail_on_new and any(r.findings or r.skipped for r in a.reports):
        ok = False
    if args.cmd == "lint" and args.sarif:
        from .sarif import sarif

        print(json.dumps(sarif(a)))
    elif args.json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "files": len(a.files),
                    "changed": [str(p) for p in changed],
                    "diagnostics": [asdict(d) for d in a.issues],
                    **(
                        {"review": [r.to_dict() for r in a.reports]} if a.review else {}
                    ),
                }
            )
        )
    else:
        for d in a.issues:
            print(f"{d.path}:{d.line}: {d.code} {d.message}", file=sys.stderr)
        if a.review:
            if patch and not patch.entries and not a.issues:
                print("No Metamath or changes-set.txt hunks to review.")
            elif not a.reports:
                print("Review: no Metamath entries passed static checks.")
            for report in a.reports:
                _print_review(report)
        if args.cmd == "lint":
            print(
                f"Static checks: {len(a.files)} files, {len(a.issues)} issues. Use skfd verify to check proofs."
            )
        elif not args.diff and not a.issues:
            print(
                f"{len(a.files)} files, {len(changed)} {'would change' if args.check else 'changed'}"
            )
    if cache is not None and args.review_cache_stats:
        print(json.dumps(asdict(cache.stats)), file=sys.stderr)
    return int(not ok)


def _caller_limit(value: str) -> str:
    if value != "all" and (
        not value.isascii() or not value.isdigit() or len(value) > 9
    ):
        raise argparse.ArgumentTypeError("Use a nonnegative count or all")
    return value


def register(lint: argparse.ArgumentParser, fmt: argparse.ArgumentParser) -> None:
    for p in (lint, fmt):
        p.add_argument(
            "sources",
            nargs="*",
            metavar="SOURCE",
            help="Project directory, .mm or .py file, or installed unit (read-only)",
        )
        p.set_defaults(func=_run)
    lint.add_argument(
        "--require",
        action="append",
        metavar="UNIT",
        help="Declare a direct import for a source file, repeatable",
    )
    lint.add_argument(
        "--review",
        action="store_true",
        help="Review Metamath descriptions, frames, proof interfaces and mathbox references (advisory only)",
    )
    lint.add_argument(
        "--review-cache",
        type=Path,
        metavar="DIR",
        help="Cache statement blocks, static checks, descriptions, name lookups, frames, calls, slot counts and direct imports in a private directory (implies --review)",
    )
    lint.add_argument(
        "--review-cache-stats",
        action="store_true",
        help="Print --review-cache counters to stderr as JSON",
    )
    lint.add_argument(
        "--review-target",
        action="append",
        default=[],
        metavar="LABEL",
        help="Include local proof closure and caller evidence for a local $p (repeatable, implies --review)",
    )
    lint.add_argument(
        "--review-rule",
        action="append",
        default=[],
        metavar="CODE",
        choices=[r.code for r in (*RULES, *PREVIEW)],
        help="Select a built-in review rule (repeatable, implies --review)",
    )
    lint.add_argument(
        "--review-usage",
        action="store_true",
        help="Check $j usage commands (RV022-RV026). With a base also review dependency history (RV030-RV032).",
    )
    lint.add_argument(
        "--review-advice",
        action="store_true",
        help="Search for replayable single-proof replacements in one linked .mm entry (implies --review-usage).",
    )
    lint.add_argument(
        "--review-donor",
        type=Path,
        metavar="OTHER.mm",
        help="Also try proof templates from another local database (implies --review-advice).",
    )
    lint.add_argument(
        "--review-changes",
        nargs=2,
        type=Path,
        metavar=("OLD_TABLE", "NEW_TABLE"),
        help="Compare changes-set.txt DONE rows with --review-base (RV027-RV029).",
    )
    lint.add_argument(
        "--review-dv",
        action="append",
        default=[],
        metavar="LABEL",
        help="Trace required distinct pairs for one fixed local proof (repeatable, RV017).",
    )
    lint.add_argument(
        "--review-caller-limit",
        type=_caller_limit,
        metavar="N|all",
        help="Show changed lemmas with at most N distinct callers on either side, or all (default 2).",
    )
    scope = lint.add_mutually_exclusive_group()
    scope.add_argument(
        "--review-delta",
        metavar="BASE",
        help="Review only newly introduced problems relative to one local baseline.",
    )
    scope.add_argument(
        "--review-patch",
        metavar="PATCH",
        help="Review new issues in a unified diff against the base tree. Use - for stdin.",
    )
    lint.add_argument(
        "--patch-head",
        action="store_true",
        help="With --review-patch, the source tree already contains the patch.",
    )
    lint.add_argument(
        "--fail-on-new",
        action="store_true",
        help="Exit nonzero on new advisories or skipped checks in delta or patch review.",
    )
    scope.add_argument(
        "--review-base",
        metavar="BASE",
        help="Compare a single Metamath entry with a local old entry. Selects RV009-RV012 unless overridden.",
    )
    lint.add_argument(
        "--review-axiom-bound",
        action="append",
        default=[],
        metavar="LABEL=BOUND",
        help="Check an allowlist (ax-a,ax-b) or edit a reference basis (@other,-ax-a,+ax-b). Repeatable, RV018.",
    )
    lint.add_argument(
        "--review-axiom-prefix",
        action="append",
        default=[],
        metavar="PREFIX",
        help="Count reachable $a labels with this prefix (repeatable, default ax-).",
    )
    lint.add_argument(
        "--ignore-inherited",
        action="append",
        default=[],
        metavar="UNIT::ID",
        help="Ignore a specific package advisory in this review (repeatable)",
    )
    lint.add_argument(
        "--review-backend",
        choices=("python", "auto", "native"),
        help="Select review backend (implies --review). Bundled wheels default to auto. Native requires a standalone .mm file, default rules and --json. Auto permits Python on unsupported requests.",
    )
    lint.add_argument(
        "--show-backend",
        action="store_true",
        help="Report the lint backend and selection reason on stderr",
    )
    output = lint.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument(
        "--sarif",
        action="store_true",
        help="Write SARIF 2.1.0 to stdout. Review findings are notes.",
    )
    fmt.add_argument(
        "--check", action="store_true", help="Report differences without changing files"
    )
    fmt.add_argument(
        "--width",
        "--line-length",
        type=int,
        help="Reflow at token boundaries, targeting this many columns",
    )
    display = fmt.add_mutually_exclusive_group()
    display.add_argument(
        "--diff", action="store_true", help="Print a unified diff without writing"
    )
    display.add_argument("--json", action="store_true")
