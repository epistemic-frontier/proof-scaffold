from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

from skfd.core.origin import OriginRecord
from skfd.driver.replay import ReplaySource, diagnose_compressed
from skfd.verifier import VerificationFailure, verify

COMMAND = [sys.executable, "-m", "skfd.verifier.mmverify"]
ORIGIN = OriginRecord("m", "theorem.py", 12)
DATA = b"""$c t u $.
a $a t $.
b $a u $.
${ h $e t $. use $a t $. $}
good $p t $=
  ( a )
  A
$.
target $p t $=
  ( b use )
  AB
$.
"""


@pytest.mark.parametrize("encoded_only", [True, False])
def test_replay_only_failed_theorem(tmp_path: Path, encoded_only: bool) -> None:
    path = tmp_path / "packed.mm"
    path.write_bytes(DATA)
    with pytest.raises(VerificationFailure) as failure:
        verify(COMMAND, path)
    labels = []

    def source(label: str) -> ReplaySource:
        labels.append(label)
        return ReplaySource(("t",), ("good" if encoded_only else "b", "use"), ORIGIN)

    report = diagnose_compressed(path, failure.value, COMMAND, source)
    assert labels == ["target"]
    assert report.kind == ("encoding" if encoded_only else "proof")
    assert report.declaration == ORIGIN
    assert report.sha256 == hashlib.sha256(DATA).hexdigest()
    assert Path(report.evidence).read_bytes() == path.read_bytes() == DATA
    replay = Path(report.evidence).with_name("normal.dev.mm").read_text()
    assert replay.count("$p") == 1 and "DEV_STUBBED" in replay
    if not encoded_only:
        assert report.step and (report.step.offset, report.step.rule) == (1, "use")


def test_unlocalized_failure_preserves_evidence(tmp_path: Path) -> None:
    path = tmp_path / "packed.mm"
    path.write_bytes(DATA)
    failure = VerificationFailure("failure", 1, "verifying good\ninput error")
    report = diagnose_compressed(
        path, failure, COMMAND, lambda _: pytest.fail("unexpected lookup")
    )
    assert report.kind == "artifact" and report.theorem is None
    assert Path(report.evidence).read_bytes() == DATA


def test_cli_runs_failed_compressed_artifact_and_keeps_failure_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import argparse
    import json
    from types import SimpleNamespace

    from skfd import cli

    class Driver:
        def __init__(self, root: Path, target: Path) -> None:
            self.lirs = {"pkg": object()}
            self.target = target

        def execute_all(self) -> None:
            pass

        def verify_package(
            self, name: str, conformance_level: int, *, compressed: bool
        ) -> None:
            assert compressed
            self.target.mkdir()
            (self.target / "pkg_full.compressed.mm").write_bytes(DATA)

        def coverage_report(self, name: str) -> None:
            return None

        def replay_source(self, name: str, label: str) -> ReplaySource:
            assert (name, label) == ("pkg", "target")
            return ReplaySource(("t",), ("good", "use"), ORIGIN)

    (tmp_path / "src").mkdir()
    monkeypatch.setattr(cli, "DriverRunner", Driver)
    monkeypatch.setattr(
        cli,
        "load_config",
        lambda _: SimpleNamespace(get_active_commands=lambda: [("mmverify", COMMAND)]),
    )
    args = argparse.Namespace(package="pkg", root=tmp_path, level=1, compressed=True)
    assert cli._cmd_verify(args) == 1
    report = json.loads(
        next(
            line
            for line in capsys.readouterr().err.splitlines()
            if line.startswith("{")
        )
    )
    assert report["kind"] == "encoding"
    assert Path(report["evidence"]).read_bytes() == DATA
