"""CLI for project-aware lint and source formatting."""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from collections import defaultdict
from contextlib import nullcontext
from skfd.analysis._calls import call_backend
from dataclasses import asdict
from pathlib import Path

from skfd.analysis import AnalysisCache
from skfd.lint import RULES, Report
from skfd.lint.model import Finding

from .project import read_project, validate_rule_id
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
    if not path.exists() and Path(target).name == target:
        unit = locate(a.root, target)
        if unit:
            if not lint and not (args.check or args.diff):
                raise ValueError("Format the source checkout, not an installed unit")
            m = Manifest.read(unit)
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
    if not path.exists():
        raise ValueError(f"Source not found: {path}")
    folder = path if path.is_dir() else path.parent
    project = read_project(folder, review=a.review and not a.review_rules)
    if project is None and folder != a.root and folder.is_relative_to(a.root):
        project = read_project(a.root, review=a.review and not a.review_rules)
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
    print(
        f"Review {report.entry}: {report.theorems} $p, "
        f"{len(report.axiomatic_statements)} $a, {len(report.findings)} advisories"
    )
    for code, reason in report.skipped.items():
        print(f"  Skipped {code} ({reason})")
    for code, item in report.inherited.items():
        print(
            f"  {code} ({item['status']}) {item['kind']}={item['value']} @{item['sha256'][:12]}"
        )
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
        for f in findings[:limit]:
            other = f" ({f.related.path}:{f.related.line})" if f.related else ""
            print(f"    {f.path}:{f.line}: {code} {f.label}: {f.message}{other}")
    if len(report.axiomatic_statements) > limit or any(
        len(v) > limit for v in groups.values()
    ):
        print(f"  Showing up to {limit} per group. Use --json for every location.")


def _run(args: argparse.Namespace) -> int:
    targets = tuple(dict.fromkeys(args.review_target)) if args.cmd == "lint" else ()
    rules = tuple(args.review_rule) if args.cmd == "lint" else ()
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
        review_targets=targets,
    )
    explicit = args.cmd == "lint" and args.review_backend is not None
    if args.cmd == "lint":
        reason = "requested" if explicit else "default"
        if a.review and args.review_backend != "python":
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

    if not a.issues:
        with call_backend(None) if explicit else nullcontext():
            for target in args.sources or ["."]:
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
    if args.json:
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
            if not a.reports:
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
        choices=[r.code for r in RULES],
        help="Select a built-in review rule (repeatable, implies --review)",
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
    lint.add_argument("--json", action="store_true")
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
