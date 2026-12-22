"""R23 complete differential and #5436 controls, separate from worker timings."""

from __future__ import annotations

import argparse
import json
from contextlib import ExitStack, closing
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from frontend_bench import split
from lint_cost import fixture, validate
from mm_frontend import Plan, backend, capture
from mm_frontend.unit import NONE, OPS, native
from mm_frontend.unit_image import Reader
from mm_frontend.unit_store import Store, attach
from resident_bench import FACTS
from static_probe import _AFTER, _BASE, _BEFORE

from skfd.interop.mm import IncludeGraph, iter_statements
from skfd.proof.slice import Contract, Hypothesis


def _inputs(corpus: Path, name: str) -> Plan:
    digest = {"before": _BEFORE, "after": _AFTER, "set": _BASE}[name]
    plan, _ = capture(backend(), corpus, corpus / f"{name}.mm", audit=False)
    if len(plan.paths) != 1 or sha256(plan.contents[0]).hexdigest() != digest:
        raise ValueError("input changed")
    return plan


def compare(plan: Plan, view: Reader) -> dict[str, object]:
    # Independent Python stream. No Rust row supplies a variable or scope to
    # the reference fold. Frame comparison includes slot labels and DV pairs.
    variables: set[str] = set()
    hyps: list[Hypothesis] = []
    groups: list[frozenset[str]] = []
    scopes: list[tuple[int, int, set[str]]] = []
    files = {p: i for i, p in enumerate(plan.paths)}
    stream = iter_statements(plan.paths[0], IncludeGraph(plan.root))
    anchors = sha256()
    frames = theorems = slots = pairs = 0
    for i, (path, line, label, op, body) in zip(range(view.rows), stream, strict=True):
        s = view.row(i)
        where = f"{path.name}:{line} {label}"
        if (
            s.source,
            s.line,
            OPS[s.op],
            s.ordinal,
            view.name(s.label) if s.label != NONE else "",
        ) != (files[path], line, op, i, label):
            raise ValueError(f"site or label at {where}")
        if op == "$p":
            j = body.index("$=")
            proof, body = body[j + 1 :], body[:j]
            code = ""
            if proof[0] == "(":
                k = proof.index(")")
                proof, code = proof[1:k], "".join(proof[k + 1 :])
            if view.references(s) != tuple(proof) or view.text(s.text, s.limit) != code:
                raise ValueError(f"proof at {where}")
            theorems += 1
        if view.formula(s) != tuple(body):
            raise ValueError(f"math string at {where}")
        if op == "${":
            scopes.append((len(hyps), len(groups), variables.copy()))
        elif op == "$}":
            h, d, variables = scopes.pop()
            del hyps[h:]
            del groups[d:]
        elif op == "$v":
            variables.update(body)
        elif op == "$d":
            groups.append(frozenset(body))
        elif op in ("$f", "$e"):
            hyps.append(Hypothesis(op, label, tuple(body)))
        elif op in ("$a", "$p"):
            expected = Contract.from_active(
                tuple(hyps),
                tuple(body),
                frozenset(variables),
                frozenset(),
                groups=groups,
            )
            actual = view.contract(i)
            pins = actual.anchors(label)
            if actual != expected or pins != expected.anchors(label):
                raise ValueError(f"contract at {where}")
            anchors.update(bytes.fromhex(pins.statement_hash + pins.contract_digest))
            frames += 1
            slots += len(actual.hypotheses)
            pairs += len(actual.disjoint)
    if scopes:
        raise ValueError("unbalanced reference")
    return dict(
        statements=view.rows,
        frames=frames,
        theorems=theorems,
        slots=slots,
        pairs=pairs,
        anchors_sha256=anchors.hexdigest(),
    )


def audit(corpus: Path) -> None:
    import tempfile

    base = None
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("set", "before", "after", "split"):
            if name == "split":
                root = Path(tmp).resolve()
                plan, _ = capture(
                    backend(), root, split(fixture(corpus, "warm"), root), audit=False
                )
            else:
                plan = _inputs(corpus, name)
            data = native(plan)
            result = compare(plan, Reader(data))
            if name == "set":
                base = result
            if name == "split" and result != base:
                raise ValueError("include layout changed contract or counts")
            print(
                json.dumps(
                    dict(
                        name=name,
                        plan=plan.identity(),
                        image_bytes=len(data),
                        image_sha256=sha256(data).hexdigest(),
                        **result,
                    ),
                    sort_keys=True,
                ),
                flush=True,
            )
            del data, plan


def project(corpus: Path) -> None:
    for name, case in [("set", "warm"), ("before", "seed"), ("after", "edit")]:
        path = corpus / f"{name}.mm"
        data = fixture(corpus, case)
        digest, payload = backend().project_frontend(str(path), data)
        if digest != FACTS[name]:
            raise ValueError("R18 projection changed")
        review = validate(path, case, 0, payload)
        print(
            json.dumps(
                dict(
                    facts_sha256=digest,
                    source_sha256=sha256(data).hexdigest(),
                    findings=review["findings"],
                    normalized_stdout_sha256=review["normalized_stdout_sha256"],
                    name=name,
                ),
                sort_keys=True,
            ),
            flush=True,
        )
        del data


def rss(key: str) -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(key + ":"):
            return int(line.split()[1])
    raise ValueError(key)


def history(corpus: Path, capacity: int, rounds: int) -> None:
    # Keep the first reader mapped throughout. The same entry name is used
    # on both sides of the edit. Capture cost is reported separately.
    from dataclasses import replace

    seen: dict[str, str] = {}
    with closing(Store(capacity)) as store, ExitStack() as held:
        for i in range(1 + 2 * rounds):
            name = "after" if i % 2 else "before"
            reset = Path("/proc/self/clear_refs")
            reset.write_text("5")
            start = perf_counter()
            plan = replace(_inputs(corpus, name), paths=(corpus / "book.mm",))
            captured = perf_counter()
            rev = store.publish(plan, expected=i)
            published = perf_counter()
            del plan
            if seen.setdefault(name, rev.handle.digest) != rev.handle.digest:
                raise ValueError("generation differs from first build")
            with attach(rev.handle) as view:
                if i == 0:
                    old = held.enter_context(attach(rev.handle))
                    old_row = old.reader.find("f1resrcmplf1dlem")
                    original = old.reader.row(old_row)
                row = view.reader.row(view.reader.find("f1resrcmplf1dlem"))
                if (row == original) != (i % 2 == 0) or old.reader.row(
                    old_row
                ) != original:
                    raise ValueError("wrong pinned site")
                if view.reader.rows != (250578 if i % 2 else 250573):
                    raise ValueError("wrong statement count")
                checked = perf_counter()
                print(
                    json.dumps(
                        dict(
                            step=i,
                            capacity=capacity,
                            digest=rev.handle.digest,
                            reused=rev.reused,
                            capture_s=captured - start,
                            publish_s=published - captured,
                            attach_s=checked - published,
                            rss_kib=rss("VmRSS"),
                            peak_kib=rss("VmHWM"),
                            total_s=checked - start,
                        ),
                        sort_keys=True,
                    ),
                    flush=True,
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument(
        "--task", choices=["audit", "project", "history"], default="audit"
    )
    parser.add_argument("--capacity", type=int, default=2)
    parser.add_argument("--rounds", type=int, default=16)
    args = parser.parse_args()
    corpus = args.corpus.resolve()
    if args.task == "audit":
        audit(corpus)
    elif args.task == "project":
        project(corpus)
    else:
        history(corpus, args.capacity, args.rounds)


if __name__ == "__main__":
    main()
