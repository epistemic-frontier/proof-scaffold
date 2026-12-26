"""The inherited review is opt-in through --review and carries no executable code."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from skfd.cli import main
from skfd.interop.store import Manifest

PACK = '[[rule]]\nid="fmt"\nkind="proof-encoding"\nvalue="compressed"\n'
PLAIN = PACK.replace("compressed", "uncompressed")
AVOID = '[[rule]]\nid="legacy"\nkind="avoid-call"\nvalue="old"\n'
DB = "$c T $. old $a T $. fresh $a T $."
USE = "$( Example. $) goal $p T $= old $."
LOCAL = "$c U $. ax $a U $. $( Example. $) goal $p U $= ax $."
IGNORE = '[tool.skfd.lint]\nignore-inherited=["p::fmt"]\n'


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SKFD_PATH", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")


def project(
    name: str, source: str, rules: str = "", deps: tuple[str, ...] = (), extra: str = ""
) -> Path:
    folder = Path(name)
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        f'[project]\nname="{name}"\n[tool.skfd]\nentry="main.mm"\nbuild-dependencies={json.dumps(deps)}\n{extra}'
    )
    (folder / "main.mm").write_text(source)
    if rules:
        (folder / "skfd-lint.toml").write_text("version=1\n" + rules)
    return folder


def install(path: Path) -> Manifest:
    assert main(["install", str(path)]) == 0
    return Manifest.read(Path(".skfd-packages") / path.name)


def lint(c: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    c.readouterr()
    assert main(["lint", "--json", *args]) == 0
    result: dict[str, Any] = json.loads(c.readouterr().out)
    assert not result["diagnostics"]
    return result


def review(c: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    result: dict[str, Any] = lint(c, "--review", *args)["review"][0]
    return result


def inherited_findings(report: dict[str, Any]) -> list[tuple[str, str]]:
    return [(d["label"], d["code"]) for d in report["findings"] if "::" in d["code"]]


def test_direct_rule_uses_decoded_calls_and_provenance(
    capsys: pytest.CaptureFixture[str],
) -> None:
    pub = install(project("p", DB, AVOID))
    project(
        "book",
        USE
        + """
