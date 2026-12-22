"""R26. Exercise the real dispatch boundaries even in the core-only job."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from types import ModuleType

import pytest

from skfd import __version__, kernel
from skfd.cli import main
from skfd.proof.session import Attempt, ProofSession
from skfd.proof.slice import TheoremSlice
from hashlib import sha256


def environment() -> TheoremSlice:
    data = b"$c T $. a $a T $. t $p T $= a $."
    return TheoremSlice.from_verified(
        data, "t", verified_sha256=sha256(data).hexdigest()
    )


@pytest.fixture(autouse=True)
def reset() -> Iterator[None]:
    kernel._probe.cache_clear()
    yield
    kernel._probe.cache_clear()


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(kernel, "find_spec", lambda name: None)
    m = ModuleType("proof_scaffold_native.skfd_rpn_experiment")
    monkeypatch.setattr(kernel, "version", lambda name: __version__)
    monkeypatch.setattr(kernel, "import_module", lambda name: m)
    monkeypatch.setattr(
        m,
        "kernel_info",
        lambda: (1, 1, __version__, ["packed", "review-input"]),
        raising=False,
    )
    monkeypatch.setattr(m, "PackedKernel", object, raising=False)
    monkeypatch.setattr(m, "lint_input", lambda *a: (0, b"{}\\n"), raising=False)
    return m


def test_absence_or_version_drift_before_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(name: str) -> None:
        pytest.fail("incompatible distribution imported")

    def absent(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr(kernel, "find_spec", lambda name: None)
    monkeypatch.setattr(kernel, "import_module", fail)
    monkeypatch.setattr(kernel, "version", absent)
    assert kernel.negotiate("packed").reason == "absent"
    monkeypatch.setattr(kernel, "version", lambda name: "0.2.99")
    kernel._probe.cache_clear()
    assert kernel.negotiate("packed").reason == "distribution-version"
    assert type(ProofSession(environment()).start_attempt()) is Attempt
    with pytest.raises(kernel.Unavailable, match="distribution-version"):
        kernel.negotiate("packed", backend="native")


@pytest.mark.parametrize(
    ("info", "reason"),
    [
        ((2, 1, __version__, ["packed"]), "protocol"),
        ((1, 2, __version__, ["packed"]), "semantics"),
        ((1, 1, "0.2.99", ["packed"]), "binary-version"),
        ((True, 1, __version__, ["packed"]), "malformed"),
        ((1, 1, __version__, "packed"), "malformed"),
        ((1, 1, __version__, ["packed", "packed"]), "malformed"),
        ((1, 1, __version__, ["packed", "edits"]), "incomplete"),
        ((1, 1, __version__, []), "missing:packed"),
    ],
)
def test_negotiation(
    provider: ModuleType, monkeypatch: pytest.MonkeyPatch, info: object, reason: str
) -> None:
    monkeypatch.setattr(provider, "kernel_info", lambda: info)
    assert kernel.negotiate("packed").reason == reason
    assert type(ProofSession(environment()).start_attempt()) is Attempt
    with pytest.raises(kernel.Unavailable):
        kernel.negotiate("packed", backend="native")


def test_request_is_atomic_and_selection_nests(provider: ModuleType) -> None:
    assert kernel.negotiate("packed").backend == "native"
    assert kernel.negotiate("packed", "calls").backend == "python"
    with kernel.using_kernel("auto") as active:
        assert active.backend == "python"
        assert type(ProofSession(environment()).start_attempt()) is Attempt
        with pytest.raises(kernel.Unavailable):
            with kernel.using_kernel("native"):
                pytest.fail("only one capability present")
    assert type(ProofSession(environment()).start_attempt()) is not Attempt
    with pytest.raises(ValueError):
        kernel.negotiate("unknown")


def test_bad_import_and_provider_error_are_visible(
    provider: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> None:
        raise RuntimeError("bad initialization")

    monkeypatch.setattr(provider, "kernel_info", broken)
    with pytest.raises(RuntimeError, match="bad initialization"):
        kernel.negotiate("packed")

    def inner(name: str) -> None:
        raise ModuleNotFoundError("missing secondary module", name="secondary")

    monkeypatch.setattr(kernel, "import_module", inner)
    with pytest.raises(ModuleNotFoundError, match="secondary"):
        kernel.negotiate("packed")
    assert kernel.negotiate("packed", backend="python").backend == "python"


def test_cli_passes_frozen_input_and_never_retries(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    provider: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file = tmp_path / "book.mm"
    file.write_bytes(b"a $a T $.")
    calls = []

    def engine(path: str, source: str, targets: list[str]) -> tuple[int, bytes]:
        calls.append((path, source, targets))
        file.write_text("changed")
        return (
            1,
            b'{"ok": false, "files": 1, "changed": [], "diagnostics": [{"code": "MM001"}], "review": []}\n',
        )

    monkeypatch.setattr(provider, "lint_input", engine)
    args = [
        "lint",
        "--json",
        "--review-backend",
        "auto",
        "--show-backend",
        "--review-target",
        "p",
        "--review-target",
        "p",
        str(file),
    ]
    assert main(args) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["diagnostics"] == [{"code": "MM001"}]
    assert "backend=native" in captured.err and calls == [
        (str(file), "a $a T $.", ["p"])
    ]

    def fail(*a: object) -> None:
        raise RuntimeError("kernel stopped")

    monkeypatch.setattr(provider, "lint_input", fail)
    assert main(args) == 1
    captured = capsys.readouterr()
    assert "kernel stopped" in captured.err and not captured.out


def test_core_only_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def absent(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr(kernel, "find_spec", lambda name: None)
    monkeypatch.setattr(kernel, "version", absent)
    file = tmp_path / "db.mm"
    file.write_text("a $a T $.")
    args = ["lint", "--review", "--json", str(file)]
    assert main(args) == 0
    normal = capsys.readouterr()
    assert main([*args, "--review-backend", "auto", "--show-backend"]) == 0
    auto = capsys.readouterr()
    assert (
        auto.out == normal.out and "backend=python" in auto.err and "absent" in auto.err
    )
    assert main([*args, "--review-backend", "native"]) == 1
    assert "absent" in json.loads(capsys.readouterr().out)["diagnostics"][0]["message"]


def test_installed_protocol() -> None:
    if os.getenv("SKFD_R26_STRICT") != "1":
        pytest.skip("requires the current companion")
    assert kernel.negotiate(*kernel.FEATURES, backend="native").backend == "native"


def test_bad_utf8_keeps_diagnostics(
    provider: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "bad.mm"
    file.write_bytes(b"\xff")
    cmd = ["lint", "--review", "--json", str(file)]
    assert main(cmd) == 1
    expect = capsys.readouterr()
    assert main([*cmd, "--review-backend", "auto"]) == 1
    assert capsys.readouterr() == expect and "MM001" in expect.out


def test_explicit_python_excludes_outer_decoder(tmp_path: Path) -> None:
    from skfd.analysis._calls import call_backend, Input
    from skfd.analysis.snapshot import CallRow

    def fail(items: list[Input]) -> list[CallRow]:
        pytest.fail("Python selection invoked the outer decoder")

    path = tmp_path / "a.mm"
    path.write_text("a $a T $. t $p T $= a $.")
    with call_backend(fail):
        assert main(["lint", "--review-backend", "python", "--json", str(path)]) == 0


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        ("cache", "disk-cache"),
        ("project", "project"),
        ("selector", "configuration"),
        ("imports", "configuration"),
        ("multiple", "source-count"),
        ("text", "text-output"),
        ("folder", "source-kind"),
        ("unsupported", "input-profile"),
    ],
)
def test_fallback_precedes_execution(
    kind: str,
    reason: str,
    tmp_path: Path,
    provider: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(*args: object) -> None:
        pytest.fail("ineligible profile reached native code")

    monkeypatch.setattr(provider, "lint_input", fail)
    file = tmp_path / "database.mm"
    file.write_text("a $a T $. t $p T $= a $.")
    options = {
        "cache": ["--review-cache", str(tmp_path / "cache")],
        "selector": ["--review-rule", "RV002"],
        "imports": ["--require", "does-not-exist"],
        "multiple": [str(file)],
    }.get(kind, [])
    if kind == "project":
        (tmp_path / "pyproject.toml").write_text('[project]\nname="book"\n')
    if kind == "unsupported":
        file.write_text("a $a T \x1c$.")
    args = [
        "--root",
        str(tmp_path),
        "lint",
        "--review",
        *([] if kind == "text" else ["--json"]),
        str(tmp_path if kind == "folder" else file),
        *options,
    ]
    code = main(args)
    expected = capsys.readouterr()
    assert main([*args, "--review-backend", "auto", "--show-backend"]) == code
    observed = capsys.readouterr()
    assert expected.out == observed.out
    assert f"backend=python reason={reason}" in observed.err
    assert main([*args, "--review-backend", "native"]) == 1
    rejected = capsys.readouterr()
    assert reason in rejected.out + rejected.err


def test_installed_review_and_resolver(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from benchmarks.project033.native.compare import cases

    if kernel.negotiate("review-input").backend != "native":
        pytest.skip("need the new companion")
    file = tmp_path / "中文.mm"
    for source, targets in cases():
        file.write_bytes(source.encode())
        options = [v for name in targets for v in ("--review-target", name)]
        cmd = [
            "--root",
            str(tmp_path),
            "lint",
            "--json",
            "--review",
            str(file),
            *options,
        ]
        status = main([*cmd, "--review-backend", "python"])
        expected = capsys.readouterr()
        assert main([*cmd, "--review-backend", "native"]) == status
        assert capsys.readouterr() == expected
    file.write_text("$[ part.mm $] t $p T $= a $.")
    (tmp_path / "part.mm").write_text("a $a T $.")
    args = ["lint", "--json", "--review", str(file)]
    assert main(args) == 0
    standard = capsys.readouterr()
    assert main([*args, "--review-backend", "auto", "--show-backend"]) == 0
    fallback = capsys.readouterr()
    assert fallback.out == standard.out and "reason=includes" in fallback.err
    assert main([*args, "--review-backend", "native"]) == 1
    assert "includes" in capsys.readouterr().out


def test_bundle_precedes_old_companion(
    tmp_path: Path,
    provider: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    requested = []
    monkeypatch.setattr(kernel, "find_spec", lambda name: object())
    provider.__name__ = "skfd.skfd_rpn_experiment"

    def load(name: str) -> ModuleType:
        requested.append(name)
        return provider

    monkeypatch.setattr(kernel, "import_module", load)
    monkeypatch.setattr(provider, "lint_input", lambda *args: (0, b'{"ok": true}\n'))
    file = tmp_path / "db.mm"
    file.write_text("a $a T $.")
    assert main(["lint", "--review", "--json", "--show-backend", str(file)]) == 0
    out = capsys.readouterr()
    assert "backend=native" in out.err and out.out == '{"ok": true}\n'
    assert requested == ["skfd.skfd_rpn_experiment"]
    assert kernel.negotiate("packed").source == "bundled"


def test_strict_uses_single_binary_past_context() -> None:
    if kernel.negotiate("edits").backend != "native":
        pytest.skip("need the new companion")
    from skfd.proof.session import Hole, ProofStepLimit

    session = ProofSession(environment())
    with kernel.using_kernel("native"):
        candidate = session.start_attempt()
        with kernel.using_kernel("python"):
            assert type(session.start_attempt()) is Attempt
    with pytest.raises(ProofStepLimit):
        candidate.check(max_checked_steps=0)
    peer = candidate.fork(revision=0)
    peer.replace_steps(0, 1, (Hole("a", 1, None),), revision=0)
    assert peer.check().status == "open" and peer.last_check_backend == "native"
    assert (
        candidate.check().status == "accepted_locally"
        and candidate.last_check_backend == "native"
    )
    candidate.commit(revision=0)
    with pytest.raises(ValueError, match="stale"):
        peer.check()
