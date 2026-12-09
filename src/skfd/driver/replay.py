"""Failure-only diagnostics for the package driver's compressed monolith."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from skfd.core.origin import OriginRecord
from skfd.proof.session import Diagnostic, ProofSession
from skfd.proof.slice import TheoremSlice
from skfd.verifier import VerificationFailure


@dataclass(frozen=True)
class ReplaySource:
    conclusion: tuple[str, ...]
    proof: tuple[str, ...]
    declaration: OriginRecord | None = None


@dataclass(frozen=True)
class ReplayReport:
    kind: Literal["artifact", "encoding", "proof"]
    sha256: str
    evidence: str
    reason: str
    theorem: str | None = None
    declaration: OriginRecord | None = None
    step: Diagnostic | None = None


def _theorem(output: str, path: Path, text: str) -> str | None:
    """Resolve the first verifier error to an emitted theorem, never a nearby label."""
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)
    location = re.search(r"^\?Error at line (\d+):", output, re.M)
    if location:
        line = int(location[1])
    else:
        location = re.search(r"^\s*--> (.+):(\d+):\d+\s*$", output, re.M)
        if not location or Path(location[1]).resolve() != path.resolve():
            return None
        line = int(location[2])
    lines = text.splitlines()
    if not 1 <= line <= len(lines):
        return None
    for index in range(line - 1, -1, -1):
        row = lines[index]
        header = re.fullmatch(r"([\w.\-]+) \$p .*? \$=(?: .*)?", row)
        if header:
            return header[1]
        if index == line - 1 and row == "$.":
            continue
        if not row.startswith("  "):
            break
    return None


def diagnose_compressed(
    path: Path,
    failure: VerificationFailure | subprocess.TimeoutExpired | OSError,
    command: list[str],
    source_for: Callable[[str], ReplaySource],
    *,
    timeout_sec: int = 60,
    evidence_dir: Path | None = None,
) -> ReplayReport:
    """Replay only the localized theorem with the verifier that rejected the artifact."""
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    parent = path.parent if evidence_dir is None else evidence_dir
    parent.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="failed-", dir=parent))
    preserved = directory / "rejected.compressed.mm"
    preserved.write_bytes(data)
    target = None
    try:
        if isinstance(failure, subprocess.TimeoutExpired):
            raise ValueError("verifier timed out before a completed rejection")
        if isinstance(failure, OSError):
            raise failure
        if failure.returncode <= 0:
            raise ValueError("verifier terminated without a proof rejection")
        target = _theorem(failure.output, path, data.decode("utf-8"))
        if target is None:
            raise ValueError("no theorem at verifier error location")
        source = source_for(target)
        env = TheoremSlice.for_compressed_replay(data, target, source.proof)
        if env.conclusion != source.conclusion:
            raise ValueError("emitted theorem statement differs from source")
        replay = directory / "normal.dev.mm"
        body = env.dev_text(source.proof)
        replay.write_text(body, encoding="utf-8")
        result = subprocess.run(
            [*command, str(replay)], capture_output=True, text=True, timeout=timeout_sec
        )
        if result.returncode == 0:
            return ReplayReport(
                "encoding",
                digest,
                str(preserved),
                "normal replay passed",
                target,
                source.declaration,
            )
        output = result.stdout + "\n" + result.stderr
        if result.returncode < 0 or _theorem(output, replay, body) != target:
            raise ValueError("normal replay did not report a rejection at the target")
        check = ProofSession(env).start_attempt(reuse_prefix=False).check()
        return ReplayReport(
            "proof",
            digest,
            str(preserved),
            "normal replay rejected",
            target,
            source.declaration,
            check.diagnostic,
        )
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        return ReplayReport("artifact", digest, str(preserved), str(exc), target)
