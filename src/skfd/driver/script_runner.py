# skfd/driver/script_runner.py
from __future__ import annotations

import importlib
import importlib.util
import inspect
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from skfd.authoring.emit import emit_axioms, emit_lowered_lemmas
from skfd.authoring.parsing import wff
from skfd.builder_v2 import MMBuilderV2
from skfd.config import load_config
from skfd.core.lir import Theorem
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR
from skfd.linker.api import LinkerV1
from skfd.names import NameResolver
from skfd.proof.ir import ProofBuilder, ProofRuleShapeError
from skfd.proof.signature import SignatureCache
from skfd.verifier.aggregate import run_all, summarize

System = Any


def _discover_proof_functions(
    module: ModuleType,
) -> list[tuple[str, Callable[..., Any]]]:
    """Find all functions starting with 'prove_' in the module."""
    proofs = []
    for name, obj in inspect.getmembers(module):
        if name.startswith("prove_") and inspect.isfunction(obj):
            proofs.append((name, cast(Callable[..., Any], obj)))
    # Sort by line number to run in definition order
    proofs.sort(key=lambda x: x[1].__code__.co_firstlineno)
    return proofs


def _get_or_create_system(module: ModuleType) -> Any:
    """
    Get System instance.
    Strategy:
    1. Look for 'system' or 'sys' variable in module.
    2. Look for 'build()' or 'get_system()' function.
    3. Fallback: Default construction for logic.propositional.hilbert.
    """
    # 1. Variable
    if hasattr(module, "system"):
        return module.system
    if hasattr(module, "sys") and not isinstance(
        module.sys, ModuleType
    ):  # sys module check
        return module.sys

    # 2. Function
    if hasattr(module, "build") and callable(module.build):
        return module.build()
    if hasattr(module, "get_system") and callable(module.get_system):
        return module.get_system()

    # 3. Fallback
    try:
        mod = importlib.import_module("logic.propositional.hilbert")
        return mod.System.make(interner=SymbolInterner(), names=NameResolver())
    except Exception as err:
        # If logic package is missing, fallback to a minimal dummy system or raise clear error
        # Actually, for minimal scripts, we can construct a minimal System locally if needed
        # But usually this means PYTHONPATH is wrong or user didn't install logic package.
        # However, to be nice to standalone usage without the full logic repo:
        raise RuntimeError(
            "Could not auto-create System (metamath-logic module not found). "
            "Please ensure PYTHONPATH includes the logic package or define 'sys' in your script."
        ) from err


def _verify_unit(
    unit: ProofUnitIR,
    interner: SymbolInterner,
    origins: OriginTable,
    root: Path,
    script: Path,
) -> int:
    linked = LinkerV1.link(
        units=[unit], origin_table=origins, interner=interner, conformance_level=0
    )
    target = root / "target" / f"{script.stem}_script.mm"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(linked.mm_text, encoding="utf-8")

    commands = load_config(root).get_active_commands()
    if not commands:
        print("No configured verifier is available.", file=sys.stderr)
        return 1
    results = run_all(target, commands)
    print("\n" + "=" * 20 + " VERIFICATION SUMMARY " + "=" * 20)
    print(summarize(results))
    failures = [result for result in results if not result.passed]
    for failure in failures:
        print(f"\n❌ {failure.name} FAILED:\n{failure.output.strip()}")
    return 1 if failures else 0


def _verify_builder_script(
    build: Callable[[MMBuilderV2], None], script: Path, root: Path
) -> int:
    origins = OriginTable()
    mm = MMBuilderV2(
        interner=SymbolInterner(),
        origin_table=origins,
        names=NameResolver(),
        unit_id=script.stem,
        origin_module_id=script.stem,
    )
    build(mm)
    unit = mm.finish()
    if not any(isinstance(stmt, Theorem) for stmt in unit.lir_stmts):
        raise ValueError("build_proof must emit a theorem with mm.p()")
    return _verify_unit(unit, mm.interner, origins, root, script)


