from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from skfd.cli import main


@pytest.fixture(autouse=True)
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SKFD_PATH", raising=False)


def test_mm_check_diff_write_preserves_comment_and_z(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = Path("db.mm")
    raw = b"$(  A   note\n   $[ missing.mm $]  $)\n$c  T $.  \nax $a T $.\ns $p  T $= ( ax ) AZ $. "
    path.write_bytes(raw)
    assert main(["lint", str(path)]) == 0
    assert main(["format", "--diff", str(path)]) == 1
    assert "+$c T $." in capsys.readouterr().out
    assert main(["format", "--check", str(path)]) == 1 and path.read_bytes() == raw
    assert main(["format", str(path)]) == 0
    assert path.read_bytes().startswith(
        b"$(  A   note\n   $[ missing.mm $]  $)\n$c T $.\n"
    )
    assert path.read_bytes().endswith(b"s $p T $= ( ax ) AZ $.\n")
    assert main(["format", "--check", str(path)]) == 0
    assert main(["verify", str(path), "--level", "1"]) == 0


@pytest.mark.parametrize(
    ("source", "code"),
    [
        ("$c T $.\na $p T $= ? $.", "MM004"),
        ("$c T $.\na $a T $. a $p T $= a $.", "MM002"),
        ("$c T $.\n${ a $e T $. $} t $p T $= a $.", "MM005"),
        ("$c T $.\nt $p T $= ( ) Z $.", "MM006"),
        ("$c T $.\n${", "MM003"),
        ("$c T $.\n$[ missing.mm $]", "MM001"),
        ("$c T $.\n$( unterminated", "MM001"),
    ],
)
def test_lint_structural_diagnostics(
    source: str, code: str, capsys: pytest.CaptureFixture[str]
) -> None:
    Path("bad.mm").write_text(source)
    assert main(["lint", "bad.mm", "--json"]) == 1
    record = json.loads(capsys.readouterr().out)
    assert not record["ok"] and any(
        d["code"] == code and "bad.mm" in d["path"] for d in record["diagnostics"]
    )
    assert Path("bad.mm").read_text() == source


def test_project_imports_and_format_only_reachable_sources(tmp_path: Path) -> None:
    Path("a.mm").write_text("$c T $. ax $a T $.")
    assert main(["install", "a.mm"]) == 0
    Path("pyproject.toml").write_text(
        '[project]\nname="b"\n[tool.skfd]\nentry="db.mm"\nbuild-dependencies=["a"]\n'
    )
    Path("db.mm").write_text("$[ part.mm $] $[ part.mm $]\n")
    Path("part.mm").write_text("res  $p T $= ax $.\n")
    Path("unused.mm").write_text("garbage")
    assert main(["lint"]) == 0
    assert main(["format"]) == 0
    assert Path("part.mm").read_text() == "res $p T $= ax $.\n"
    assert Path("unused.mm").read_text() == "garbage"
    assert main(["install", "."]) == 0
    assert main(["lint", "b"]) == 0
    assert main(["format", "--check", "b"]) == 0
    assert main(["format", "b"]) == 1
    Path("part.mm").write_text("res $p T $= missingperm $.\n")
    assert main(["lint"]) == 1
    Path("part.mm").write_text("res $p T $= ax $.\n")
    (tmp_path / ".skfd-packages/a/files/a.mm").write_text("different")
    assert main(["lint"]) == 1


def test_format_bad_file_writes_nothing_and_rejects_symlink() -> None:
    Path("a.mm").write_text("$c  T $.")
    Path("cycle.mm").write_text("$[ cycle.mm $]")
    assert main(["format", "a.mm", "cycle.mm"]) == 1
    assert Path("a.mm").read_text() == "$c  T $."
    Path("link.mm").symlink_to("a.mm")
    assert main(["format", "link.mm"]) == 1
    assert Path("a.mm").read_text() == "$c  T $."


def test_python_never_executes_and_checks_declared_imports(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("pyproject.toml").write_text(
        '[project]\nname="p"\n[tool.skfd]\nbuild-dependencies=["a"]\n'
    )
    script = Path("main.py")
    script.write_text(
        "raise Exception('should never run')\ndef build(ctx):\n    x=ctx.deps['b']\n"
    )
    assert main(["lint", "main.py", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["diagnostics"][0]["code"] == "PY002"
    assert main(["lint", "main.py", "--require", "b"]) == 0
    script.write_text("def build(ctx):\n    x=ctx.deps['a']\n")
    assert main(["lint", "main.py"]) == 0
    if shutil.which("ruff"):
        assert main(["format", "main.py", "--check"]) == 1
        assert main(["format", "main.py"]) == 0
        assert main(["format", "main.py", "--check"]) == 0
    script.write_text("def broken(:")
    assert main(["lint", "main.py"]) == 1


def test_mm_reflow_is_idempotent_preserves_tokens_and_verifies() -> None:
    source = Path("wrap.mm")
    original = b"$c statement $. ${ $( keep   me $) axiom $a statement $. result $p statement $= axiom $. $}\n"
    source.write_bytes(original)
    command = ["format", "--width", "32", "wrap.mm"]
    assert main(command) == 0
    assert source.read_bytes().split() == original.split()
    assert b"$( keep   me $)" in source.read_bytes()
    assert max(map(len, source.read_bytes().splitlines())) <= 32
    assert main(command + ["--check"]) == 0
    assert main(["verify", "wrap.mm"]) == 0
