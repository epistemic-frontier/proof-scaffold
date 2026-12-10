"""Dispatch pinned theorem frames, check worker replies, and publish a verified batch."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from skfd.verifier.axiom_audit import policy_labels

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


def _read(data: bytes, schema: str) -> dict[str, object]:
    obj = json.loads(data, object_pairs_hook=_unique)
    if not isinstance(obj, dict) or obj.get("schema") != schema:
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

    @classmethod
    def load(cls, path: Path) -> Handoff:
        task = _read(path.read_bytes(), "skfd.agent-task.v1")
        unknown = task.keys() - {
            "schema",
            "base",
            "base_sha256",
            "approved_axioms",
            "expected_exports",
            "targets",
            "commit_order",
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
        axioms = (path.parent / _string(task, "approved_axioms")).read_bytes()
        exports = (path.parent / _string(task, "expected_exports")).read_bytes()
        missing = helpers.keys() - policy_labels(exports.decode())
        if missing:
            raise ValueError(f"missing expected exports: {sorted(missing)}")
        required = _rules(task, "required_references")
        excluded = _rules(task, "forbidden_references")
        if (required.keys() | excluded.keys()) - helpers.keys():
            raise ValueError("reference constraints must name assigned targets")
        forbidden = _rules(task, "forbidden_dependencies")
        workspace = ProofWorkspace(
            (path.parent / _string(task, "base")).read_bytes(),
            verified_sha256=_string(task, "base_sha256"),
            helpers=helpers,
            forbidden_dependencies=forbidden,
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
        if response.keys() != template.keys():
            raise ValueError(f"{target}: wrong response fields")
        for field in ("schema", "base_sha256", "packet_sha256"):
            if response[field] != template[field]:
                raise ValueError(f"{target}: mismatched {field}")
        proof = _labels(response["proof"], "proof")
        session = self.workspace.session(target)
        if proof == session.proof_tokens:
            raise ValueError(f"{target}: unchanged proof")
        missing = self.required.get(target, set()).difference(proof)
        banned = self.excluded.get(target, set()).intersection(proof)
        if missing or banned:
            raise ValueError(
                f"{target}: missing {sorted(missing)}, forbidden {sorted(banned)}"
            )
        attempt = session.start_attempt()
        revision = attempt.replace_steps(
            0, len(session.proof_tokens), proof, revision=0
        )
        result = attempt.check()
        if result.status != "accepted_locally":
            detail = asdict(result.diagnostic) if result.diagnostic else {}
            raise ValueError(f"{target}: {result.status}: {json.dumps(detail)}")
        if commit:
            attempt.commit(revision=revision)
        else:
            attempt.rollback()
        return _string(response, "packet_sha256")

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
    if args.action == "check":
        response = _read(args.response.read_bytes(), "skfd.agent-response.v1")
        handoff.apply(response, commit=False)
        print(json.dumps({"target": response["target"], "status": "accepted_locally"}))
        return
    out: Path = args.out
    if out.exists() or out.is_symlink():
        raise ValueError(f"expected new output directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "output"
        stage.mkdir()
        base_record = stage / "evidence" / "base-verification.json"
        handoff.verify(args.knife, base_record)
        if args.action == "dispatch":
            for target in handoff.order:
                _write(stage / f"{target}.json", handoff.packet(target))
        else:
            replies: dict[str, tuple[dict[str, object], bytes]] = {}
            for path in args.responses:
                data = path.read_bytes()
                reply = _read(data, "skfd.agent-response.v1")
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
            artifact = handoff.verify(args.knife, record, final=True)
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
    for action in ("dispatch", "check", "integrate"):
        sub = commands.add_parser(action)
        sub.add_argument("task", type=Path)
        if action == "check":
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