$( Qualified. $) via $p T $= ( p::old ) A $.
$( No call. $) unrelated $p T $= ( old fresh ) B $.""",
        deps=("p",),
    )
    report = review(capsys, "book")
    assert report["inherited"]["p::legacy"]["sha256"] == pub.sha256
    assert inherited_findings(report) == [("goal", "p::legacy"), ("via", "p::legacy")]
    assert "review" not in lint(capsys, "book")
    assert "inherited" not in review(capsys, "book", "--review-rule", "RV002")
    assert not inherited_findings(
        review(capsys, "book", "--ignore-inherited", "p::legacy")
    )


def test_transitive_rule_does_not_capture_local_spelling(
    capsys: pytest.CaptureFixture[str],
) -> None:
    install(project("p", DB, AVOID + PACK))
    install(project("mid", "link $p T $= fresh $.", deps=("p",), extra=IGNORE))
    project("child", LOCAL.replace("ax ", "old "), deps=("mid",))
    report = review(capsys, "child")
    assert inherited_findings(report) == [("goal", "p::fmt")]
    assert report["inherited"]["p::legacy"]["provider"] == "p"


def test_diamond_visits_once_and_coalesces_equal_intent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    pub = install(project("p", DB, PACK))
    for unit in ("b", "c"):
        install(
            project(
                unit,
                f"{unit}ax $p T $= fresh $.",
                PACK,
                ("p",),
                f'dependency-sha256={{p="{pub.sha256}"}}\n',
            )
        )
    project("book", LOCAL, deps=("b", "c"))
    x = review(capsys, "book")
    y = review(capsys, "book", "--require", "c", "--require", "b")
    assert x["inherited"] == y["inherited"]
    assert inherited_findings(x) == inherited_findings(y) == [("goal", "b::fmt")]
    assert set(x["inherited"]) == {"p::fmt", "b::fmt", "c::fmt"}
    for code in ("p::fmt", "c::fmt"):
        assert x["inherited"][code]["merged_into"] == "b::fmt"


def test_conflict_is_local_explicit_and_reversible(
    capsys: pytest.CaptureFixture[str],
) -> None:
    install(project("p", DB, PACK + AVOID))
    install(project("q", "$c Q $. other $a Q $.", PLAIN))
    book = project("book", USE, deps=("p", "q"))
    x = review(capsys, "book")
    assert inherited_findings(x) == [("goal", "p::legacy")]
    for code in ("p::fmt", "q::fmt"):
        assert code in x["skipped"]["proof-encoding"]
        assert x["inherited"][code]["status"] == "conflict"
    y = review(capsys, "book", "--ignore-inherited", "q::fmt")
    assert inherited_findings(y) == [("goal", "p::fmt"), ("goal", "p::legacy")]
    py = book / "pyproject.toml"
    py.write_text(py.read_text() + IGNORE)
    z = review(capsys, "book")
    assert z["inherited"]["p::fmt"]["status"] == "ignored"
    assert z["inherited"]["q::fmt"]["status"] == "active"
    assert "proof-encoding" not in z["skipped"]


def test_each_incoming_pin_is_checked(capsys: pytest.CaptureFixture[str]) -> None:
    pub = install(project("p", DB, PACK))
    for unit, pin in (("b", "0" * 64), ("c", pub.sha256)):
        install(
            project(
                unit,
                f"{unit}ax $p T $= fresh $.",
                PLAIN,
                ("p",),
                f'dependency-sha256={{p="{pin}"}}\n',
            )
        )
    project("book", LOCAL, deps=("b", "c"))
    x = review(capsys, "book")
    y = review(capsys, "book", "--require", "c", "--require", "b")
    for item in (x, y):
        assert "b requires p@" in item["skipped"]["inherited"]
        assert "inherited" not in item
        assert any(d["code"] == "RV001" for d in item["findings"])


@pytest.mark.parametrize("cycle", [True, False])
def test_no_partial_policy(capsys: pytest.CaptureFixture[str], cycle: bool) -> None:
    if cycle:
        install(project("b", "$c V $. bb $a V $.", PLAIN, ("p",)))
    install(project("p", DB, PACK, ("b",)))
    project("book", LOCAL, deps=("p",))
    result = review(capsys, "book")
    assert ("Cyclic" if cycle else "Missing") in result["skipped"]["inherited"]
    assert not inherited_findings(result)


@pytest.mark.parametrize(
    "rules",
    [
        PACK + PACK,
        PACK + 'plugin="evil"\n',
        PACK.replace("proof-encoding", "python"),
        AVOID.replace("old", "p::old"),
        PACK.replace("compressed", "binary"),
    ],
)
def test_invalid_declarations_are_not_installed(rules: str) -> None:
    assert main(["install", str(project("p", DB, rules))]) != 0
    assert not Path(".skfd-packages/p").exists()


def test_wheel_and_directory_payload_cover_policy() -> None:
    path = project("p", DB, PACK)
    assert main(["install", str(path), "--target", "unpacked"]) == 0
    wheel = Path("p-1.0-py3-none-any.whl")
    info = "p-1.0.dist-info"
    data = {f"p/{p.name}": p.read_text() for p in path.iterdir()}
    data[info + "/METADATA"] = "Metadata-Version: 2.1\nName: p\nVersion: 1.0\n"
    data[info + "/WHEEL"] = (
        "Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    )
    data[info + "/RECORD"] = "".join(f"{f},,\n" for f in data) + f"{info}/RECORD,,\n"
    with zipfile.ZipFile(wheel, "w") as out:
        for name, value in data.items():
            out.writestr(name, value)
    assert main(["install", str(wheel)]) == 0
    base = Path(".skfd-packages/p")
    assert Manifest.read(base).sha256 == Manifest.read(Path("unpacked/p")).sha256
    (base / "files/skfd-lint.toml").write_text("version=1\n" + PLAIN)
    with pytest.raises(ValueError):
        Manifest.read(base)


def test_local_settings_apply_only_to_inherited_review(
    capsys: pytest.CaptureFixture[str],
) -> None:
    project("book", LOCAL, extra=IGNORE.replace("p::fmt", "fmt"))
    assert "review" not in lint(capsys, "book")
    assert review(capsys, "book", "--review-rule", "RV002")["theorems"] == 1
    assert main(["lint", "--review", "book"]) == 1
    assert main(["lint", "--ignore-inherited", "fmt", "book"]) == 1


def test_ambiguous_provider_needs_qualification(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for unit in ("p", "q"):
        install(project(unit, DB, AVOID))
    book = project("book", USE, deps=("p", "q"))
    x = review(capsys, "book")
    assert not inherited_findings(x)
    for code in ("p::legacy", "q::legacy"):
        assert "Ambiguous" in x["skipped"][code]
        assert x["inherited"][code]["status"] == "unavailable"
    (book / "main.mm").write_text(USE.replace("old", "q::old"))
    assert inherited_findings(review(capsys, "book")) == [("goal", "q::legacy")]


def test_source_policy_cannot_be_symlink() -> None:
    book = project("p", DB)
    Path("data").write_text("version=1\n" + PACK)
    (book / "skfd-lint.toml").symlink_to(Path("data").resolve())
    assert main(["install", str(book)]) != 0


def test_warm_provider_ownership_order_and_pins(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skfd.analysis import AnalysisCache, analyze

    a = install(
        project(
            "a", "$( #*#* Mathbox for A #*#* $)\n" + DB + " prior $p T $= old $.", AVOID
        )
    )
    install(project("b", "$c S $. ax $a S $. earlier $p T $= ax $."))
    entry = (
        project(
            "book",
            "$( #*#* Mathbox for B #*#* $)\n" + "goal $p T $= ( old ) A $.",
            deps=("a", "b"),
        )
        / "main.mm"
    )
    cache = AnalysisCache(Path("data"))
    first = analyze(entry, root=Path.cwd(), imports=["a", "b"], cache=cache)
    assert cache.stats.provider_misses == 2
    assert (match := first.earlier("goal")) and match.label == "prior"
    assert first == analyze(entry, root=Path.cwd(), imports=["a", "b"], cache=cache)
    other = analyze(entry, root=Path.cwd(), imports=["b", "a"], cache=cache)
    assert (match := other.earlier("goal")) and match.label == "earlier"
    assert cache.stats.provider_hits == 4
    with pytest.raises(ValueError, match="Wrong payload"):
        analyze(
            entry, root=Path.cwd(), imports=["a"], pins={"a": "0" * 64}, cache=cache
        )
    cold = review(capsys, "book")
    assert review(capsys, "book", "--review-cache", "data") == cold
    assert {f["code"] for f in cold["findings"]} >= {"RV004", "RV006", "a::legacy"}
    source = Path(".skfd-packages/a/files/main.mm")
    source.write_text(source.read_text().replace("prior", "newname"))
    with pytest.raises(ValueError, match="Content changed"):
        analyze(
            entry, root=Path.cwd(), imports=["a"], pins={"a": a.sha256}, cache=cache
        )


def test_cached_policy_change_payload_change_and_corruption(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from dataclasses import replace

    from skfd.interop.store import digest

    p = install(project("p", DB, AVOID + PACK))
    install(project("q", "$c Q $. other $a Q $.", PLAIN))
    project("book", "goal $p T $= ( old ) A $.", deps=("p", "q"))
    args = ["book", "--review-cache", "cache"]
    before = review(capsys, *args)
    assert "proof-encoding" in before["skipped"]
    assert review(capsys, *args) == review(capsys, "book")
    assert not inherited_findings(
        review(capsys, *args, "--ignore-inherited", "p::legacy")
    )
    root = Path(".skfd-packages/p")
    policy = root / "files/skfd-lint.toml"
    policy.write_text("version=1\n" + PLAIN)
    replace(p, sha256=digest(root / "files")).write(root)
    after = review(capsys, *args)
    assert "proof-encoding" not in after["skipped"]
    assert inherited_findings(after) == [("goal", "p::fmt")]
    assert after == review(capsys, "book")
    for path in Path("cache").glob("*.bin"):
        path.write_bytes(path.read_bytes()[:70])
    assert review(capsys, *args) == after
    assert all(p.stat().st_size > 70 for p in Path("cache").glob("*.bin"))


def test_transitive_package_observation_and_local_exclusion(
    capsys: pytest.CaptureFixture[str],
) -> None:
    indirect = AVOID.replace("legacy", "path").replace("avoid-call", "avoid-dependency")
    install(project("p", DB, AVOID + indirect + indirect.replace("path", "same")))
    body = """$( Direct $) one $p T $= ( old fresh ) A $.
