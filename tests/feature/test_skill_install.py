from __future__ import annotations

from pathlib import Path

import pytest

from skfd.cli import main

NAME = "proofscaffold-prove"
SOURCE = Path(__file__).resolve().parents[2] / ".agents" / "skills" / NAME


@pytest.mark.parametrize("host,folder", [("codex", ".agents"), ("claude", ".claude")])
def test_install_project_and_user_skill(
    host: str, folder: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    personal = tmp_path / "user"
    project.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setattr(Path, "home", lambda: personal)
    args = ["skill", "install", "--host", host]
    assert main(args) == 0
    assert not personal.exists()
    assert main([*args, "--user"]) == 0
    for root in (project, personal):
        dest = root / folder / "skills" / NAME
        expected = {p.relative_to(SOURCE): p.read_bytes() for p in SOURCE.rglob("*.md")}
        assert {
            p.relative_to(dest): p.read_bytes() for p in dest.rglob("*.md")
        } == expected
        assert not (dest / "SKILL.md").is_symlink()


def test_existing_install_and_local_edits(tmp_path: Path) -> None:
    args = ["--root", str(tmp_path), "skill", "install"]
    dest = tmp_path / ".agents" / "skills" / NAME
    assert main(args) == 0
    assert main(args) == 0
    local = dest / "SKILL.md"
    local.write_text("project instructions")
    extra = dest / "notes.md"
    extra.write_text("keep me")
    assert main(args) == 1
    assert local.read_text() == "project instructions"
    assert main([*args, "--force"]) == 0
    assert local.read_bytes() == (SOURCE / "SKILL.md").read_bytes()
    assert extra.read_text() == "keep me"


def test_conflict_in_a_reference_preserves_other_pages(tmp_path: Path) -> None:
    args = ["--root", str(tmp_path), "skill", "install"]
    dest = tmp_path / ".agents" / "skills" / NAME
    refs = dest / "references"
    refs.mkdir(parents=True)
    outside = tmp_path / "personal.md"
    outside.write_text("locally maintained")
    (refs / "worker.md").symlink_to(outside)
    assert main([*args, "--force"]) == 1
    assert not (dest / "SKILL.md").exists()
    assert outside.read_text() == "locally maintained"
