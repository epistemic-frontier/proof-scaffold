"""Replay Project 030's pinned cold control in a fresh Python process."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from typing import ParamSpec, TypeVar
from unittest.mock import patch

from skfd.driver import runner
from skfd.driver.replay import diagnose_compressed
from skfd.verifier import VerificationFailure
from skfd.linker import api
from skfd.verifier.axiom_audit import audit_release

HERE = Path(__file__).resolve().parent
PINS = {
    "metamath-logic": "334e54b745ba54dab89e76ec1a59f8530cd923cc",
    "metamath-prelude": "9af1b7edf3a359f29e3d4bf33731f24ff1319057",
}
TARGET = "minimp-syllsimp"
HELPER = "mp2b"
DIGEST = "659ac5579e79b4897d97df583cdab323ebe9ff08ead1958353ca8aead033d21c"
P = ParamSpec("P")
T = TypeVar("T")


def measure(times: dict[str, float], name: str, fn: Callable[P, T]) -> Callable[P, T]:
    def measured(*args: P.args, **kwargs: P.kwargs) -> T:
        start = perf_counter()
        result = fn(*args, **kwargs)
        times[name] = times.get(name, 0.0) + perf_counter() - start
        return result

    return measured


def replay(
    root: Path,
    repositories: Path,
    knife: Path,
    *,
    budget_iset: Path | None = None,
    memory_profile: bool = False,
    compressed: bool = False,
    resident: bool = False,
    candidates: bool = False,
    schedule: bool = False,
    process_pool: bool = False,
    hot_path: bool = False,
) -> None:
    for name, revision in PINS.items():
        archive = root / f"{name}.tar"
        subprocess.run(
            ["git", "-C", repositories / name, "archive", "-o", archive, revision],
            check=True,
        )
        with tarfile.open(archive) as source:
            source.extractall(root / name, filter="data")
        sys.path.insert(0, str(root / name / "src"))

    times: dict[str, float] = {}
    driver = runner.DriverRunner(root, root / "output")
    with patch.object(
        runner,
        "load_build_module",
        measure(times, "load_build_modules", runner.load_build_module),
    ):
        measure(times, "discover_load_compile", driver.execute_all)()
    with patch.object(api, "emit_mm", measure(times, "emit_text", api.emit_mm)):
        measure(times, "link_emit_write", driver.verify_package)("metamath-logic", 1)

    artifact = driver.target_dir / "metamath-logic_full.mm"
    data = artifact.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != DIGEST:
        raise ValueError(f"unexpected cold-build digest: {digest}")
    text = data.decode("ascii")
    target = re.search(rf"^{TARGET} \$p (.*?) \$=\s+(.*?)\s+\$\.", text, re.M | re.S)
    if target is None:
        raise ValueError(f"missing target {TARGET}")
    proof = target[2].split()
    assertions = set(re.findall(r"^([\w.-]+) \$[ap] ", text, re.M))
    dependencies = sorted(assertions.intersection(proof))
    if len(proof) != 5117 or HELPER not in dependencies:
        raise ValueError("target proof or helper dependency changed")
    report = driver.coverage_report("metamath-logic")
    if (
        report is None
        or not report.has_declarations
        or report.declared_but_unemitted
        or not report.ok
    ):
        raise ValueError("incomplete proof coverage")
    axioms = (HERE / "axioms.policy").read_text()
    exports = (HERE / "exports.policy").read_text()
    counts = measure(times, "audit", audit_release)(
        text, axioms, expected_exports=exports
    )
    # Keep the statement and every axiom intact; drop only the final helper call.
    if proof[-1] != HELPER:
        raise ValueError("candidate trace expects a final mp2b application")
    bad = artifact.with_name("missing-final-helper.mm")
    bad.write_text(
        text[: target.start(2)] + target[2].rsplit(None, 1)[0] + text[target.end(2) :]
    )
    checks = {
        "mmverify": [sys.executable, "-m", "skfd.verifier.mmverify"],
        "knife": [str(knife), "--verify"],
    }
    for candidate, accepted in [(bad, False), (artifact, True)]:
        for name, command in checks.items():
            key = name if accepted else f"{name}_missing_final_helper"
            result = measure(times, key, subprocess.run)(
                [*command, str(candidate)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=120,
            )
            if (result.returncode == 0) != accepted or (
                not accepted and (result.returncode < 0 or TARGET not in result.stdout)
            ):
                raise RuntimeError(
                    f"{key}: unexpected result {result.returncode}: {result.stdout[-4000:]}"
                )
    comparison: dict[str, object] = {}
    if compressed or budget_iset is not None or memory_profile:
        measure(times, "compressed_link_emit_write", driver.verify_package)(
            "metamath-logic", 1, compressed=True
        )
        packed = artifact.with_suffix(".compressed.mm")
        packed_bytes = packed.read_bytes()
        packed_text = packed_bytes.decode("ascii")
        proof_field = re.compile(r"\$=\s+(.*?)\s+\$\.", re.S)
        bodies = proof_field.findall(packed_text)
        if not all(body.startswith("(") for body in bodies) or proof_field.sub(
            "$= $.", text
        ) != proof_field.sub("$= $.", packed_text):
            raise ValueError(
                "compressed proof syntax or declarations differ from control"
            )
        if audit_release(packed_text, axioms, expected_exports=exports) != counts:
            raise ValueError("compressed frame audit differs from control")
        # Append implicit hypothesis A after the completed target: an extra stack entry.
        start = packed_text.index(f"\n{TARGET} $p ")
        end = packed_text.index("$.", start)
        damaged = packed.with_name("extra-compressed-step.mm")
        damaged.write_text(packed_text[:end] + "A " + packed_text[end:])
        for name, command in checks.items():
            failure = subprocess.run(
                [*command, str(damaged)], capture_output=True, text=True, timeout=120
            )
            if failure.returncode <= 0 or TARGET not in failure.stdout + failure.stderr:
                raise RuntimeError(
                    f"{name} did not reject the damaged compressed target"
                )
            replay_report = measure(times, f"replay_{name}", diagnose_compressed)(
                damaged,
                VerificationFailure(
                    "rejected", failure.returncode, failure.stdout + failure.stderr
                ),
                command,
                lambda label: driver.replay_source("metamath-logic", label),
            )
            if (
                replay_report.kind != "encoding"
                or replay_report.theorem != TARGET
                or Path(replay_report.evidence).read_bytes() != damaged.read_bytes()
            ):
                raise RuntimeError(f"{name}: unexpected replay {replay_report}")
            measure(times, f"compressed_{name}", subprocess.run)(
                [*command, str(packed)],
                capture_output=True,
                text=True,
                check=True,
                timeout=120,
            )
        comparison["compressed"] = {
            "bytes": len(packed_bytes),
            "sha256": hashlib.sha256(packed_bytes).hexdigest(),
            "theorems": len(bodies),
        }
        if budget_iset is not None:
            from verifier_budget import check_budgets

            budget_report = check_budgets(artifact, DIGEST, packed, budget_iset, knife)
            comparison["verifier_budgets"] = budget_report
            if not budget_report["passed"]:
                raise RuntimeError(
                    f"verifier budget check failed: {json.dumps(budget_report)}"
                )
        if memory_profile:
            from verifier_budget import ISET_SHA256, PACKED_SHA256

            jobs = [
                ("link_normal", "link-normal", root, DIGEST),
                ("link_compressed", "link-compressed", root, PACKED_SHA256),
                ("formulas_normal", "formulas", artifact, DIGEST),
                ("formulas_compressed", "formulas", packed, PACKED_SHA256),
            ]
            if budget_iset is not None:
                jobs.append(("formulas_iset", "formulas", budget_iset, ISET_SHA256))
            comparison["memory_profile"] = {
                key: json.loads(
                    subprocess.check_output(
                        [
                            sys.executable,
                            str(HERE / "memory_profile.py"),
                            mode,
                            str(path),
                            expected,
                        ],
                        text=True,
                        timeout=300,
                    )
                )
                for key, mode, path, expected in jobs
            }
    if resident:
        from resident import compare

        comparison["resident"] = compare(data, digest, TARGET, knife, root)
    if candidates or schedule or process_pool or hot_path:
        from candidates import compare_candidates

        candidates_report = compare_candidates(
            data, digest, TARGET, target.span(2), knife, root
        )
        comparison["candidates"] = candidates_report
        if schedule:
            from scheduled import compare_scheduling

            comparison["scheduled"] = compare_scheduling(
                artifact, digest, TARGET, candidates_report["verdicts"]
            )
        if process_pool:
            from process_pool import compare_pool

            comparison["process_pool"] = compare_pool(
                artifact, digest, TARGET, candidates_report["verdicts"]
            )
        if hot_path:
            command = [sys.executable, str(HERE / "hot_path.py"), str(artifact)]
            comparison["hot_path"] = {
                "timing": json.loads(
                    subprocess.check_output(command, text=True, timeout=120)
                ),
                "profile": subprocess.check_output(
                    [*command, "--profile"], text=True, timeout=120
                ),
            }
    print(
        json.dumps(
            {
                **comparison,
                "target": TARGET,
                "helper": HELPER,
                "proof_steps": len(proof),
                "statement": target[1],
                "direct_assertions": dependencies,
                "sha256": digest,
                "bytes": len(data),
                "axiom_frames": counts.axioms,
                "export_frames": counts.exports,
                "declared": len(report.declared_labels),
                "coverage_emitted_labels": len(report.emitted_labels),
                "theorems": len(re.findall(r"^\S+ \$p ", text, re.M)),
                "source_revisions": PINS,
                "python": sys.version.split()[0],
                "system": platform.platform(),
                "cpu_count": os.cpu_count(),
                "knife_sha256": hashlib.sha256(knife.read_bytes()).hexdigest(),
                "mmverify_sha256": hashlib.sha256(
                    Path(api.__file__)
                    .parents[1]
                    .joinpath("verifier/mmverify.py")
                    .read_bytes()
                ).hexdigest(),
                "seconds": times,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "repositories",
        type=Path,
        help="directory containing both pinned Git repositories",
    )
    parser.add_argument("--knife", type=Path, required=True)
    parser.add_argument(
        "--resident", action="store_true", help="also replay the B/C candidate trace"
    )
    parser.add_argument(
        "--candidates",
        action="store_true",
        help="check distinct edits against both full verifiers",
    )
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="also check cancellation, bounded caching and memory",
    )
    parser.add_argument(
        "--process-pool",
        action="store_true",
        help="profile inline and spawned workers on distinct edits",
    )
    parser.add_argument(
        "--hot-path",
        action="store_true",
        help="profile serial replay and time it in a separate process",
    )
    parser.add_argument(
        "--compressed",
        action="store_true",
        help="also audit and verify compressed output",
    )
    parser.add_argument(
        "--budget-iset",
        type=Path,
        metavar="ISET.MM",
        help="also run the pinned Linux verifier resource checks (implies --compressed)",
    )
    parser.add_argument(
        "--memory-profile",
        action="store_true",
        help="measure Linux linker RSS and CPython verifier formula payloads in separate processes",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        replay(
            Path(tmp),
            args.repositories.resolve(),
            args.knife.resolve(),
            budget_iset=args.budget_iset,
            memory_profile=args.memory_profile,
            compressed=args.compressed,
            resident=args.resident,
            candidates=args.candidates,
            schedule=args.schedule,
            process_pool=args.process_pool,
            hot_path=args.hot_path,
        )