$( Indirect $) two $p T $= one $.
$( One more $) three $p T $= two $.
$( Unused slot $) clean $p T $= ( old fresh ) B $."""
    project("book", body, deps=("p",))
    r = review(capsys, "book")
    assert inherited_findings(r) == [
        ("one", "p::legacy"),
        ("one", "p::path"),
        ("two", "p::path"),
        ("three", "p::path"),
    ]
    assert r["inherited"]["p::same"]["merged_into"] == "p::path"
    tip = next(
        f for f in r["findings"] if f["label"] == "three" and f["code"] == "p::path"
    )
    assert tip["evidence"] == {
        "provider": "p",
        "target": "old",
        "via": "two",
        "hops": 3,
    }
    assert tip["related"]["label"] == "two"
    ignored = review(
        capsys, "book", "--ignore-inherited", "p::path", "--ignore-inherited", "p::same"
    )
    assert inherited_findings(ignored) == [("one", "p::legacy")]


def test_no_transitive_guess_across_package_names(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rule = AVOID.replace("avoid-call", "avoid-dependency")
    for unit in ("p", "q"):
        install(project(unit, DB, rule))
    book = project("book", USE, deps=("p", "q"))
    r = review(capsys, "book")
    assert all("Ambiguous" in r["skipped"][key] for key in ("p::legacy", "q::legacy"))
    (book / "main.mm").write_text(
        USE.replace("old", "p::old") + " later $p T $= goal $."
    )
    assert inherited_findings(review(capsys, "book")) == [
        ("goal", "p::legacy"),
        ("later", "p::legacy"),
    ]
    compared = lint(capsys, "book", "--review-base", "book")["review"][0]
    assert set(compared["skipped"]) == {"RV010", "RV012"}
    assert "linked" in compared["skipped"]["RV010"]
    assert not compared["findings"]


def test_patch_checks_inherited_callers_without_old_warnings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    import difflib

    install(project("p", DB, AVOID.replace("avoid-call", "avoid-dependency")))
    source = USE + "\n$( Local. $) l $p T $= fresh $.\n$( Uses l. $) g $p T $= l $.\n"
    project("book", source, deps=("p",))
    patch = "".join(
        difflib.unified_diff(
            source.splitlines(True),
            source.replace("= fresh", "= old").splitlines(True),
            "a/book/main.mm",
            "b/book/main.mm",
        )
    )
    Path("pr.patch").write_text(patch)
    r = lint(capsys, "--review-patch", "pr.patch")["review"][0]
    assert inherited_findings(r) == [("l", "p::legacy"), ("g", "p::legacy")]
    assert not r["skipped"]
