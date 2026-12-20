"""Dispatch pinned theorem frames, check worker replies, and publish a verified batch."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from skfd.verifier.axiom_audit import policy_labels

from .scheduler import CandidateQueue, CandidateStepLimit
from .session import _ProofSplice, _validate_step_limit
from .workspace import ProofWorkspace


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _digest(value: object) -> str:
    return _sha(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _read(data: bytes, schema: str, *others: str) -> dict[str, object]:
    obj = json.loads(data, object_pairs_hook=_unique)
    if not isinstance(obj, dict) or obj.get("schema") not in (schema, *others):
        raise ValueError(f"expected {schema}")
    return obj


def _write(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def _string(obj: dict[str, object], key: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"expected nonempty string for {key}")
    return value


def _labels(value: object, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
        raise ValueError(f"expected array of labels for {field}")
    return tuple(value)


def _rules(obj: dict[str, object], key: str) -> dict[str, set[str]]:
    value = obj.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"expected mapping for {key}")
    return {name: set(_labels(labels, key)) for name, labels in value.items()}


def _sorted_rules(rules: dict[str, set[str]]) -> dict[str, list[str]]:
    return {name: sorted(labels) for name, labels in rules.items()}


def _bounds(start: object, stop: object, length: int) -> tuple[int, int]:
    if (
        type(start) is not int
        or type(stop) is not int
        or not 0 <= start <= stop <= length
    ):
        raise ValueError("invalid half-open RPN range")
    return start, stop


@dataclass
class Handoff:
    workspace: ProofWorkspace
    order: tuple[str, ...]
    task_sha256: str
    axioms: str
    exports: str
    required: dict[str, set[str]]
    excluded: dict[str, set[str]]
    forbidden: dict[str, set[str]]
    final_forbidden: dict[str, set[str]]
    windows: dict[str, tuple[int, int]]

    @classmethod
    def load(cls, path: Path) -> Handoff:
        task = _read(path.read_bytes(), "skfd.agent-task.v1")
        return cls.from_inputs(
            task,
            base=(path.parent / _string(task, "base")).read_bytes(),
            axioms=(path.parent / _string(task, "approved_axioms")).read_bytes(),
            exports=(path.parent / _string(task, "expected_exports")).read_bytes(),
        )

    @classmethod
    def from_inputs(
        cls, task: dict[str, object], *, base: bytes, axioms: bytes, exports: bytes
    ) -> Handoff:
        """Bind the original manifest to supplied bytes without resolving its paths."""
        if task.get("schema") != "skfd.agent-task.v1":
            raise ValueError("expected skfd.agent-task.v1")
        for name in ("base", "approved_axioms", "expected_exports"):
            _string(task, name)
        unknown = task.keys() - {
            "schema",
            "base",
            "base_sha256",
            "approved_axioms",
            "expected_exports",
            "targets",
            "commit_order",
            "proof_windows",
            "required_references",
            "forbidden_references",
            "forbidden_dependencies",
            "final_forbidden_dependencies",
        }
        if unknown:
            raise ValueError(f"unknown task fields: {sorted(unknown)}")
        helpers = _rules(task, "targets")
        if not helpers or any(
            not re.fullmatch(r"[A-Za-z0-9_.-]+", name) for name in helpers
        ):
            raise ValueError("expected theorem labels as targets")
        order = _labels(task.get("commit_order", sorted(helpers)), "commit_order")
        if len(order) != len(helpers) or set(order) != helpers.keys():
            raise ValueError(
                "commit_order must list each assigned theorem exactly once"
            )
        missing = helpers.keys() - policy_labels(exports.decode())
        if missing:
            raise ValueError(f"missing expected exports: {sorted(missing)}")
        required = _rules(task, "required_references")
        excluded = _rules(task, "forbidden_references")
        if (required.keys() | excluded.keys()) - helpers.keys():
            raise ValueError("reference constraints must name assigned targets")
        forbidden = _rules(task, "forbidden_dependencies")
        workspace = ProofWorkspace(
            base,
            verified_sha256=_string(task, "base_sha256"),
            helpers=helpers,
            forbidden_dependencies=forbidden,
        )
        windows = {}
        raw_windows = task.get("proof_windows", {})
        if not isinstance(raw_windows, dict) or raw_windows.keys() - helpers.keys():
            raise ValueError("proof_windows must map assigned targets to ranges")
        for target, window in raw_windows.items():
            if not isinstance(window, list) or len(window) != 2:
                raise ValueError("proof window requires [start, stop]")
            windows[target] = _bounds(
                window[0], window[1], len(workspace.session(target).proof_tokens)
            )
        for target in order:
            env = workspace.session(target).environment
            need, ban = required.get(target, set()), excluded.get(target, set())
            if need & ban or (need | ban) - env.imports.keys() - env.hypotheses.keys():
                raise ValueError(f"{target}: inconsistent direct reference constraints")
        return cls(
            workspace,
            order,
            _digest([task, _sha(axioms), _sha(exports)]),
            axioms.decode(),
            exports.decode(),
            required,
            excluded,
            forbidden,
            _rules(task, "final_forbidden_dependencies"),
            windows,
        )

    def packet(self, target: str) -> dict[str, object]:
        session = self.workspace.session(target)
        env = session.environment
        packet: dict[str, object] = {
            "schema": "skfd.agent-packet.v1",
            "target": target,
            "task_sha256": self.task_sha256,
            "base_sha256": env.digest,
            "anchors": {
                **asdict(session.anchors),
                "proof_hash": session.proof_hash,
                "environment_hash": session.environment_hash,
            },
            "current_proof": session.proof_tokens,
            "conclusion": env.conclusion,
            "constants": sorted(env.constants),
            "variables": sorted(env.variables),
            "disjoint": sorted(env.disjoint),
            "hypotheses": [asdict(h) for h in env.hypotheses.values()],
            "imports": {
                label: {
                    "hypotheses": [asdict(h) for h in frame.hypotheses],
                    "conclusion": frame.conclusion,
                    "disjoint": sorted(frame.disjoint),
                }
                for label, frame in env.imports.items()
            },
            "required_references": sorted(self.required.get(target, ())),
            "forbidden_references": sorted(self.excluded.get(target, ())),
            "forbidden_dependencies": _sorted_rules(self.forbidden),
            "final_forbidden_dependencies": _sorted_rules(self.final_forbidden),
        }
        if target in self.windows:
            start, stop = self.windows[target]
            del packet["current_proof"]
            packet.update(
                schema="skfd.agent-packet.v2",
                proof_length=len(session.proof_tokens),
                proof_window={
                    "start": start,
                    "stop": stop,
                    "steps": session.proof_tokens[start:stop],
                },
            )
            packet["response_template"] = {
                "schema": "skfd.agent-response.v2",
                "target": target,
                "base_sha256": env.digest,
                "packet_sha256": _digest(packet),
                "proof_hash": session.proof_hash,
                "replace_steps": {"start": start, "stop": stop, "steps": []},
            }
            return packet
        packet["response_template"] = {
            "schema": "skfd.agent-response.v1",
            "target": target,
            "base_sha256": env.digest,
            "packet_sha256": _digest(packet),
            "proof": [],
        }
        return packet

    def apply(self, response: dict[str, object], *, commit: bool) -> str:
        target = _string(response, "target")
        if target not in self.order:
            raise ValueError(f"unassigned target: {target}")
        template = self.packet(target)["response_template"]
        assert isinstance(template, dict)
        session = self.workspace.session(target)
        attempt = session.start_attempt()
        patch = self._validated_patch(target, response, template)
        revision = attempt.replace_steps(*patch, revision=0)
        result = attempt.check()
        if result.status != "accepted_locally":
            detail = asdict(result.diagnostic) if result.diagnostic else {}
            raise ValueError(f"{target}: {result.status}: {json.dumps(detail)}")
        if commit:
            attempt.commit(revision=revision)
        else:
            attempt.rollback()
        return _string(response, "packet_sha256")

    def _validated_patch(
        self,
        target: str,
        response: dict[str, object],
        template: dict[str, object],
    ) -> tuple[int, int, tuple[str, ...]]:
        if response.keys() != template.keys():
            raise ValueError(f"{target}: wrong response fields")
        for field in template.keys() - {"proof", "replace_steps"}:
            if response[field] != template[field]:
                raise ValueError(f"{target}: mismatched {field}")
        original = self.workspace.session(target).proof_tokens
        if "replace_steps" in template:
            patch = response["replace_steps"]
            if not isinstance(patch, dict) or patch.keys() != {
                "start",
                "stop",
                "steps",
            }:
                raise ValueError("expected replace_steps with start, stop and steps")
            start, stop = _bounds(patch["start"], patch["stop"], len(original))
            lo, hi = self.windows[target]
            if not lo <= start <= stop <= hi:
                raise ValueError("edit outside assigned proof window")
            steps = _labels(patch["steps"], "steps")
        else:
            start, stop = 0, len(original)
            steps = _labels(response["proof"], "proof")
        if steps == original[start:stop]:
            raise ValueError(f"{target}: unchanged proof")
        need, ban = self.required.get(target), self.excluded.get(target)
        if need or ban:
            present = set(_ProofSplice(original, start, stop, steps))
            missing = (need or set()).difference(present)
            banned = (ban or set()).intersection(present)
            if missing or banned:
                raise ValueError(
                    f"{target}: missing {sorted(missing)}, forbidden {sorted(banned)}"
                )
        return start, stop, steps

    def check_stream(
        self,
        target: str,
        *,
        reuse_suffix: bool = False,
        max_checked_steps: int | None = None,
        max_suspended: int = 0,
        compact_suspended: bool = False,
        show_backend: bool = False,
        resume_steps: int | None = None,
    ) -> None:
        _validate_step_limit(max_checked_steps)
        if max_suspended and not max_checked_steps:
            raise ValueError("resumable checking needs a positive step budget")
        _validate_step_limit(resume_steps)
        if resume_steps is None:
            resume_steps = max_checked_steps
        elif not resume_steps or not max_suspended:
            raise ValueError(
                "--resume-steps requires a positive allowance and a suspension slot"
            )
        if target not in self.order:
            raise ValueError(f"unassigned target: {target}")
        parent = self.workspace.session(target).start_attempt(reuse_suffix=reuse_suffix)
        if parent.check().status != "accepted_locally":
            raise ValueError(f"{target}: seed proof rejected")
        template = self.packet(target)["response_template"]
        assert isinstance(template, dict)
        queue = CandidateQueue(
            parent,
            revision=0,
            max_pending=1,
            cache_size=0,
            max_suspended=max_suspended,
            compact_suspended=compact_suspended,
        )
        tickets: dict[str, int] = {}
        try:
            for line in sys.stdin.buffer:
                feedback: dict[str, object]
                try:
                    response = _read(
                        line,
                        "skfd.agent-response.v1",
                        "skfd.agent-response.v2",
                        "skfd.stream-control.v1",
                    )
                    if response["schema"] == "skfd.stream-control.v1":
                        if set(response) != {"schema", "action", "token"} or response[
                            "action"
                        ] not in ("resume", "cancel"):
                            raise ValueError("invalid stream control")
                        token = _string(response, "token")
                        ticket = tickets.pop(token, None)
                        if ticket is None:
                            raise ValueError("unknown or expired continuation")
                        if response["action"] == "cancel":
                            queue.cancel(ticket)
                            feedback = {"target": target, "status": "cancelled"}
                        else:
                            resumed = queue.resume(
                                ticket, max_checked_steps=resume_steps
                            )
                            feedback = asdict(resumed.result)
                            if show_backend:
                                feedback["backend"] = resumed.backend
                    else:
                        patch = self._validated_patch(target, response, template)
                        queue.submit(*patch, max_checked_steps=max_checked_steps)
                        scheduled = queue.run_next()
                        assert scheduled is not None
                        feedback = asdict(scheduled.result)
                        if show_backend:
                            feedback["backend"] = scheduled.backend
                except CandidateStepLimit as limit:
                    feedback = {
                        "target": target,
                        "status": "step_limit",
                        "checked_steps": limit.checked_steps,
                        "next_offset": limit.next_offset,
                    }
                    if show_backend:
                        feedback["backend"] = "python"
                    if limit.resumable:
                        token = uuid4().hex
                        tickets[token] = limit.ticket
                        feedback["token"] = token
                except ValueError as error:
                    feedback = {
                        "target": target,
                        "status": "invalid_response",
                        "error": str(error),
                    }
                print(json.dumps(feedback), flush=True)
        finally:
            for ticket in tickets.values():
                queue.cancel(ticket)
            parent.rollback()

    def verify(self, knife: Path, record: Path, *, final: bool = False) -> bytes:
        return self.workspace.verify_full(
            knife=knife,
            approved_axioms=self.axioms,
            expected_exports=self.exports,
            record_path=record,
            final_forbidden_dependencies=self.final_forbidden if final else None,
        )


def run(args: argparse.Namespace) -> None:
    handoff = Handoff.load(args.task)
    if args.action == "check-stream":
        handoff.check_stream(
            args.target,
            reuse_suffix=args.reuse_suffix,
            show_backend=args.show_backend,
            max_checked_steps=args.max_checked_steps,
            max_suspended=args.max_suspended,
            compact_suspended=args.compact_suspended,
            resume_steps=args.resume_steps,
        )
        return
    if args.action == "check":
        response = _read(
            args.response.read_bytes(),
            "skfd.agent-response.v1",
            "skfd.agent-response.v2",
        )
        handoff.apply(response, commit=False)
        print(json.dumps({"target": response["target"], "status": "accepted_locally"}))
        return
    publish(
        handoff,
        args.knife,
        args.out,
        responses=(path.read_bytes() for path in args.responses)
        if args.action == "integrate"
        else None,
    )


def publish(
    handoff: Handoff,
    knife: Path,
    out: Path,
    *,
    responses: Iterable[bytes] | None = None,
) -> None:
    """Dispatch packets, or integrate the exact response bytes supplied by a host."""
    if out.exists() or out.is_symlink():
        raise ValueError(f"expected new output directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "output"
        stage.mkdir()
        base_record = stage / "evidence" / "base-verification.json"
        handoff.verify(knife, base_record)
        if responses is None:
            for target in handoff.order:
                _write(stage / f"{target}.json", handoff.packet(target))
        else:
            replies: dict[str, tuple[dict[str, object], bytes]] = {}
            for data in responses:
                reply = _read(data, "skfd.agent-response.v1", "skfd.agent-response.v2")
                target = _string(reply, "target")
                if target in replies:
                    raise ValueError(f"duplicate response for {target}")
                replies[target] = reply, data
            if replies.keys() != set(handoff.order):
                raise ValueError(
                    f"expected responses for {handoff.order}, received {sorted(replies)}"
                )
            assignments = []
            archive = stage / "responses"
            archive.mkdir()
            for target in handoff.order:
                reply, data = replies[target]
                packet_sha = handoff.apply(reply, commit=True)
                (archive / f"{target}.json").write_bytes(data)
                assignments.append(
                    {
                        "target": target,
                        "packet_sha256": packet_sha,
                        "response_sha256": _sha(data),
                    }
                )
            record = stage / "verification.json"
            artifact = handoff.verify(knife, record, final=True)
            (stage / "artifact.mm").write_bytes(artifact)
            _write(
                stage / "handoff.json",
                {
                    "schema": "skfd.agent-handoff.v1",
                    "task_sha256": handoff.task_sha256,
                    "commit_order": handoff.order,
                    "assignments": assignments,
                    "artifact_sha256": _sha(artifact),
                    "verification_sha256": _sha(record.read_bytes()),
                },
            )
        stage.rename(out)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("dispatch", "check", "check-stream", "integrate"):
        sub = commands.add_parser(action)
        sub.add_argument("task", type=Path)
        if action == "check-stream":
            sub.add_argument("target")
            sub.add_argument(
                "--show-backend",
                action="store_true",
                help="include the checker used in candidate verdicts",
            )
            sub.add_argument(
                "--compact-suspended",
                action="store_true",
                help="store partial edits against the shared parent while suspended; rebuild their tuple on resume",
            )
            sub.add_argument(
                "--resume-steps",
                type=int,
                metavar="N",
                help="executed RPN step limit for each continuation (default: initial step limit)",
            )
            sub.add_argument(
                "--max-suspended",
                type=int,
                default=0,
                metavar="N",
                help="retain up to N budget-limited candidates for continuation",
            )
            sub.add_argument(
                "--max-checked-steps",
                type=int,
                metavar="N",
                help="limit executed RPN steps per candidate (default: unlimited)",
            )
            sub.add_argument(
                "--reuse-suffix",
                action="store_true",
                help="reuse a closed unchanged tail after stack convergence",
            )
        elif action == "check":
            sub.add_argument("response", type=Path)
        else:
            sub.add_argument("--knife", required=True, type=Path)
            sub.add_argument("--out", required=True, type=Path)
        if action == "integrate":
            sub.add_argument("responses", nargs="+", type=Path)
    run(parser.parse_args(argv))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
