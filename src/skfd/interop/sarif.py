"""SARIF 2.1.0 output for local review. No upload or writes to source files."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from skfd import __version__
from skfd.analysis import Site
from skfd.lint import PREVIEW, RULES
from skfd.lint.model import Observation

if TYPE_CHECKING:
    from .style import Analysis


def _location(root: Path, path: str, line: int) -> dict[str, object]:
    file = root / path
    artifact: dict[str, str]
    if file.is_relative_to(root) and ".." not in file.parts:
        artifact = {
            "uri": quote(file.relative_to(root).as_posix()),
            "uriBaseId": "SRCROOT",
        }
    else:
        artifact = {"uri": file.as_uri()}
    return {
        "physicalLocation": {
            "artifactLocation": artifact,
            "region": {"startLine": max(1, line)},
        }
    }


def sarif(a: Analysis) -> dict[str, object]:
    results: list[dict[str, object]] = []
    names = {r.code: r.name for r in (*RULES, *PREVIEW)}
    ids: set[str] = set()
    notes: list[dict[str, object]] = []
    for issue in a.issues:
        ids.add(issue.code)
        results.append(
            {
                "ruleId": issue.code,
                "level": "error",
                "message": {"text": issue.message},
                "locations": [_location(a.root, issue.path, issue.line)],
            }
        )
    for report in a.reports:
        for key, why in sorted(report.skipped.items()):
            notes.append(
                {
                    "level": "warning",
                    "message": {"text": f"{report.entry}: skipped {key} ({why})"},
                }
            )
        for f in report.findings:
            ids.add(f.code)
            text = f"{f.label}: {f.message}"
            record: dict[str, object] = {
                "ruleId": f.code,
                "level": "note",
                "locations": [_location(a.root, f.path, f.line)],
            }
            if report.delta:
                record["baselineState"] = "new"
            if f.related:
                text += " [Related statement](1)"
                record["relatedLocations"] = [
                    {"id": 1, **_location(a.root, f.related.path, f.related.line)}
                ]
            if isinstance(f, Observation):
                properties: dict[str, object] = {}
                if f.code == "RV026" and report.advice:
                    pair = (f.label, f.evidence["forbidden"])
                    advice = report.advice
                    conflict = next(
                        c for c in advice.conflicts if (c.target, c.forbidden) == pair
                    )
                    properties = {
                        "scope": advice.scope,
                        "firstHops": conflict.first_hops,
                        "guardedHelpers": conflict.guarded_helpers,
                        "truncated": advice.truncated,
                        "proposals": [
                            asdict(p) for p in advice.proposals if pair in p.resolves
                        ],
                        "rejected": [
                            asdict(r)
                            for r in advice.rejected
                            if r.site in conflict.sites
                        ],
                    }
                if "first_change" in f.evidence:
                    properties["firstChange"] = asdict(f)["evidence"]["first_change"]
                if properties:
                    record["properties"] = properties
                sites = f.evidence.get("path_sites")
                if (
                    isinstance(sites, tuple)
                    and sites
                    and all(isinstance(s, Site) for s in sites)
                ):
                    locations = [
                        {
                            "location": {
                                **_location(a.root, s.path, s.line),
                                "message": {"text": s.label},
                            }
                        }
                        for s in sites
                    ]
                    record["codeFlows"] = [
                        {
                            "message": {
                                "text": "Decoded dependency path, by declaration"
                            },
                            "threadFlows": [{"locations": locations}],
                        }
                    ]
            record["message"] = {"text": text}
            results.append(record)
    rules = [
        {"id": k, "shortDescription": {"text": names.get(k, k)}} for k in sorted(ids)
    ]
    return {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ProofScaffold",
                        "version": __version__,
                        "rules": rules,
                    }
                },
                "originalUriBaseIds": {
                    "SRCROOT": {"uri": a.root.as_uri().rstrip("/") + "/"}
                },
                "invocations": [
                    {
                        "executionSuccessful": not a.issues,
                        "toolExecutionNotifications": notes,
                    }
                ],
                "results": results,
            }
        ],
    }
