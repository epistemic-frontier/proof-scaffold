# skfd/driver/runner.py
from __future__ import annotations

import hashlib
import logging
import inspect
import importlib.metadata
import re
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import tomllib

from skfd.api_v2 import (
    BuildConfig,
    BuildContextV2,
    DepsView,
    ExportsView,
    PackageKind,
    UnitMeta,
)
from skfd.builder_v2 import MMBuilderV2
from skfd.core.lir import Axiom, FloatingHyp, Theorem
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR
from skfd.interop.mm import read_unit
from skfd.interop.runtime import imports, single_module
from skfd.interop.store import Manifest, locate, pin_differences, validate_name
from skfd.linker.api import LinkerV1
from skfd.linker.passes.stage6_relocation import run as relocate
from skfd.names import NameResolver
from skfd.proof.coverage import (
    ProofCoverage,
    ProofCoverageError,
    ProofCoverageReport,
    build_proof_coverage_report,
)

from .discover import find_packages, get_package_deps, load_build_module
from .graph import sort_packages
from .replay import ReplaySource

logger = logging.getLogger(__name__)


def _norm_dist_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _parse_requirement_name(req: str) -> str:
    return (
        req.split(">", 1)[0]
        .split("<", 1)[0]
        .split("=", 1)[0]
        .split(";", 1)[0]
        .strip()
    )


def _external_requires(dist_name: str) -> list[str]:
    try:
        dist = importlib.metadata.distribution(dist_name)
    except importlib.metadata.PackageNotFoundError:
        return []

    deps: list[str] = []
    for req in dist.requires or []:
        name = _parse_requirement_name(req)
        if not name:
            continue
        if _norm_dist_name(name) == _norm_dist_name("proof-scaffold"):
            continue
        deps.append(name)
    return deps


def _infer_package_kind(dist_name: str) -> PackageKind:
    if _norm_dist_name(dist_name) == _norm_dist_name("metamath-prelude"):
        return "foundation"
    return "library"


