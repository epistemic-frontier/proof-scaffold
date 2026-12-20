from __future__ import annotations

import json
import os
import shutil
import sys
from contextlib import closing
from pathlib import Path

import pytest

from skfd.cli import main
from skfd.driver.runner import DriverRunner
from skfd.interop.mm import has_includes
from skfd.interop.store import Manifest, locate
from skfd.knowledge.query import Index
from skfd.linker.passes.stage2_contracts import run as contracts

BASE = """$c |- wff ( ) -> $.
$v ph ps $. wph $f wff ph $. wps $f wff ps $.
wi $a wff ( ph -> ps ) $.
"""
LIFT = """def build(ctx):
    b = ctx.deps["base"]
    mm = ctx.mm
    item = mm.sym.label("pydiag")
    mm.p(item, tc=b["wff"], expr=[b[t] for t in "( ph -> ph )".split()],
         proof=[b["wph"], ctx.deps["book"]["diag"]])
    mm.export(item)
"""
END = "finish $p wff ( ph -> ph ) $= wph pydiag $.\n"


def write(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SKFD_PATH", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "fake-home")


def install(source: Path, *options: str) -> None:
    assert main(["install", str(source), *options]) == 0


def book(root: Path) -> Path:
    write(root / "unrelated.mm", "bad data")
    write(root / "common.mm", "shared $p wff ( ph -> ph ) $= ( wi ) AZCB $.")
    write(
        root / "l/part.mm",
        "$[ $( file $) ../common.mm $] left $p wff ( ph -> ph ) $= wph shared $.",
    )
    write(
        root / "r/part.mm",
        "$[ ../common.mm $( end $) $] right $p wff ( ph -> ph ) $= wph left $.",
    )
    return write(
        root / "main.mm",
        """$( $[ ghost.mm $] $)
$[ l/part.mm $] $[ r/part.mm $] diag $p wff ( ph -> ph ) $= wph right $.
""",
    )


def test_move_installed_diamond_then_mm_python_mm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "units"
    monkeypatch.setenv("SKFD_PATH", str(dest))
    install(write(tmp_path / "base.mm", BASE), "--foundation")
    entry = book(tmp_path / "source")
    install(entry, "--name", "book", "--require", "base")
    install(entry, "--name", "book", "--require", "base")
    m = Manifest.read(dest / "book")
    assert [e["reused"] for e in m.includes] == [False, False, False, True]
    assert [e["to"] for e in m.includes] == [
        "l/part.mm",
        "common.mm",
        "r/part.mm",
        "common.mm",
    ]
    assert not (dest / "book/files/unrelated.mm").exists()
    install(write(tmp_path / "lift.py", LIFT), "--require", "book", "--require", "base")
    shutil.rmtree(entry.parent)
    (tmp_path / "lift.py").unlink()
    (tmp_path / "base.mm").unlink()
    new = dest.rename(tmp_path / "moved")
    monkeypatch.setenv("SKFD_PATH", str(new))
    write(tmp_path / "goal.mm", END)
    options = ["goal.mm", "--require", "base", "--require", "lift", "--level", "1"]
    assert main(["verify", *options, "--compressed"]) == 0
    final = (tmp_path / "target/goal_full.compressed.mm").read_text()
    assert final.count("shared $p") == 1 and "AZCB" in final and "finish $p" in final
    assert "$[" not in final and final.count("wph $f") == 1
    assert main(["index", "build", *options]) == 0
    with closing(Index(tmp_path / "target/skfd-index.sqlite")) as ix:
        for lab, dep in [
            ("finish", "pydiag"),
            ("pydiag", "diag"),
            ("right", "left"),
            ("shared", "wi"),
        ]:
            assert ix.proof_neighbors(lab)["items"] == [dep]
        assert ix.assertion("pydiag")["origin_module_id"] == "lift"
        assert ix.assertion("shared")["origin"]["file"].endswith("common.mm")
    (new / "book/files/common.mm").write_text("changed")
    assert main(["verify", *options]) == 1


def test_include_context_spans_files_and_keeps_scope(tmp_path: Path) -> None:
    src = tmp_path / "srcdb"
    write(src / "logic/intro.mm", r"${ $d x y $. h $e |- x $.")
    write(src / "assert.mm", "con $a |- y $. $}")
    path = write(
        src / "main.mm",
        """$c |- class $.
$v x y $. vx $f class x $. vy $f class y $.
$[ logic/intro.mm $] $[ assert.mm $] clean $a |- x $.
""",
    )
    assert main(["index", "build", str(path)]) == 0
    with closing(Index(tmp_path / "target/skfd-index.sqlite")) as ix:
        con = ix.assertion("con")
        assert con["dv"] == [["x", "y"]]
        assert con["hypotheses"][-1]["label"] == "h"
        assert ix.assertion("clean")["dv"] == []
        assert len(ix.assertion("clean")["hypotheses"]) == 1
    assert not has_includes(b"$( $[ x $] $) $c a $.")
    assert has_includes(path.read_bytes())


@pytest.mark.parametrize(
    "text,why",
    [
        ("$[ missing.mm $]", "missing inclusion"),
        ("$[ another.mm $]", "Cyclic"),
        ("$[ /etc/hosts $]", "absolute"),
        ("$[ ../escape.mm $]", "outside package"),
        ("$[ another.mm $.", "invalid inclusion"),
        ("$[ bad.mm $]", "symlink"),
    ],
)
def test_fail_before_publication(
    tmp_path: Path, text: str, why: str, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "inputs"
    write(tmp_path / "escape.mm", BASE)
    write(src / "another.mm", "$[ root.mm $]")
    (src / "bad.mm").symlink_to(tmp_path / "escape.mm")
    path = write(src / "root.mm", text)
    assert main(["install", str(path)]) == 1
    assert why in capsys.readouterr().err
    assert not list((tmp_path / ".skfd-packages").iterdir())


def test_relative_to_package_root_and_only_include_closure(tmp_path: Path) -> None:
    src = tmp_path / "books"
    write(src / "defs.mm", BASE)
    write(
        src / "entry/main.mm",
        "$[ defs.mm $] second $p wff ( ph -> ph ) $= wph wph wi $.",
    )
    write(src / "other.mm", "bad")
    install(src, "--kind", "mm", "--entry", "entry/main.mm", "--name", "nested")
    assert main(["verify", "nested"]) == 0
    folder = tmp_path / ".skfd-packages/nested"
    assert {p.name for p in (folder / "files").rglob("*.mm")} == {"main.mm", "defs.mm"}
    assert Manifest.read(folder).includes[0]["to"] == "defs.mm"


@pytest.mark.parametrize(
    "text",
    [
        "$c t $. bad $p t $= unknown $.",
        "$c t $. a $a t $. bad $p t $= a a $.",
        "$c t $. a $a t $. bad $p t $= ( a ) Z $.",
        "$c t $. ${ hyp $e t $. $} bad $p t $= hyp $.",
        "$c t $. ${ $v x $. $} bad $a t x $.",
        "$c t $. dup $a t $. dup $a t $.",
        "$c t $. a $a t $. bad $p t $= bad $.",
        "$c t $. ${ $c nested $. $}",
        "$c t $. ${",
        "$c t $. $}",
        "$c t $. a $p t $.",
        "$c t $. a $p t $= $.",
    ],
)
def test_malformed_or_invalid_proof_is_not_accepted(tmp_path: Path, text: str) -> None:
    write(tmp_path / "bad.mm", text)
    assert main(["verify", "bad.mm"]) == 1


def test_unused_compressed_table_slot_and_ambient_side_conditions(
    tmp_path: Path,
) -> None:
    write(
        tmp_path / "head.mm",
        BASE + "unused $a wff ph $. copied $p wff ph $= ( unused ) A $.",
    )
    runner = DriverRunner(tmp_path / "src", tmp_path / "target")
    runner.execute_target("head", tmp_path / "head.mm")
    labels = runner.exports_by_pkg["head"]
    result = contracts([runner.lirs["head"]], runner.interner.symbol_table())
    assert labels["unused"] not in result.details[labels["copied"]].direct_dependencies
    write(tmp_path / "bad.mm", BASE + "h $e |- ph $.")
    install(tmp_path / "bad.mm", "--foundation")
    assert main(["verify", "bad"]) == 1


def test_installed_py_project_imports_and_version_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roots = []
    for number in (1, 2):
        src = tmp_path / f"repo{number}"
        write(
            src / "pyproject.toml",
            '[project]\nname = "alpha"\n[tool.skfd]\nbuild-dependencies = []\n',
        )
        write(src / "src/alpha/__init__.py", f"name='token{number}'\n")
        write(
            src / "src/alpha/_build.py",
            """from . import name

def build(ctx):
    m=ctx.mm
    tc=m.sym.const("T")
    ax=m.sym.label("claim")
    m.a(ax,tc=tc,expr=[m.sym.const(name)])
    m.export(ax)
""",
        )
        dest = tmp_path / f"units{number}"
        install(src, "--target", str(dest))
        roots.append(str(dest))
    for number in (1, 2):
        monkeypatch.setenv("SKFD_PATH", os.pathsep.join(roots))
        assert locate(tmp_path, "alpha") == Path(roots[0]) / "alpha"
        write(tmp_path / "end.mm", f"th $p T token{number} $= claim $.")
        assert main(["verify", "end.mm", "--require", "alpha", "--level", "1"]) == 0
        assert "alpha" not in sys.modules
        roots.reverse()


def test_installed_mm_must_be_declared_by_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    install(write(tmp_path / "database.mm", "$c T $. unit $a T $."))
    project = (
        '[project]\nname = "client"\nversion = "0.1.0"\n'
        'dependencies = ["proof-scaffold==0.1.0"]\n'
    )
    config = write(tmp_path / "pyproject.toml", project)
    write(
        tmp_path / "src/client/build.py",
        """def build(ctx):
    db = ctx.deps["database"]
    ctx.mm.p(ctx.mm.sym.label("clientproof"), tc=db["T"], expr=[], proof=[db["unit"]])
""",
    )
    assert main(["verify", "client", "--level", "1"]) == 1
    hint = capsys.readouterr().err
    assert "build-dependencies" in hint and "--require database" in hint
    write(config, project + '[tool.skfd]\nbuild-dependencies = ["database"]\n')
    assert main(["verify", "client", "--level", "1"]) == 0


def test_project_build_dependency_and_qualified_names(tmp_path: Path) -> None:
    for name in ("one", "two"):
        install(write(tmp_path / f"{name}.mm", "$c T $. ax $a T $."))
    write(tmp_path / "bad.mm", "answer $p T $= ax $.")
    write(tmp_path / "good.mm", "answer $p two::T $= two::ax $.")
    imports = ["--require", "one", "--require", "two"]
    assert main(["verify", "bad.mm", *imports]) == 1
    assert main(["verify", "good.mm", *imports]) == 0
    write(
        tmp_path / "pyproject.toml",
        '[project]\nname="example"\ndependencies=["proof-scaffold==0.1.0","runtime-only"]\n[tool.skfd]\nbuild-dependencies=["one"]\n',
    )
    write(
        tmp_path / "src/example/build.py",
        """def build(ctx):
    b=ctx.deps["one"]
    label=ctx.mm.sym.label("client")
    ctx.mm.p(label,tc=b["T"],expr=[],proof=[b["ax"]])
    ctx.mm.export(label)
""",
    )
    assert main(["verify", "example", "--level", "1"]) == 0
    assert main(["index", "build", "example"]) == 0


def test_auto_and_explicit_python_entry(tmp_path: Path) -> None:
    install(write(tmp_path / "one.mm", "$c T $. ax $a T $."))
    write(
        tmp_path / "make.py",
        """def build_proof(mm,deps):
    x=deps["one"]
    mm.p(mm.sym.label("a"),tc=x["T"],expr=[],proof=[x["ax"]])
""",
    )
    assert main(["verify", "make.py", "--require", "one"]) == 0
    write(
        tmp_path / "zero.py",
        """def build(ctx):
    x=ctx.mm.sym.const("T")
    ctx.mm.a(ctx.mm.sym.label("c"),tc=x,expr=[])
""",
    )
    assert main(["verify", "zero.py"]) == 0
    assert main(["verify", "zero", "--require", "one"]) == 1


def test_wheel_with_multiple_mm_members(tmp_path: Path) -> None:
    import zipfile

    wheel = tmp_path / "proof_demo-1.2.3-py3-none-any.whl"
    info = "proof_demo-1.2.3.dist-info"
    contents = {
        f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{info}/METADATA": "Metadata-Version: 2.1\nName: proof-demo\nVersion: 1.2.3\nRequires-Dist: proof-scaffold==0.0.1\n",
        "demo/root.mm": "$[ nested/ax.mm $] self $p T $= ax $.",
        "demo/nested/ax.mm": "$c T $. ax $a T $.",
        "demo/ignored.py": "raise RuntimeError('not a build unit')",
    }
    contents[f"{info}/RECORD"] = (
        "".join(f"{f},,\n" for f in contents) + f"{info}/RECORD,,\n"
    )
    with zipfile.ZipFile(wheel, "w") as out:
        for filename, data in contents.items():
            out.writestr(filename, data)
    install(wheel, "--entry", "demo/root.mm")
    assert main(["verify", "proof-demo"]) == 0
    data = json.loads((tmp_path / "target/proof-demo_full.units.json").read_text())
    assert data["units"][0]["revision"] == "1.2.3"
    assert data["units"][0]["includes"][0]["to"] == "demo/nested/ax.mm"
    assert "0.0.1" in data["pin_differences"][0]
    assert not (tmp_path / ".skfd-packages/proof-demo/files/demo/ignored.py").exists()


def test_install_sources_are_pinned_and_not_imported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from skfd.interop import install as importer

    calls = []

    def fake(command: list[str], cwd: Path, *, git: bool = False) -> str:
        calls.append(command)
        if git:
            if "checkout" in command:
                write(
                    cwd / "src/example/build.py",
                    "raise RuntimeError('load only on build')",
                )
                write(
                    cwd / "pyproject.toml",
                    '[project]\nname="unit-a"\ndependencies=["unit-b==2.0"]\n',
                )
            return "a" * 40
        folder = Path(command[command.index("--target") + 1])
        write(folder / "unit_b-2.0.dist-info/METADATA", "Name: unit-b\nVersion: 2.0\n")
        write(
            folder / "unit_b/build.py", "raise RuntimeError('install must not execute')"
        )
        return ""

    monkeypatch.setattr(importer, "_run", fake)
    assert main(["install", "github:sample/math@v1"]) == 0
    assert main(["install", "pypi:unit-b==2.0"]) == 0
    unit = Manifest.read(tmp_path / ".skfd-packages/unit-a")
    assert unit.revision == "a" * 40 and unit.dependencies == ["unit-b"]
    assert any(
        "https://github.com/sample/math.git" in c and c[-1] == "v1" for c in calls
    )
    assert "--only-binary" in calls[-1] and "--no-deps" in calls[-1]
    assert Manifest.read(tmp_path / ".skfd-packages/unit-b").revision == "2.0"


def test_bad_names_paths_versions_and_reinstall(tmp_path: Path) -> None:
    src = write(tmp_path / "source.mm", "$c t $. ax $a t $.")
    for args in [
        ["--name", "../bad"],
        ["--sha256", "0" * 64],
        ["--require", "source"],
        ["--entry", "x"],
        ["--kind", "py"],
        ["--ref", "root"],
    ]:
        assert main(["install", str(src), *args]) == 1
    for source in [
        "github:../thing",
        "github:org/project@--help",
        "pypi:--help",
        "unavailable.mm",
    ]:
        assert main(["install", source]) == 1
    install(src)
    original = Manifest.read(tmp_path / ".skfd-packages/source")
    install(src, "--sha256", original.sha256)
    src.write_text("$c t $. other $a t $.")
    assert main(["install", str(src)]) == 1
    assert Manifest.read(tmp_path / ".skfd-packages/source") == original
    assert (
        main(["install", str(tmp_path), "--entry", "../other.mm", "--kind", "mm"]) == 1
    )


def test_dependency_cycle_and_no_hidden_calls(tmp_path: Path) -> None:
    install(write(tmp_path / "first.mm", "$c T $."), "--require", "second")
    install(write(tmp_path / "second.mm", "$c C $."), "--require", "first")
    assert main(["verify", "first"]) == 1
    install(
        write(
            tmp_path / "private.py",
            """def build(ctx):
    t=ctx.mm.sym.const('T')
    hidden=ctx.mm.sym.label('hidden')
    ctx.mm.a(hidden,tc=t,expr=[])
    ctx.mm.export(t)
""",
        )
    )
    write(tmp_path / "goal.mm", "attack $p T $= hidden $.")
    assert main(["verify", "goal.mm", "--require", "private"]) == 1
    assert main(["index", "build", "goal.mm", "--require", "private"]) == 1
    assert not (tmp_path / "target/skfd-index.sqlite").exists()


def test_compressed_and_uncompressed_relocation(tmp_path: Path) -> None:
    for lib in ("left", "right"):
        install(write(tmp_path / f"{lib}.mm", "$c t $. a $a t $. b $p t $= ( a ) A $."))
    write(tmp_path / "check.mm", "check $p right::t $= right::b $.")
    assert (
        main(
            [
                "verify",
                "check.mm",
                "--require",
                "left",
                "--require",
                "right",
                "--level",
                "1",
            ]
        )
        == 0
    )
    out = (tmp_path / "target/check_full.mm").read_text()
    assert "( a0 )" in out and "b0" in out


def test_raw_project_entry_takes_precedence_and_locks_import(tmp_path: Path) -> None:
    install(write(tmp_path / "base.mm", "$c T $. ax $a T $."))
    digest = Manifest.read(tmp_path / ".skfd-packages/base").sha256
    project = tmp_path / "math"
    write(project / "main.mm", "$[ child.mm $]")
    write(project / "child.mm", "lemma $p T $= ax $.")
    write(project / "unused.mm", "?")
    write(project / "build.py", "raise RuntimeError('must not run')")
    config = write(
        project / "pyproject.toml",
        '[project]\nname="sample"\n[tool.skfd]\nentry="main.mm"\n'
        'build-dependencies=["base"]\n[tool.skfd.dependency-sha256]\n'
        f'base="{digest}"\n',
    )
    install(project)
    metadata = Manifest.read(tmp_path / ".skfd-packages/sample")
    assert metadata.dependencies == ["base"] and metadata.entry == "main.mm"
    assert not (tmp_path / ".skfd-packages/sample/files/unused.mm").exists()
    assert main(["verify", "sample"]) == 0
    config.write_text(config.read_text().replace(digest, "0" * 64))
    install(project, "--name", "mismatch")
    assert main(["verify", "mismatch"]) == 1
    config.write_text(config.read_text().replace("0" * 64, "invalid"))
    assert main(["install", str(project), "--name", "bad"]) == 1


def test_packed_descriptor_uses_the_same_tree_as_checkout(tmp_path: Path) -> None:
    import zipfile

    source = tmp_path / "src-unit"
    meta = '[project]\nname="proof-demo"\n[tool.skfd]\nentry="main.mm"\nbuild-dependencies=["db"]\n'
    payload = {
        "pyproject.toml": meta,
        "main.mm": "$[ lib.mm $]",
        "lib.mm": "th $p T $= ax $.",
    }
    for filename, value in payload.items():
        write(source / filename, value)
    install(source, "--target", "checkout")
    wheel = tmp_path / "proof_demo-1.0-py3-none-any.whl"
    info = "proof_demo-1.0.dist-info"
    contents = {f"proof_demo/{k}": v for k, v in payload.items()}
    contents[f"{info}/METADATA"] = (
        "Metadata-Version: 2.1\nName: proof-demo\nVersion: 1.0\n"
    )
    contents[f"{info}/WHEEL"] = (
        "Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    )
    contents[f"{info}/RECORD"] = (
        "".join(f"{f},,\n" for f in contents) + f"{info}/RECORD,,\n"
    )
    with zipfile.ZipFile(wheel, "w") as stream:
        for name, data in contents.items():
            stream.writestr(name, data)
    install(wheel)
    a = Manifest.read(tmp_path / "checkout/proof-demo")
    b = Manifest.read(tmp_path / ".skfd-packages/proof-demo")
    assert a.sha256 == b.sha256 and b.dependencies == ["db"]
    install(write(tmp_path / "db.mm", "$c T $. ax $a T $."))
    assert main(["verify", "proof-demo"]) == 0


@pytest.mark.parametrize(
    "required,mismatch",
    [
        ("0.2.0", False),
        ("0.2.0+demo.1", False),
        ("0.2.0+demo.2", True),
        ("0.2.1", True),
    ],
)
def test_public_pin_accepts_a_local_build_only_for_the_same_release(
    required: str, mismatch: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from skfd.interop.store import pin_differences

    monkeypatch.setattr("skfd.__version__", "0.2.0+demo.1")
    unit = Manifest(
        "sample",
        "main.mm",
        "mm",
        "sample",
        [],
        False,
        "local:sample",
        "local",
        ["proof-scaffold==" + required],
        "a" * 64,
    )
    assert bool(pin_differences(unit, [])) is mismatch