def verify_script(script_path: Path, project_root: Path | None = None) -> int:
    """
    Load a script, run proof functions, and verify results.
    """
    spec = importlib.util.spec_from_file_location("user_script", script_path)
    if spec is None or spec.loader is None:
        print(f"Error: Could not load script {script_path}", file=sys.stderr)
        return 1

    module = importlib.util.module_from_spec(spec)
    sys.modules["user_script"] = module

    try:
        # Same-size edits within one timestamp tick can reuse a stale .pyc.
        # Verify the current entry script, including its declared source encoding.
        code = compile(script_path.read_bytes(), str(script_path), "exec", dont_inherit=True)
        exec(code, module.__dict__)
    except Exception as e:
        print(f"Error executing script {script_path}: {e}", file=sys.stderr)
        if isinstance(e, ProofRuleShapeError):
            print(e.diag.to_json(), file=sys.stderr)
        return 1

    root_dir = project_root or Path.cwd()

    # Discover proofs
    proof_funcs = _discover_proof_functions(module)
    if not proof_funcs:
        build = getattr(module, "build_proof", None)
        if callable(build):
            try:
                return _verify_builder_script(build, script_path, root_dir)
            except Exception as e:
                print(f"Verification process failed: {e}", file=sys.stderr)
                return 1
        print(f"No 'prove_*' functions found in {script_path}")
        return 0

    print(f"Found {len(proof_funcs)} proof(s): {', '.join(n for n, _ in proof_funcs)}")

    # Setup System
    try:
        hs = _get_or_create_system(module)
    except Exception as e:
        print(f"Error initializing system: {e}", file=sys.stderr)
        return 1

    # ── Preload signature cache ──
    sig_cache = SignatureCache()
    try:
        mod = importlib.import_module("logic.propositional.hilbert.theorems")
        catalog = getattr(mod, "SETMM_TO_HILBERT_LEMMAS", {})
        if catalog:
            sig_cache.preload(catalog, hs)
            ProofBuilder._default_signature_cache = sig_cache
            print(f"Preloaded {len(sig_cache)} lemma signatures into cache")
    except Exception:
        pass  # Catalog not available; auto-matching disabled

    # Run Proofs
    proofs = []
    for name, func in proof_funcs:
        print(f"Running {name}...", end=" ", flush=True)
        try:
            # Inject sys if the function expects arguments
            sig = inspect.signature(func)
            if len(sig.parameters) > 0:
                p = func(hs)
            else:
                p = func()

            if p:
                proofs.append(p)
                print(f"OK ({p.name})")
            else:
                print("OK (No proof returned)")
        except Exception as e:
            print("FAIL")
            print(f"Error in {name}: {e}", file=sys.stderr)
            if isinstance(e, ProofRuleShapeError):
                print(e.diag.to_json(), file=sys.stderr)
            return 1

    if not proofs:
        print("No proof objects returned to verify.")
        return 1

    try:
        print(f"Emitting {len(proofs)} proofs to Metamath...", end=" ", flush=True)
        origin_table = OriginTable()
        names = NameResolver()
        mm = MMBuilderV2(
            interner=hs.interner,
            origin_table=origin_table,
            names=names,
            unit_id=script_path.stem,
            origin_module_id=script_path.stem,
        )

        wff_tc = mm.sym.const("wff")

        emit_axioms(mm, hs)

        def _emit_rule_skeleton() -> None:
            axioms = hs.compile_axioms()
            if "mp" in axioms:
                return

            compile_fn = getattr(hs, "compile", None)
            if compile_fn is None:
                compile_fn = getattr(hs, "_compile", None)
            if compile_fn is None:
                raise RuntimeError("System is missing compile()")

            wi_wff = compile_fn(wff("ph -> ps"), ctx="rule[wi]")
            wn_wff = compile_fn(wff("-. ph"), ctx="rule[wn]")
            wa_wff = compile_fn(wff("( ph /\\ ps )"), ctx="rule[wa]")
            phi_wff = compile_fn(wff("ph"), ctx="rule[mp.phi]")
            psi_wff = compile_fn(wff("ps"), ctx="rule[mp.psi]")
            imp_wff = compile_fn(wff("( ph -> ps )"), ctx="rule[mp.imp]")

            if "wi" not in axioms:
                mm.a(mm.sym.label("wi"), tc=wff_tc, expr=wi_wff.tokens)
            if "wn" not in axioms:
                mm.a(mm.sym.label("wn"), tc=wff_tc, expr=wn_wff.tokens)
            if "wa" not in axioms:
                mm.a(mm.sym.label("wa"), tc=wff_tc, expr=wa_wff.tokens)

            with mm.block():
                mm.e(mm.sym.label("mp.1"), tc=wff_tc, expr=phi_wff.tokens)
                mm.e(mm.sym.label("mp.2"), tc=wff_tc, expr=imp_wff.tokens)
                mm.a(mm.sym.label("mp"), tc=wff_tc, expr=psi_wff.tokens)

        _emit_rule_skeleton()

        compiled_axioms = hs.compile_axioms()
        reserved = {"wi", "wn", "wa", "mp"}

        def _refs(p: Any) -> set[str]:
            refs: set[str] = set()
            for st in getattr(p, "steps", ()):
                if getattr(st, "op", None) != "ref":
                    continue
                ref = getattr(st, "ref", None)
                if isinstance(ref, str) and ref:
                    refs.add(ref)
            return refs

        try:
            mod = importlib.import_module("logic.propositional.hilbert.theorems")
            cat = getattr(mod, "SETMM_TO_HILBERT_LEMMAS", {})
        except Exception:
            cat = {}

        queue: list[Any] = list(proofs)
        lemma_by_name: dict[str, Any] = {}
        while queue:
            p = queue.pop(0)
            lemma_name = getattr(p, "name", None)
            if not isinstance(lemma_name, str) or not lemma_name:
                continue
            if lemma_name in lemma_by_name:
                continue
            lemma_by_name[lemma_name] = p
            for ref in _refs(p):
                if ref in compiled_axioms or ref in reserved:
                    continue
                if ref in lemma_by_name:
                    continue
                ctor = cat.get(ref)
                if ctor is not None:
                    queue.append(ctor(hs))

        unresolved: set[str] = set()
        for p in lemma_by_name.values():
            for ref in _refs(p):
                if ref in compiled_axioms or ref in reserved or ref in lemma_by_name:
                    continue
                unresolved.add(ref)
        if unresolved:
            raise RuntimeError(f"unresolved lemma references: {sorted(unresolved)}")

        emit_lowered_lemmas(mm, hs, list(lemma_by_name.values()), label_ids=None)
        return _verify_unit(mm.finish(), hs.interner, origin_table, root_dir, script_path)

    except Exception as e:
        print(f"\nVerification process failed: {e}", file=sys.stderr)
        if isinstance(e, ProofRuleShapeError):
            print(e.diag.to_json(), file=sys.stderr)
        import traceback

        traceback.print_exc()
        return 1
