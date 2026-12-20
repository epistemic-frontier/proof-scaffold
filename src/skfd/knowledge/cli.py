"""Command line entry points. Project code runs only during an explicit build."""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import closing, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from skfd.interop.mm import has_includes
from skfd.interop.runtime import source_target
from skfd.interop.store import locate

from .build import Info, build
from .query import Index
from .tools import Tools


def _path(args: argparse.Namespace) -> Path:
    return (args.root or Path.cwd()) / (args.index or Path("target/skfd-index.sqlite"))


def _make(args: argparse.Namespace, output: Path) -> None:
    root = (args.root or Path.cwd()).resolve()
    target: str = args.package
    wiki = root / args.wiki_dir if args.wiki_dir else None
    metadata: dict[str, Info] = {}
    requires = tuple(args.require)
    source = source_target(root, target, requires)
    raw = (
        source.read_bytes()
        if source and source.suffix == ".mm" and not requires
        else None
    )
    if raw is not None and not has_includes(raw) and source is not None:
        if source.resolve() == output.resolve():
            raise ValueError("Input and index must differ")
        data = raw
        name = source.name
    else:
        from skfd.api_v2 import BuildConfig
        from skfd.core.lir import Axiom, Theorem
        from skfd.driver.runner import DriverRunner
        from skfd.linker.api import LinkerV1
        from skfd.linker.passes.stage6_relocation import run as relocate

        from .docs import ProofDocs

        if source and source.resolve() == output.resolve():
            raise ValueError("Input and index must differ")
        runner = DriverRunner(root / "src", root / "target")
        runner.cfg = BuildConfig(
            auto_f=runner.cfg.auto_f, warn_raw=True, forbid_raw=args.level >= 1
        )
        name = source.stem if source is not None else target
        if source is not None or locate(root, target):
            runner.execute_target(name, source, requires)
        else:
            if not (root / "src").is_dir():
                raise ValueError(f"Missing project src under {root}")
            runner.execute_all()
        if name not in runner.lirs and args.cmd == "serve" and "." in target:
            name = target.split(".", 1)[0]
            if name in runner.lirs:
                print(f"Using top-level unit {name} for {target}", file=sys.stderr)
        if name not in runner.lirs:
            raise ValueError(f"Unknown build unit {target}")
        units = [runner.lirs[n] for n in [*runner._get_transitive_deps(name), name]]
        res = LinkerV1.link(
            units=units,
            origin_table=runner.origin_table,
            interner=runner.interner,
            conformance_level=args.level,
        )
        data = res.mm_text.encode()
        # Keep declaration locations from the LIR. Symbol creation can point
        # to the runner, while the actual statement lives in a project file.
        names = relocate(res.ctx.symtab)
        docs = ProofDocs()
        for unit in units:
            for stmt in unit.lir_stmts:
                if not isinstance(stmt, (Axiom, Theorem)):
                    continue
                sym = res.ctx.symtab[stmt.label]
                origin = runner.origin_table.get(stmt.origin_ref)
                file = Path(origin.file)
                installed = runner.installed.get(unit.unit_id)
                if installed and file.is_relative_to(installed[0]):
                    file = Path(unit.unit_id) / file.relative_to(installed[0])
                elif file.is_absolute():
                    file = (
                        file.relative_to(root)
                        if file.is_relative_to(root)
                        else Path(file.name)
                    )
                metadata[names[stmt.label]] = Info(
                    sym.origin_module_id,
                    dict(module=origin.module_id, file=str(file), line=origin.line),
                    docs.lookup(origin, sym.local_name),
                )
    build(
        data,
        output,
        source=name,
        info=metadata,
        wiki=wiki,
        expected=getattr(args, "sha256", None),
        force=getattr(args, "force", False),
    )


def _build(args: argparse.Namespace) -> int:
    dest = _path(args)
    with redirect_stdout(sys.stderr):
        _make(args, dest)
    with closing(Index(dest)) as index:
        print(
            json.dumps({"index": str(dest), **index.index_info()}, ensure_ascii=False)
        )
    return 0


def _serve(args: argparse.Namespace) -> int:
    from skfd.web.index import serve

    if args.index and (args.wiki_dir or args.level or args.require):
        raise ValueError("Set --wiki-dir, --level and --require at build time")
    with TemporaryDirectory() as tmp:
        path = _path(args)
        if args.package:
            path = Path(tmp) / "live.sqlite"
            _make(args, path)
        with closing(Index(path)) as index:
            try:
                serve(Tools(index), args.host, args.port)
            except KeyboardInterrupt:
                pass
    return 0


def _mcp(args: argparse.Namespace) -> int:
    from .mcp import run

    with closing(Index(_path(args))) as index:
        run(Tools(index))
    return 0


def _doctor(args: argparse.Namespace) -> int:
    from .harness import doctor

    report = doctor(_path(args), (args.root or Path.cwd()))
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


def _options(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--require",
        action="append",
        default=[],
        metavar="UNIT",
        help="Explicit proof dependency for a .mm or .py entry, repeatable",
    )
    p.add_argument("--wiki-dir", type=Path, help="Directory of label.md notes to embed")
    p.add_argument(
        "--level",
        type=int,
        choices=[0, 1, 2],
        default=0,
        help="Project conformance level",
    )


def register_index(p: argparse.ArgumentParser) -> None:
    b = p.add_subparsers(dest="index_cmd", required=True).add_parser(
        "build", help="Check and index a self-contained .mm file or a trusted package"
    )
    b.add_argument(
        "package",
        metavar="SOURCE",
        help="Metamath or Python file, installed unit or project",
    )
    b.add_argument(
        "-o",
        "--output",
        dest="index",
        type=Path,
        help="Default target/skfd-index.sqlite",
    )
    b.add_argument("--sha256", help="Expected digest of the input or linked .mm bytes")
    b.add_argument(
        "--force",
        action="store_true",
        help="Replace a previously built index after verification",
    )
    _options(b)
    b.set_defaults(func=_build)


def register_serve(p: argparse.ArgumentParser) -> None:
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "package",
        metavar="TARGET",
        nargs="?",
        help="Build a trusted project or FILE.mm in temporary storage",
    )
    group.add_argument(
        "--index", type=Path, help="Open an existing index without building the project"
    )
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    _options(p)
    p.set_defaults(func=_serve)


def register_mcp(p: argparse.ArgumentParser) -> None:
    p.add_argument("--index", type=Path, help="Default target/skfd-index.sqlite")
    p.set_defaults(func=_mcp)


def register_harness(p: argparse.ArgumentParser) -> None:
    d = p.add_subparsers(dest="harness_cmd", required=True).add_parser(
        "doctor", help="Check the index, stdio MCP handshake and bundled skill"
    )
    d.add_argument("--index", type=Path, help="Default target/skfd-index.sqlite")
    d.set_defaults(func=_doctor)
