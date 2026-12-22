"""Rebind recorded candidate steps to newly verified link bytes. Linux only."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from contextlib import ExitStack, closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from skfd.proof.agent_handoff import Handoff
from skfd.proof.agent_handoff import publish as integrate

from . import backend, capture, installed
from . import link, unit_store
from .operations import selected
from skfd.kernel import using_kernel
from skfd.proof._operations import OperationAttempt

ROOT = Path(__file__).resolve().parents[3]
DEMO = ROOT / "examples" / "agent_team"


def candidate(operations: bool = False) -> None:
    request = json.loads(input())
    target = request["target"]
    with link.attach(
        link.Handle(**request["link"]), binding=request["task"].encode()
    ) as linked, unit_store.attach(unit_store.Handle(**request["ir"])) as view:
        if linked.digest() != request["pin"] or view.artifact != request["pin"]:
            raise ValueError("reader pin changed")
        previous = view.reader.find(target)
        session = view.sessions(request["pin"]).open(
            target, authoring=False, references=request["references"]
        )
        if session.environment_hash != request["environment"]:
            raise ValueError("environment mismatch")
        attempt = session.start_attempt()
        proof = request["proof"]
        attempt.replace_steps(0, len(session.proof_tokens), tuple(proof), revision=0)
        if attempt.check().status != "accepted_locally":
            raise ValueError("bad local candidate")
        if operations and (
            not isinstance(attempt, OperationAttempt)
            or attempt.last_check_backend != "native"
        ):
            raise ValueError("worker did not use the operations feature")
        attempt.rollback()
        print(json.dumps(dict(request["template"], proof=proof)), flush=True)
        if (
            input() != "retired"
            or linked.digest() != request["pin"]
            or view.reader.find(target) != previous
        ):
            raise ValueError("older mapping changed")


def run(
    root: Path, knife: Path, *, operations: bool = False, companion: bool = False
) -> dict[str, object]:
    task = json.loads((DEMO / "task.json").read_bytes())
    original = task["base_sha256"]
    source, _ = capture(backend(), DEMO, DEMO / task["base"], audit=False)
    if sha256(source.contents[0]).hexdigest() != original:
        raise ValueError("changed input")
    linked = link.native(source)
    pin = linked.digest()
    if original == pin:
        raise ValueError("expected an independent revision")
    task["base_sha256"] = pin
    host = Handoff.from_inputs(
        task,
        base=linked.artifact(),
        axioms=(DEMO / task["approved_axioms"]).read_bytes(),
        exports=(DEMO / task["expected_exports"]).read_bytes(),
    )
    artifact = host.verify(knife, root / "base-verification.json")
    if artifact != linked.artifact():
        raise ValueError("verified different base bytes")
    path = root / "base.mm"
    path.write_bytes(artifact)
    pinned, _ = capture(backend(), root, path, audit=False)
    responses = []
    old_rejected = 0
    with ExitStack() as processes, closing(unit_store.Store(1)) as store:
        unit = store.publish(pinned, expected=0).handle
        children = []
        rival = host.workspace.session(host.order[0]).start_attempt()
        if operations and not isinstance(rival, OperationAttempt):
            raise ValueError("coordinator did not use the operations feature")
        if rival.check().status != "accepted_locally":
            raise ValueError("unexpected sibling result")
        with link.publish(linked, binding=host.task_sha256.encode()) as image:
            for target in host.order:
                prior = json.loads(
                    (DEMO / "replay/responses" / f"{target}.json").read_bytes()
                )
                try:
                    host.apply(prior, commit=True)
                except ValueError as exc:
                    if "mismatched" not in str(exc):
                        raise
                    old_rejected += 1
                else:
                    raise ValueError("stale reply accepted")
                child = processes.enter_context(
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "benchmarks.project033.mm_frontend.link_workers",
                            "--child",
                            *(
                                ["--installed"]
                                if companion
                                else ["--operations"]
                                if operations
                                else []
                            ),
                        ],
                        pass_fds=(unit.fd, image.fd),
                        cwd=ROOT,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        text=True,
                    )
                )
                children.append(child)
                assert child.stdin
                request = dict(
                    target=target,
                    link=asdict(image),
                    ir=asdict(unit),
                    task=host.task_sha256,
                    pin=pin,
                    references=task["targets"][target],
                    environment=host.workspace.session(target).environment_hash,
                    proof=prior["proof"],
                    template=host.packet(target)["response_template"],
                )
                print(json.dumps(request), file=child.stdin, flush=True)
            for child in reversed(children):
                assert child.stdout
                reply = child.stdout.readline()
                if not reply:
                    raise ValueError("worker failed")
                responses.append(reply.encode())
        dest = root / "accepted"
        integrate(host, knife, dest, responses=responses)
        verified = json.loads((dest / "verification.json").read_bytes())
        final = verified["artifact_sha256"]
        if final != verified["cold_rebuild_sha256"] or final == pin:
            raise ValueError("incorrect integrated bytes")
        accepted, _ = capture(backend(), dest, dest / "artifact.mm", audit=False)
        second = store.publish(accepted, expected=1)
        with unit_store.attach(second.handle) as view:
            if view.artifact != final:
                raise ValueError("new revision mismatch")
        try:
            rival.commit(revision=0)
        except ValueError as exc:
            if "stale" not in str(exc):
                raise
        else:
            raise ValueError("competing session could commit")
        for child in children:
            assert child.stdin
            print("retired", file=child.stdin, flush=True)
    if any(c.returncode for c in children):
        raise ValueError("reader lost the pinned revision")
    return dict(
        source=original,
        base=pin,
        accepted=final,
        order=host.order,
        stale_replies=old_rejected,
        workers=len(children),
        stale_attempt_rejected=True,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--operations", action="store_true")
    mode.add_argument("--installed", action="store_true")
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    with ExitStack() as context:
        if args.installed:
            context.enter_context(installed())
            context.enter_context(using_kernel("native"))
        elif args.operations:
            context.enter_context(selected())
        if args.child:
            candidate(args.operations or args.installed)
        else:
            with TemporaryDirectory() as folder:
                print(
                    json.dumps(
                        run(
                            Path(folder).resolve(),
                            Path(os.environ["METAMATH_KNIFE"]),
                            operations=args.operations or args.installed,
                            companion=args.installed,
                        ),
                        sort_keys=True,
                    )
                )
