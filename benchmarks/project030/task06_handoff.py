"""Replay bounded worker edits on Proof Lab's pinned Task 06 normal monolith."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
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


def run(artifact: Path, knife: Path, out: Path) -> None:
    data = artifact.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("expected the locked Proof Lab control")
    out.mkdir(parents=True, exist_ok=False)
    (out / "seed.mm").write_bytes(data)
    # Regression policies preserve the pinned control's frames. Governance
    # approval of an axiom set is a separate Proof Lab responsibility.
    axioms, exports = [], []
    lengths = {}
    for stmt in _statements(data.decode()):
        if stmt[1:2] == ["$p"]:
            split = stmt.index("$=")
            if stmt[0] in EXPORTS:
                exports.append(" ".join([stmt[0], "$a", *stmt[2:split], "$."]))
            if stmt[0] in TARGETS:
                if stmt[-2] != "pm3.2i":
                    raise ValueError("final rule changed")
                lengths[stmt[0]] = len(stmt) - split - 2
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
    task.write_bytes(
        encoded(
            manifest
            | {"proof_windows": {t: [lengths[t] - 1, lengths[t]] for t in TARGETS}}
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
        n = lengths[target]
        packet = json.loads((out / "packets" / f"{target}.json").read_bytes())
        template = packet["response_template"]
        full_packet = full.packet(target)
        full_template = full_packet["response_template"]
        assert isinstance(full_template, dict)
        proof = full.workspace.session(target).proof_tokens
        attempts = []
        for steps in ([], ["pm3.2i0"]):
            attempts.append(
                template
                | {"replace_steps": {"start": n - 1, "stop": n, "steps": steps}}
            )
        elapsed, work = [], []
        with subprocess.Popen(
            [*CLI, "check-stream", str(task), target],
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
                if feedback["status"] != expected or (
                    not i % 2 and feedback["diagnostic"]["code"] != "final_stack_size"
                ):
                    raise ValueError(f"unexpected feedback: {feedback}")
                work.append(feedback["checked_steps"])
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("worker stream failed")
        path = out / f"{target}.json"
        path.write_bytes(encoded(attempts[1]))
        replies.append(str(path))
        results[target] = {
            "proof_steps": n,
            "window_packet_bytes": len(encoded(packet)),
            "full_packet_bytes": len(encoded(full_packet)),
            "patch_response_bytes": path.stat().st_size,
            "full_response_bytes": len(
                encoded(dict(full_template, proof=[*proof[:-1], "pm3.2i0"]))
            ),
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
    args = parser.parse_args()
    run(args.artifact, args.knife, args.output)
