"""Replay bounded worker edits on Proof Lab's pinned Task 06 normal monolith."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from skfd.proof.agent_handoff import Handoff
from skfd.proof.integration import _statements

DIGEST = "c9b13c9a44c1b15219d3f79cccd949906652960363d72d0a420d69dd7b211756"
TARGETS = ("dc_parity_table", "dc_payer_bijection_table")
EXPORTS = {"mp2", "modus_tollens", "linearity", "five_hat_conclusion", *TARGETS}
CLI = [sys.executable, "-m", "skfd.proof.agent_handoff"]


def encoded(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def edit_offset(proof: tuple[str, ...], position: str) -> int:
    if position == "suffix":
        if not proof or proof[-1] != "pm3.2i":
            raise ValueError("final rule changed")
        return len(proof) - 1
    if position != "middle":
        raise ValueError("unknown edit position")
    # Earliest occurrence wins ties around the zero-based midpoint.
    return min(
        (i for i, rule in enumerate(proof) if rule == "pm3.2i"),
        key=lambda i: abs(i - len(proof) // 2),
    )


def deletion_control(
    data: bytes, target: str, proof: tuple[str, ...], offset: int
) -> bytes:
    # Only for the pinned ASCII, normal-RPN fixture; leave every other byte intact.
    match = re.search(
        rb"^" + re.escape(target.encode()) + rb" \$p [^$]+ \$=([^$]+)\$\.", data, re.M
    )
    if match is None or tuple(match[1].decode().split()) != proof:
        raise ValueError(f"cannot locate the pinned normal proof for {target}")
    token = list(re.finditer(rb"\S+", match[1]))[offset]
    start = match.start(1)
    return data[: start + token.start()] + data[start + token.end() :]


def run(
    artifact: Path,
    knife: Path,
    out: Path,
    position: str = "suffix",
    *,
    reuse_suffix: bool = False,
) -> None:
    data = artifact.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("expected the locked Proof Lab control")
    out.mkdir(parents=True, exist_ok=False)
    (out / "seed.mm").write_bytes(data)
    # Regression policies preserve the pinned control's frames. Governance
    # approval of an axiom set is a separate Proof Lab responsibility.
    axioms, exports = [], []
    for stmt in _statements(data.decode()):
        if stmt[1:2] == ["$p"]:
            split = stmt.index("$=")
            if stmt[0] in EXPORTS:
                exports.append(" ".join([stmt[0], "$a", *stmt[2:split], "$."]))
        elif stmt[1:2] == ["$a"]:
            axioms.append(" ".join(stmt))
        else:
            for policy in (axioms, exports):
                policy.append(" ".join(stmt))
    (out / "axioms.policy").write_text("\n".join(axioms))
    (out / "exports.policy").write_text("\n".join(exports))
    manifest = {
        "schema": "skfd.agent-task.v1",
        "base": "seed.mm",
        "base_sha256": DIGEST,
        "approved_axioms": "axioms.policy",
        "expected_exports": "exports.policy",
        "targets": {t: ["pm3.2i0"] for t in TARGETS},
    }
    task = out / "task.json"
    task.write_bytes(encoded(manifest))
    full = Handoff.load(task)
    offsets = {
        t: edit_offset(full.workspace.session(t).proof_tokens, position)
        for t in TARGETS
    }
    task.write_bytes(
        encoded(
            manifest
            | {"proof_windows": {t: [offsets[t], offsets[t] + 1] for t in TARGETS}}
        )
    )
    subprocess.run(
        [
            *CLI,
            "dispatch",
            str(task),
            "--out",
            str(out / "packets"),
            "--knife",
            str(knife),
        ],
        check=True,
    )
    results = {}
    replies = []
    for target in TARGETS:
        offset = offsets[target]
        packet = json.loads((out / "packets" / f"{target}.json").read_bytes())
        template = packet["response_template"]
        full_packet = full.packet(target)
        full_template = full_packet["response_template"]
        assert isinstance(full_template, dict)
        proof = full.workspace.session(target).proof_tokens
        attempts = []
        controls = []
        for steps in ([], ["pm3.2i0"]):
            fresh = full.workspace.session(target).start_attempt(reuse_prefix=False)
            fresh.replace_steps(offset, offset + 1, tuple(steps), revision=0)
            controls.append(fresh.check())
            fresh.rollback()
            attempts.append(
                template
                | {
                    "replace_steps": {
                        "start": offset,
                        "stop": offset + 1,
                        "steps": steps,
                    }
                }
            )
        elapsed, work = [], []
        with subprocess.Popen(
            [
                *CLI,
                "check-stream",
                str(task),
                target,
                *(["--reuse-suffix"] if reuse_suffix else []),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc:
            assert proc.stdin and proc.stdout
            for i in range(11):
                response = attempts[i % 2]
                start = perf_counter_ns()
                proc.stdin.write(encoded(response) + b"\n")
                proc.stdin.flush()
                feedback = json.loads(proc.stdout.readline())
                elapsed.append((perf_counter_ns() - start) / 1e6)
                expected = "accepted_locally" if i % 2 else "rejected"
                control = controls[i % 2]
                diag = asdict(control.diagnostic) if control.diagnostic else None
                if (
                    feedback["status"] != expected
                    or control.status != expected
                    or feedback["diagnostic"] != json.loads(encoded(diag))
                    or feedback["reused_steps"] + feedback["checked_steps"]
                    != control.checked_steps
                ):
                    raise ValueError(f"unexpected feedback: {feedback}")
                work.append(feedback["checked_steps"])
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("worker stream failed")
        path = out / f"{target}.json"
        path.write_bytes(encoded(attempts[1]))
        replies.append(str(path))
        rejected = out / f"{target}.deleted.mm"
        rejected.write_bytes(deletion_control(data, target, proof, offset))
        rejection_codes = {}
        for name, command in (
            ("mmverify", [sys.executable, "-m", "skfd.verifier.mmverify"]),
            ("knife", [str(knife), "--verify"]),
        ):
            completed = subprocess.run(
                [*command, str(rejected)], capture_output=True, timeout=120
            )
            if (
                completed.returncode <= 0
                or target.encode() not in completed.stdout + completed.stderr
            ):
                raise ValueError(f"{name} did not reject the deleted step in {target}")
            rejection_codes[name] = completed.returncode
        diagnostic = controls[0].diagnostic
        if diagnostic is None:
            raise ValueError("deletion must report a diagnostic")
        results[target] = {
            "proof_steps": len(proof),
            "edit_offset": offset,
            "full_deletion_rejection_codes": rejection_codes,
            "first_diagnostic": asdict(diagnostic),
            "replayed_prefix_steps": offset - (controls[0].checked_steps - work[0]),
            "checked_from_edit_to_diagnostic": controls[0].checked_steps - offset,
            "warm_rejected_median_ms": median(elapsed[2::2]),
            "warm_accepted_median_ms": median(elapsed[1::2]),
            "window_packet_bytes": len(encoded(packet)),
            "full_packet_bytes": len(encoded(full_packet)),
            "patch_response_bytes": path.stat().st_size,
            "full_response_bytes": len(
                encoded(
                    dict(
                        full_template,
                        proof=[*proof[:offset], "pm3.2i0", *proof[offset + 1 :]],
                    )
                )
            ),
            "reuse_suffix": reuse_suffix,
            "feedback_samples_ms": elapsed,
            "checked_steps_per_request": work,
            "first_feedback_ms": elapsed[0],
            "warm_median_ms": median(elapsed[1:]),
            "rejected_checked_steps": work[0],
            "accepted_checked_steps": work[1],
        }
    subprocess.run(
        [
            *CLI,
            "integrate",
            str(task),
            *reversed(replies),
            "--knife",
            str(knife),
            "--out",
            str(out / "final"),
        ],
        check=True,
    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("knife", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--position", choices=("suffix", "middle"), default="suffix")
    parser.add_argument("--reuse-suffix", action="store_true")
    args = parser.parse_args()
    run(
        args.artifact,
        args.knife,
        args.output,
        args.position,
        reuse_suffix=args.reuse_suffix,
    )
