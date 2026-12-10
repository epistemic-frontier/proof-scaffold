"""Versioned JSON evidence from a completed workspace release verification."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile


from skfd.verifier.aggregate import VerifierResult
from skfd.verifier.axiom_audit import AuditCounts


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        for block in iter(lambda: reader.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_record(
    path: Path,
    *,
    base_sha256: str,
    edits: dict[str, tuple[str, ...]],
    data: bytes,
    rebuilt: bytes,
    compressed: bool,
    approved_axioms: str,
    expected_exports: str,
    forbidden: dict[str, frozenset[str]],
    counts: AuditCounts,
    results: list[VerifierResult],
    tool_hashes: dict[str, str],
) -> None:
    """Publish the complete record atomically, including on repeated verification."""
    record = {
        "schema": "proof-scaffold.workspace-verification.v1",
        "base_sha256": base_sha256,
        "committed_edits_sha256": hashlib.sha256(
            json.dumps(edits, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "encoding": "compressed" if compressed else "normal",
        "artifact_sha256": hashlib.sha256(data).hexdigest(),
        "artifact_bytes": len(data),
        "cold_rebuild_sha256": hashlib.sha256(rebuilt).hexdigest(),
        "audit": {
            "approved_axioms_sha256": hashlib.sha256(
                approved_axioms.encode()
            ).hexdigest(),
            "expected_exports_sha256": hashlib.sha256(
                expected_exports.encode()
            ).hexdigest(),
            "forbidden_dependencies": {
                root: sorted(labels) for root, labels in forbidden.items()
            },
            "axiom_frames": counts.axioms,
            "export_frames": counts.exports,
        },
        "python_version": sys.version.split()[0],
        "verifiers": {
            r.name: {
                "sha256": tool_hashes[r.name],
                "returncode": r.returncode,
            }
            for r in results
        },
    }
    payload = json.dumps(record, indent=2, sort_keys=True) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    output = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            output.write(payload.encode("utf-8"))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
