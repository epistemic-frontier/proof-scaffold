from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from pathlib import Path


def _run_cli(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "skfd.cli", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def test_init_package_mode(tmp_path: Path) -> None:
    res = _run_cli(tmp_path, "init-pkg", "demo-pkg")
    assert res.returncode == 0, (res.stdout, res.stderr)

    root = tmp_path
    skfd_text = (root / ".skfd").read_text(encoding="utf-8")
    assert "active = ['mmverify']" in skfd_text
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["requires-python"] == ">=3.11"
    assert (root / "src" / "demo_pkg" / "__init__.py").exists()
    build_py = root / "src" / "demo_pkg" / "build.py"
    assert build_py.exists()
    assert "def build(ctx" in build_py.read_text(encoding="utf-8")

    verify = _run_cli(tmp_path, "verify", "demo-pkg")
    assert verify.returncode == 0, (verify.stdout, verify.stderr)


def test_init_proof_mode(tmp_path: Path) -> None:
    res = _run_cli(tmp_path, "init-proof", "demo-proof.py")
    assert res.returncode == 0, (res.stdout, res.stderr)

    root = tmp_path
    skfd_text = (root / ".skfd").read_text(encoding="utf-8")
    assert "active = ['mmverify']" in skfd_text
    proof_py = root / "demo-proof.py"
    assert proof_py.exists()
    stamp = proof_py.stat().st_mtime_ns
    verify = _run_cli(tmp_path, "verify", proof_py.name)
    assert verify.returncode == 0, (verify.stdout, verify.stderr)
    assert "mmverify  OK  rc=0" in verify.stdout
    artifact = (tmp_path / "target" / "demo-proof_script.mm").read_text()
    assert "even-two $p |- Even S S 0 $=" in " ".join(artifact.split())

    # Swapping the two premises keeps the labels visible and the proof length
    # unchanged. The verifier must reject the resulting rule application.
    source = proof_py.read_text(encoding="utf-8")
    proof_py.write_text(
        source.replace("[nat_zero, even_zero, even_step]", "[even_zero, nat_zero, even_step]"),
        encoding="utf-8",
    )
    os.utime(proof_py, ns=(stamp, stamp))
    rejected = _run_cli(tmp_path, "verify", proof_py.name)
    assert rejected.returncode == 1, (rejected.stdout, rejected.stderr)
    assert "mmverify  FAIL" in rejected.stdout