class DriverRunner:
    def __init__(self, root: Path, target_dir: Path):
        self.root = root
        self.target_dir = target_dir
        self.interner = SymbolInterner()
        self.origin_table = OriginTable()
        self.names = NameResolver()
        self.cfg = BuildConfig()

        # Build artifacts
        self.exports_by_pkg: dict[str, dict[str, int]] = {}
        self.lirs: dict[str, ProofUnitIR] = {}
        self.coverage_by_pkg: dict[str, ProofCoverageReport] = {}

        # Discovered info
        self.build_paths: dict[str, Path] = {}
        self.metas: dict[str, UnitMeta] = {}
        self.deps_graph: dict[str, list[str]] = {}
        self.build_order: list[str] = []
        self.installed: dict[str, tuple[Path, Manifest]] = {}
        self.single_files: set[str] = set()

    def discover(self) -> None:
        """Scan and plan build order."""
        for name, _, path in find_packages(self.root):
            try:
                deps = get_package_deps(path)
                self.build_paths[name] = path
                self.metas[name] = UnitMeta(
                    dist_name=name,
                    module_name=path.parent.name,
                    build_path=path,
                    kind=_infer_package_kind(name),
                )
                self.deps_graph[name] = deps
            except Exception as e:
                logger.error(f"Failed to discover dependencies for {name}: {e}")
                raise

    def _resolve_dependency(self, name: str) -> None:
        """Recursively resolve missing dependencies from installed packages."""
        if name in self.deps_graph:
            return

        project_root = self.root.parent
        directory = locate(project_root, name)
        if directory is not None:
            manifest = Manifest.read(directory)
            folder = directory / "files"
            path = folder / manifest.entry
            self.installed[name] = folder, manifest
            if path.parent == folder:
                self.single_files.add(name)
            self.build_paths[name] = path
            self.metas[name] = UnitMeta(
                name,
                manifest.module,
                path,
                "foundation" if manifest.foundation else "library",
            )
            self.deps_graph[name] = list(manifest.dependencies)
            for dep in manifest.dependencies:
                self._resolve_dependency(dep)
                expected = manifest.dependency_sha256.get(dep)
                selected = self.installed.get(dep)
                if expected is not None and (
                    selected is None or selected[1].sha256 != expected
                ):
                    raise ValueError(f"{name} requires {dep} with payload SHA-256 {expected}")
            return

        pyproject = project_root / "pyproject.toml"
        if pyproject.exists():
            try:
                with open(pyproject, "rb") as f:
                    data = tomllib.load(f)
                sources = (
                    data.get("tool", {})
                    .get("uv", {})
                    .get("sources", {})
                )
                src_spec = sources.get(name)
                if isinstance(src_spec, dict):
                    rel = src_spec.get("path")
                    if isinstance(rel, str):
                        dep_root = (project_root / rel).resolve()
                        dep_src = dep_root / "src"
                        if dep_src.exists():
                            for dep_name, _, build_path in find_packages(dep_src):
                                if dep_name != name:
                                    continue
                                deps = get_package_deps(build_path)
                                self.build_paths[dep_name] = build_path
                                self.metas[dep_name] = UnitMeta(
                                    dist_name=dep_name,
                                    module_name=build_path.parent.name,
                                    build_path=build_path,
                                    kind=_infer_package_kind(dep_name),
                                )
                                self.deps_graph[dep_name] = deps
                                for dep in deps:
                                    self._resolve_dependency(dep)
                                return
            except Exception:
                pass

        # Attempt to load external module
        # Note: External modules are installed, so we don't have a source path usually.
        # We rely on importlib to find them.
        # This part is tricky with the new path-based approach.
        # But `load_external_build_module` returns a module.
        # We can handle external modules differently (store in a separate dict?)
        # Or just treat them as "built".
        
        # For now, let's assume we can load them and check deps.
        from .discover import load_external_build_module

        mod = load_external_build_module(name)
        if not mod:
            raise ValueError(
                f"Dependency '{name}' not found locally or as installed package"
            )

        logger.info(f"Resolved external dependency: {name}")
        # We store 'None' as path for external modules to indicate "already loaded/installed"
        # But wait, we need to build them?
        # If they are installed packages, they should provide pre-built artifacts?
        # Or we run their build.py?
        # ProofScaffold assumes we run build.py to generate IR.
        # So we treat them as "modules with no path but a loaded module object".
        # This requires `build_paths` to store `Path | PackageModule`.
        
        # Hack: Store the module in a separate cache
        if not hasattr(self, "_external_modules"):
            self._external_modules = {}
        self._external_modules[name] = mod

        module_name = getattr(mod, "__name__", name).split(".", 1)[0]
        self.metas[name] = UnitMeta(
            dist_name=name,
            module_name=module_name,
            build_path=None,
            kind=_infer_package_kind(name),
        )

        deps = _external_requires(name)
        self.deps_graph[name] = deps
        for dep in deps:
            self._resolve_dependency(dep)

    def execute_all(self) -> None:
        """Build all packages in order."""
        self.discover()

        # Ensure full closure is resolved (scan known deps)
        for pkg in list(self.build_paths.keys()):
            for dep in self.deps_graph.get(pkg, []):
                self._resolve_dependency(dep)

        self._execute()

    def execute_target(
        self, name: str, source: Path | None = None, requires: tuple[str, ...] = ()
    ) -> None:
        """Build just the requested file or installed unit and declared dependencies."""
        validate_name(name)
        self.discover()
        if source is not None:
            if name in self.build_paths or name in requires:
                raise ValueError(
                    f"Source name conflicts with a required or local unit: {name}"
                )
            self.single_files.add(name)
            self.build_paths[name] = source
            self.metas[name] = UnitMeta(name, name, source)
            self.deps_graph[name] = [
                validate_name(dep) for dep in dict.fromkeys(requires)
            ]
        elif name not in self.metas and locate(self.root.parent, name) is None:
            raise ValueError(f"Unknown unit {name}. Check SKFD_PATH.")
        pending = [name]
        needed: set[str] = set()
        while pending:
            unit = pending.pop()
            if unit in needed:
                continue
            self._resolve_dependency(unit)
            needed.add(unit)
            pending.extend(self.deps_graph[unit])
        self.deps_graph = {n: d for n, d in self.deps_graph.items() if n in needed}
        self.metas = {n: m for n, m in self.metas.items() if n in needed}
        self._execute()

    def _execute(self) -> None:
        self._validate_foundation_units()

        order = self._order_foundation_first(sort_packages(self.deps_graph))
        self.build_order = list(order)
        logger.info(f"Build plan: {order}")

        manifests = [m for _, m in self.installed.values()]
        for m in manifests:
            for warning in pin_differences(m, manifests):
                logger.warning("Python distribution pin mismatch: %s", warning)
        with imports(self.installed):
            for pkg_name in order:
                self.build_package(pkg_name)

    def _foundation_units(self) -> list[str]:
        return [
            name
            for name, meta in self.metas.items()
            if meta.kind == "foundation"
        ]

    def _validate_foundation_units(self) -> None:
        foundations = self._foundation_units()
        if len(foundations) > 1:
            names = ", ".join(sorted(foundations))
            raise ValueError(f"Build closure contains multiple foundation units: {names}")

        if not foundations:
            return

        foundation = foundations[0]
        deps = self.deps_graph.get(foundation, [])
        if deps:
            deps_text = ", ".join(deps)
            raise ValueError(
                f"Foundation unit '{foundation}' must not declare dependencies: {deps_text}"
            )

    def _order_foundation_first(self, order: list[str]) -> list[str]:
        foundations = [name for name in order if self.metas[name].kind == "foundation"]
        if not foundations:
            return order

        foundation = foundations[0]
        return [foundation, *[name for name in order if name != foundation]]

    def build_package(self, name: str) -> None:
        """Execute build() for a single package."""
        logger.info(f"Building {name}...")
        deps_names = self.deps_graph[name]

        for dep in deps_names:
            if dep not in self.exports_by_pkg:
                raise ValueError(f"Dependency '{dep}' must be built before '{name}'")

        meta = self.metas[name]
        build_path = self.build_paths.get(name)
        if build_path is not None and build_path.suffix == ".mm":
            unit = read_unit(
                build_path,
                name=name,
                kind=meta.kind,
                interner=self.interner,
                origins=self.origin_table,
                dependencies={dep: self.exports_by_pkg[dep] for dep in deps_names},
                root=self.installed[name][0]
                if name in self.installed
                else build_path.parent,
            )
            self._record(name, unit, ProofCoverage())
            return
        mod: Any
        if build_path is None:
            mod = self._external_modules[name]
        elif name in self.single_files:
            mod = single_module(name, build_path)
        else:
            mod = load_build_module(build_path)
        build = getattr(mod, "build", None)
        script = getattr(mod, "build_proof", None)
        if build is None and script is None:
            raise ValueError(
                f"build.py for '{name}' is missing a build(ctx) entrypoint"
            )
        if build is not None:
            params = list(inspect.signature(build).parameters.values())
            if len(params) != 1 or params[0].kind not in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            ):
                raise TypeError(
                    f"build() for '{name}' must have signature build(ctx: BuildContextV2) -> None"
                )
        dep_exports: dict[str, ExportsView] = {}
        dep_metas: dict[str, UnitMeta] = {}
        for dep in deps_names:
            dep_exports[dep] = ExportsView(self.exports_by_pkg[dep])
            dep_metas[dep] = self.metas[dep]

        deps_view = DepsView(deps=dep_exports, metas=dep_metas)
        coverage = ProofCoverage()
        mm = MMBuilderV2(
            interner=self.interner,
            origin_table=self.origin_table,
            names=self.names,
            unit_id=name,
            origin_module_id=meta.module_name,
            cfg=self.cfg,
        )
        ctx = BuildContextV2(
            mm=mm,
            deps=deps_view,
            unit=meta,
            names=self.names,
            cfg=self.cfg,
            log=logger,
            coverage=coverage,
        )
        # Imported foundation variables already have an active $f. Never let
        # auto_f emit a second floating declaration for an identical symbol.
        for dep in self._get_transitive_deps(name):
            parent = self.lirs[dep]
            if parent.kind == "foundation":
                public = set(parent.exports)
                for st in parent.lir_stmts:
                    if isinstance(st, FloatingHyp) and st.label in public:
                        mm.auto.use_existing_floating(st.var, label=st.label)
        if build is not None:
            build(ctx)
        else:
            assert script is not None
            if len(inspect.signature(script).parameters) == 2:
                script(mm, deps_view)
            else:
                script(mm)
        unit = replace(mm.finish(), kind=meta.kind)
        if build is None and not any(
            isinstance(item, Theorem) for item in unit.lir_stmts
        ):
            raise ValueError("build_proof must emit a theorem with mm.p()")
        self._record(name, unit, coverage)

    def _record(self, name: str, unit: ProofUnitIR, coverage: ProofCoverage) -> None:
        symtab = self.interner.symbol_table()
        coverage_report = build_proof_coverage_report(
            unit=unit,
            symtab=symtab,
            coverage=coverage,
        )
        self.coverage_by_pkg[name] = coverage_report
        if not coverage_report.ok:
            raise ProofCoverageError(coverage_report)

        exports_dict: dict[str, int] = {}
        for sid in unit.exports:
            sym = symtab.get(sid)
            if sym is not None:
                exports_dict[sym.local_name] = sid
        # The syntax of an exported assertion is public too. In particular
        # prelude exports wi, but does not list the parentheses separately.
        # Never infer an assertion or a hypothesis export from its use.
        if self.installed or self.single_files:
            public_ids = set(unit.exports)
            for st in unit.lir_stmts:
                if isinstance(st, (Axiom, Theorem)) and st.label in public_ids:
                    for token in (st.typecode, *st.expr):
                        symbol = symtab[token]
                        if symbol.kind == "Const":
                            if (
                                exports_dict.setdefault(symbol.local_name, token)
                                != token
                            ):
                                raise ValueError(f"Ambiguous public syntax in {name}: {symbol.local_name}")
        self.exports_by_pkg[name] = exports_dict

        # Pre-check: LIR must not be empty to avoid emitting degenerate monoliths
        if not getattr(unit, "lir_stmts", None):
            raise ValueError(f"Build produced empty LIR for package '{name}'")
        self.lirs[name] = unit

    def verify_package(
        self, name: str, conformance_level: int = 0, *, compressed: bool = False
    ) -> None:
        """
        Verify a specific package using Transient Monolith strategy.
        """
        if name not in self.lirs:
            raise ValueError(f"Package {name} has not been built yet.")

        # 1. Identify dependencies
        chain = self._get_transitive_deps(name)
        chain.append(name)

        logger.info(f"Verifying {name} (monolith chain: {chain})...")

        # 2. Collect dependency units
        units = [self.lirs[n] for n in chain]

        # 3. Emit
        self.target_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{name}_full.compressed" if compressed else f"{name}_full"
        outfile = self.target_dir / f"{stem}.mm"
        mapfile = self.target_dir / f"{stem}.mm.map"
        namesfile = self.target_dir / f"{stem}.names.json"

        import json

        res = LinkerV1.link(
            units=units,
            origin_table=self.origin_table,
            interner=self.interner,
            conformance_level=conformance_level,
            compressed=compressed,
        )
        outfile.write_text(res.mm_text, encoding="utf-8")

        with open(mapfile, "w", encoding="utf-8") as f:
            map_data = {
                "format": "skfd-sourcemap-v1",
                "mappings": res.source_map.to_json(),
                "origins": res.ctx.origin_table.dump(root=self.root),
            }
            json.dump(map_data, f, indent=2)

        with open(namesfile, "w", encoding="utf-8") as f:
            json.dump(self.names.used_mappings(), f, indent=2, sort_keys=True)

        if self.installed or self.single_files:
            selected = [self.installed[n][1] for n in chain if n in self.installed]
            receipt = {
                "format": "skfd.link.v1",
                "target": name,
                "sha256": hashlib.sha256(outfile.read_bytes()).hexdigest(),
                "build_order": chain,
                "units": [asdict(m) for m in selected],
                "pin_differences": [
                    item for m in selected for item in pin_differences(m, selected)
                ],
            }
            (self.target_dir / f"{stem}.units.json").write_text(
                json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        logger.info(f"Generated verification monolith: {outfile} (Map: {mapfile})")

    def replay_source(self, package: str, label: str) -> ReplaySource:
        """Relocate only the requested theorem's RPN after a verifier rejection."""
        names = relocate(self.interner.symbol_table())
        for unit in [*self._get_transitive_deps(package), package]:
            for st in self.lirs[unit].lir_stmts:
                if isinstance(st, Theorem) and names[st.label] == label:
                    if st.compressed is not None:
                        raise ValueError("Imported compressed theorem has no authored flat replay")
                    return ReplaySource(
                        tuple(names[t] for t in (st.typecode, *st.expr)),
                        tuple(names[t] for t in st.proof),
                        self.origin_table.get(st.origin_ref),
                    )
        raise ValueError(f"no authored theorem for {label}")

    def coverage_report(self, name: str) -> ProofCoverageReport | None:
        return self.coverage_by_pkg.get(name)

    def _get_transitive_deps(self, root: str) -> list[str]:
        """Return list of dependencies in topological order (deps only)."""
        visited = set()
        result = []

        def visit(n: str):
            if n in visited:
                return
            visited.add(n)
            for dep in self.deps_graph.get(n, []):
                visit(dep)
            if n != root:
                result.append(n)

        # Iterate deps_graph[root] and visit
        for dep in self.deps_graph.get(root, []):
            visit(dep)

        return result
