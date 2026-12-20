"""In-memory proof tools for a pinned stdio session. No client paths or commands."""

from __future__ import annotations

import base64
import hashlib
import json
from collections import OrderedDict
from dataclasses import asdict
from decimal import Decimal
from functools import cached_property
from typing import Literal, Protocol

from skfd.proof.cost import CostIndex
from skfd.proof.cost_advice import (
    Objective,
    RuleFamily,
    advise,
    assess,
    change,
    describe,
    impact,
    reuse_rule,
)
from skfd.proof.slice import TheoremSlice
from skfd.proof.witness import Witness
from .query import Index, Result

PROOF_NAMES = (
    "proof_profile",
    "proof_trace",
    "proof_rank",
    "proof_advise",
    "proof_reuse",
    "proof_check",
    "proof_extract",
    "proof_optimize",
    "proof_diff",
    "observer_cover",
    "witness_study",
    "witness_coherent",
    "witness_design",
    "proof_team",
    "proof_artifact",
)
_CHUNK = 24 * 1024
_MAX_CACHE = 192 * 1024 * 1024


class _Study(Protocol):
    def __call__(self, data: bytes, *, sha256: str | None) -> tuple[Result, bytes]: ...


def _exact(value: object) -> object:
    """Keep expanded proof costs exact in clients that parse JSON numbers as doubles."""
    if isinstance(value, int) and abs(value) >= 2**53:
        return format(Decimal(value), "f")
    if isinstance(value, (list, tuple)):
        return [_exact(item) for item in value]
    if isinstance(value, dict):
        return {key: _exact(item) for key, item in value.items()}
    return value


def _vector(v: list[int] | None) -> tuple[int, ...] | None:
    return None if v is None else tuple(v)


def _family(
    index: CostIndex,
    rules: list[str] | None,
    like: str | None,
    before: str | None = None,
) -> RuleFamily:
    if (like is None) == (rules is None):
        raise ValueError("Supply exactly one of rules and like")
    return (
        RuleFamily.discover(index, like, before=before)
        if like is not None
        else RuleFamily(index, tuple(rules or ()))
    )


