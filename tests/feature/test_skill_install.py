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


def test_read_bundled_topics_without_installing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    expected = {"overview": SOURCE / "SKILL.md"}
    expected.update({p.stem: p for p in (SOURCE / "references").glob("*.md")})
    assert main(["skill", "list"]) == 0
    assert capsys.readouterr().out.splitlines() == sorted(expected)
    assert {"proof-cost", "extract", "knowledge", "interop", "style"} <= expected.keys()
    assert main(["skill", "show"]) == 0
    overview = capsys.readouterr().out
    assert overview == expected["overview"].read_text(encoding="utf-8")
    for topic, path in expected.items():
        assert main(["skill", "show", topic]) == 0
        assert capsys.readouterr().out == path.read_text(encoding="utf-8")
        if topic != "overview":
            assert f"(references/{topic}.md)" in overview
    assert not list(tmp_path.iterdir())


def test_topic_lookup_uses_only_bundled_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    local = tmp_path / "extract.md"
    local.write_text("local notes")
    for unknown in ("missing", "../SKILL", str(local)):
        assert main(["skill", "show", unknown]) == 1
        output = capsys.readouterr()
        assert not output.out and "skfd skill list" in output.err
    assert main(["skill", "show", "extract"]) == 0
    assert "skfd proof-cost extract" in capsys.readouterr().out


def test_upgrade_preserves_local_edits_until_force(tmp_path: Path) -> None:
    args = ["--root", str(tmp_path), "skill", "install"]
    dest = tmp_path / ".agents" / "skills" / NAME
    refs = dest / "references"
    refs.mkdir(parents=True)
    old = refs / "authoring.md"
    old.write_text("local edits")
    assert main(args) == 1
    assert old.read_text() == "local edits"
    assert not (refs / "extract.md").exists()
    assert main([*args, "--force"]) == 0
    for name in (
        "authoring.md",
        "proof-cost.md",
        "extract.md",
        "knowledge.md",
        "interop.md",
        "style.md",
    ):
        assert (refs / name).read_bytes() == (SOURCE / "references" / name).read_bytes()