class ProofQueries:
    def __init__(self, index: Index) -> None:
        self.index = index
        self.digest: str = index.meta["sha256"]
        self._files: OrderedDict[str, bytes] = OrderedDict()

    @cached_property
    def data(self) -> bytes:
        return self.index.source_bytes()

    @cached_property
    def costs(self) -> CostIndex:
        return CostIndex.read(self.data, sha256=self.digest)

    def _witness(self, spec: str | None) -> Witness | None:
        if spec is None:
            return None
        w = Witness.read(spec.encode())
        w.check(self.digest, self.index.ids.keys())
        return w

    def _save(self, data: bytes, kind: str) -> Result:
        if len(data) > _MAX_CACHE:
            raise ValueError("Artifact exceeds the session limit")
        key = hashlib.sha256(data).hexdigest()
        self._files[key] = data
        self._files.move_to_end(key)
        while len(self._files) > 16 or sum(map(len, self._files.values())) > _MAX_CACHE:
            self._files.popitem(last=False)
        result: Result = dict(kind=kind, sha256=key, bytes=len(data))
        if len(data) <= _CHUNK:
            result["text"] = data.decode()
        return result

    def _file(self, digest: str) -> bytes:
        if digest not in self._files:
            raise ValueError("Unknown or expired artifact on this snapshot")
        return self._files[digest]

    def proof_artifact(self, sha256: str, offset: int = 0) -> Result:
        """Read a generated artifact by digest. Decode each base64 chunk before concatenation. Offset counts bytes."""
        data = self._file(sha256)
        if offset > len(data):
            raise ValueError("Offset outside artifact")
        part = data[offset : offset + _CHUNK]
        end = offset + len(part)
        return dict(
            sha256=sha256,
            offset=offset,
            bytes=len(data),
            base64=base64.b64encode(part).decode("ascii"),
            next_offset=end if end < len(data) else None,
        )

    def bound_report(self, report: Result) -> Result:
        """Keep certificates retrievable even if the client truncates large messages."""
        report = {key: _exact(value) for key, value in report.items()}
        full = json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode()
        if len(full) <= 2 * _CHUNK:
            return report
        summary = {
            k: v
            for k, v in report.items()
            if isinstance(v, (str, bool, int, float, type(None)))
            or k in ("artifact", "study_artifact")
        }
        summary["report_artifact"] = self._save(full, "report.json")
        return summary

    def proof_profile(
        self,
        target: str,
        heights: list[int] | None = None,
        work: list[int] | None = None,
    ) -> Result:
        """Compute ordered premise multiplicities, height, expanded work and stored operations."""
        e = self.costs.entries[target]
        return dict(
            target=target,
            slots=e.slots,
            contract=e.contract.anchors(target).contract_digest,
            **describe(e.cost, _vector(heights), _vector(work)),
        )

    def proof_trace(
        self,
        target: str,
        labels: list[str] | None = None,
        single_reference: bool = False,
        limit: int = 20,
    ) -> Result:
        """Trace logical expansion from target. Overlapping contributions do not add."""
        from skfd.proof.multiplicity import trace

        return trace(
            self.data,
            target,
            labels=labels,
            single_reference=single_reference,
            limit=limit,
            sha256=self.digest,
        )

    def proof_rank(
        self,
        rules: list[str] | None = None,
        like: str | None = None,
        objective: Objective = "height",
        heights: list[int] | None = None,
        work: list[int] | None = None,
        spec: str | None = None,
    ) -> Result:
        """Rank same-contract rules. Give rules or like and optional skfd.witness.v1 JSON. Check applicability with proof_advise."""
        family = _family(self.costs, rules, like)
        order = family.rank(
            heights=_vector(heights),
            work=_vector(work),
            objective=objective,
            witness=self._witness(spec),
        )
        return dict(
            objective=objective,
            ranking=[
                dict(rule=k, **self.proof_profile(k, heights, work)) for k in order
            ],
        )

    def proof_advise(
        self,
        target: str,
        rules: list[str] | None = None,
        like: str | None = None,
        sketch: list[str] | None = None,
        objective: Objective = "height",
        heights: list[int] | None = None,
        work: list[int] | None = None,
        nonincrease: bool = False,
        spec: str | None = None,
    ) -> Result:
        """Select and check a local RPN proof with earlier rules or like. Optional sketch is an array of labels."""
        family = _family(self.costs, rules, like, target)
        x, y = _vector(heights), _vector(work)
        options = advise(
            self.costs,
            self.data,
            target,
            family.rules,
            sketch=None if sketch is None else tuple(sketch),
            heights=x,
            work=y,
            objective=objective,
            nonincrease=nonincrease,
            witness=self._witness(spec),
        )
        candidates = {
            name: dict(
                rpn=c.rpn,
                **describe(c.cost, x, y),
                vs_sketch=change(options["sketch"].cost, c.cost),
            )
            for name, c in options.items()
        }
        return dict(
            target=target,
            objective=objective,
            rules=family.rules,
            candidates=candidates or {"selected": None},
        )

    def proof_reuse(
        self,
        target: str,
        rules: list[str] | None = None,
        nonincrease: bool = False,
        spec: str | None = None,
    ) -> Result:
        """Find an earlier shorter one-call replacement and return the checked local RPN if available."""
        witness = self._witness(spec)
        helper = reuse_rule(
            self.costs, target, allowed=rules, nonincrease=nonincrease, witness=witness
        )
        report: Result = dict(target=target, helper=helper)
        if helper:
            candidate = advise(
                self.costs, self.data, target, (helper,), witness=witness
            )["selected"]
            report.update(
                rpn=candidate.rpn,
                vs_original=change(self.costs.entries[target].cost, candidate.cost),
                **describe(candidate.cost),
            )
        return report

    def proof_check(self, target: str, rpn: list[str]) -> Result:
        """Check normal proof labels against the target's ordered local frame, visibility and DV. No file edits."""
        env = TheoremSlice.for_authoring(
            self.data, target, verified_sha256=self.digest, references=rpn
        )
        proposal = assess(self.costs, env, tuple(rpn))
        return dict(
            target=target,
            status="accepted_locally",
            vs_original=change(self.costs.entries[target].cost, proposal.cost),
            **describe(proposal.cost),
        )

    def proof_extract(
        self,
        only: list[str] | None = None,
        protect: list[str] | None = None,
        endpoint: str | None = None,
        depth: int = 4,
        minimum: int | None = None,
        limit: int = 3,
        budget: int = 200,
        priority: Literal["operations", "multiplicity"] = "operations",
        max_premise_uses: int | None = None,
        shrink_bytes: bool = False,
        spec: str | None = None,
        align_roots: bool = False,
        infer_scopes: bool = False,
        orbit_lemmas: bool = False,
        lift_lemmas: bool = False,
        normal_lemmas: str | None = None,
        sync_lemmas: Literal["focused", "combined", "factor"] | None = None,
        rigidity_lemmas: Literal["guided", "all"] | None = None,
        observer_lemmas: bool = False,
    ) -> Result:
        """Mine helpers, charge calls and definitions, check inlining and return a verified candidate database."""
        from skfd.proof.extract import extract, default_minimum

        result = extract(
            self.data,
            sha256=self.digest,
            only=only,
            protect=protect or (),
            root=endpoint,
            depth=depth,
            minimum=minimum
            if minimum is not None
            else default_minimum(
                infer_scopes,
                orbit_lemmas,
                lift_lemmas,
                sync_lemmas,
                rigidity_lemmas,
                observer_lemmas,
            ),
            limit=limit,
            budget=budget,
            priority=priority,
            max_premise_uses=max_premise_uses,
            shrink_bytes=shrink_bytes,
            witness=self._witness(spec),
            align=align_roots,
            infer_scopes=infer_scopes,
            orbit_lemmas=orbit_lemmas,
            lift_lemmas=lift_lemmas,
            normal_lemmas=normal_lemmas,
            sync_lemmas=sync_lemmas,
            rigidity_lemmas=rigidity_lemmas,
            observer_lemmas=observer_lemmas,
        )
        return {**result.report, "artifact": self._save(result.data, "database.mm")}

    def proof_optimize(
        self,
        only: list[str] | None = None,
        prefix: str | None = None,
        endpoint: str | None = None,
        protect: list[str] | None = None,
        lock: list[str] | None = None,
        sharing: Literal["none", "logic", "all"] = "logic",
        max_sites: int = 4,
        max_helpers: int = 50,
        guard: Literal["uniform", "storage"] = "uniform",
        helper_prefix: str = "skopt",
    ) -> Result:
        """Discover hidden witnesses and ordered supports in ordinary proofs. Supply only or a project prefix. Reprice shared lemmas per plan and replay every caller."""
        from skfd.proof.optimize import optimize

        result = optimize(
            self.data,
            sha256=self.digest,
            only=only,
            prefix=prefix,
            endpoint=endpoint,
            protect=protect or (),
            lock=lock or (),
            sharing=sharing,
            max_sites=max_sites,
            max_helpers=max_helpers,
            guard=guard,
            helper_prefix=helper_prefix,
        )
        return {**result.report, "artifact": self._save(result.data, "database.mm")}

    def proof_diff(self, sha256: str, protect: list[str] | None = None) -> Result:
        """Recheck and compare an in-session candidate database against every original frame and caller."""
        after = CostIndex.read(self._file(sha256), sha256=sha256)
        return impact(self.costs, after, protect=protect or ())

    def observer_cover(self, spec: str) -> Result:
        """Analyze a finite observer model supplied as JSON text. Advisory only, independent of the proof database."""
        from skfd.proof.observer_input import inspect

        return {**inspect(spec.encode()), "snapshot_checked": False}

    def _study(self, study: tuple[Result, bytes]) -> Result:
        report, unit = study
        return {**report, "artifact": self._save(unit, "suffix.mm")}

    def witness_study(
        self,
        kind: Literal[
            "dual",
            "dual_lift",
            "lift",
            "sync",
            "rigidity",
            "observer",
            "reverse",
            "premises",
        ],
        endpoint: str = "rmfinal",
    ) -> Result:
        """Compile and recheck a bounded witness study. Dual results include the edited database and its separate study suffix."""
        if endpoint != "rmfinal" and kind != "rigidity":
            raise ValueError("endpoint only applies to rigidity")
        if kind in ("dual", "dual_lift"):
            from skfd.proof.dual import compile_duals

            pair = compile_duals(
                self.data, sha256=self.digest, lift_rules=kind == "dual_lift"
            )
            return {
                **pair.report,
                "artifact": self._save(pair.data, "database.mm"),
                "study_artifact": self._save(pair.study, "suffix.mm"),
            }
        if kind == "rigidity":
            from skfd.proof import rigidity_study

            return self._study(
                rigidity_study.study(self.data, sha256=self.digest, root=endpoint)
            )
        from skfd.proof import (
            lift_study,
            sync_study,
            observer_study,
            reverse_study,
            premise_reversal,
        )

        studies: dict[str, _Study] = {
            "lift": lift_study.study,
            "sync": sync_study.study,
            "observer": observer_study.study,
            "reverse": reverse_study.study,
            "premises": premise_reversal.study,
        }
        return self._study(studies[kind](self.data, sha256=self.digest))

    def witness_coherent(
        self,
        sources: list[str],
        mode: Literal["coordinates", "admissible", "action"] = "coordinates",
        encoding: Literal["rules", "polynomial", "factored"] = "rules",
        sharing: Literal["dag", "inline", "separate", "local-then-share"] = "dag",
        also_prove: list[str] | None = None,
        certificate: bool = False,
        premise_cost: int = 0,
    ) -> Result:
        """Search coherent lifts, price the shared proof DAG and verify the generated suffix."""
        from skfd.proof.coherent_study import study

        return self._study(
            study(
                self.data,
                tuple(sources),
                sha256=self.digest,
                mode=mode,
                encoding=encoding,
                sharing=sharing,
                also_prove=tuple(also_prove or ()),
                certificate=certificate,
                premise_cost=premise_cost,
            )
        )

    def witness_design(
        self,
        sources: list[str],
        forms: Literal["fixed", "all"] = "all",
        supports: Literal["first", "all"] = "all",
        cuts: Literal["roots", "nested", "patterns"] = "nested",
        also_prove: list[str] | None = None,
        pin: list[str] | None = None,
        action: bool = False,
        case_limit: int = 3000,
        certificate: bool = False,
        premise_cost: int = 0,
    ) -> Result:
        """Jointly search coordinates, expressions, minimal premise supports and shared lemmas. Verify all goals and return the suffix."""
        from skfd.proof.design_study import study

        return self._study(
            study(
                self.data,
                tuple(sources),
                sha256=self.digest,
                forms=forms,
                supports=supports,
                cuts=cuts,
                also_prove=tuple(also_prove or ()),
                pin=tuple(pin or ()),
                action=action,
                case_limit=case_limit,
                certificate=certificate,
                premise_cost=premise_cost,
            )
        )

    def proof_team(
        self,
        task: str,
        approved_axioms: str,
        expected_exports: str,
        responses: list[str] | None = None,
    ) -> Result:
        """Build Project 030 packets or check inline JSON replies in manifest order. Supply both policy texts. No workers, path resolution or knife."""
        from skfd.proof.agent_handoff import Handoff, _read, _string
        from skfd.verifier.axiom_audit import audit_release

        manifest = _read(task.encode(), "skfd.agent-task.v1")
        handoff = Handoff.from_inputs(
            manifest,
            base=self.data,
            axioms=approved_axioms.encode(),
            exports=expected_exports.encode(),
        )
        audit_release(
            self.data.decode(),
            approved_axioms,
            expected_exports=expected_exports,
            forbidden_dependencies=handoff.forbidden,
        )
        report: Result = dict(
            task_sha256=handoff.task_sha256, order=handoff.order, knife=False
        )
        replies = {}
        for raw in responses or ():
            response = _read(
                raw.encode(), "skfd.agent-response.v1", "skfd.agent-response.v2"
            )
            label = _string(response, "target")
            if label not in handoff.order or label in replies:
                raise ValueError("Duplicate or unassigned reply")
            replies[label] = response
        if not replies:
            return dict(
                report,
                status="packets",
                packets={k: handoff.packet(k) for k in handoff.order},
            )
        complete = len(replies) == len(handoff.order)
        checked = {
            k: handoff.apply(replies[k], commit=complete)
            for k in handoff.order
            if k in replies
        }
        report.update(checked_packets=checked)
        if not complete:
            return dict(report, status="accepted_locally")
        joined = handoff.workspace.emit_full()
        forbidden = {
            root: handoff.forbidden.get(root, set())
            | handoff.final_forbidden.get(root, set())
            for root in handoff.forbidden.keys() | handoff.final_forbidden.keys()
        }
        audit = audit_release(
            joined.decode(),
            approved_axioms,
            expected_exports=expected_exports,
            forbidden_dependencies=forbidden,
        )
        CostIndex.read(joined)
        return dict(
            report,
            status="integrated_preview",
            audit=asdict(audit),
            mmverify=True,
            artifact=self._save(joined, "database.mm"),
        )
