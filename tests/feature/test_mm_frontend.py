"""Contract controls for the private R22 MM front end."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from random import Random

import pytest

from benchmarks.project033.mm_frontend import (
    Backend,
    Edge,
    Plan,
    Rejected,
    backend,
    capture,
    compare,
)
from skfd.interop.mm import IncludeGraph, iter_statements
from skfd.verifier.mmverify import MMError


@pytest.fixture(scope="module")
def native() -> Backend:
    try:
        module = backend()
    except ModuleNotFoundError as exc:
        if exc.name != "skfd_analysis_baseline" or os.getenv("SKFD_R22_STRICT") == "1":
            raise
        pytest.skip("build the R22 research module to exercise the Rust front end")
    if not hasattr(module, "frontend") and os.getenv("SKFD_R22_STRICT") != "1":
        pytest.skip("the pre-R22 benchmark module lacks the frontend feature")
    return module


def put(root: Path, name: str, source: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source.encode())
    return path


def test_plan_binds_bytes_names_and_edges_but_not_absolute_root(tmp_path: Path) -> None:
    edge = Edge(0, 1, "child", 1, False)
    plan = Plan(
        tmp_path, (tmp_path / "a", tmp_path / "b"), (b"$[ child $]", b""), (edge,)
    )
    other = tmp_path / "other"
    assert (
        plan.identity()
        == replace(plan, root=other, paths=(other / "a", other / "b")).identity()
    )
    assert (
        plan.identity()
        != replace(plan, paths=(tmp_path / "a", tmp_path / "c")).identity()
    )
    assert (
        plan.identity() != replace(plan, contents=(plan.contents[0], b" ")).identity()
    )
    assert plan.identity() != replace(plan, edges=(replace(edge, line=2),)).identity()


def test_precedence_duplicate_resume_and_pinned_replay(
    tmp_path: Path, native: Backend
) -> None:
    entry = put(
        tmp_path,
        "top.mm",
        "$( $[ hidden $] $) $[ a/start.mm $] $[ ./a/x.mm $] z $a t $.",
    )
    put(tmp_path, "a/start.mm", "${ $[ x.mm $]\r\n$[ $( name $) end.mm $]")
    child = put(tmp_path, "a/x.mm", "$( local $) y $a T $.")
    put(tmp_path, "x.mm", "bad")
    put(tmp_path, "end.mm", "$} $( trailing $)")
    plan, result = capture(native, tmp_path, entry)
    report = compare(plan, result)
    assert report["counts"] == (4, 4, 4, 1, 3)
    assert plan.paths[2] == child
    assert plan.edges == (
        Edge(0, 1, "a/start.mm", 1, False),
        Edge(1, 1, "x.mm", 2, False),
        Edge(1, 2, "end.mm", 3, False),
        Edge(0, 1, "./a/x.mm", 2, True),
    )
    before = plan.identity()
    stamp = child.stat().st_mtime_ns
    child.write_bytes(child.read_bytes().replace(b"local", b"other"))
    os.utime(child, ns=(stamp, stamp))
    revised, new = capture(native, tmp_path, entry)
    assert revised.identity() != before and new[2] != result[2]
    child.unlink()
    entry.unlink()
    assert plan.replay(native, audit=True) == result
    assert plan.replay(native, audit=False) == (None, result[1], "", [])
    with pytest.raises(ValueError, match="include differs"):
        replace(plan, edges=plan.edges[1:]).replay(native, audit=True)


@pytest.mark.parametrize(
    ("text", "code", "message", "anchor"),
    [
        ("$[ missing $]", "missing", "missing inclusion", "$[ missing $]"),
        ("$[ ../escape $]", "outside", "outside package", "$[ ../escape $]"),
        ("$[ /forbidden $]", "absolute", "absolute include", "$[ /forbidden $]"),
        ("$[ a $b $]", "invalid_include", "invalid inclusion", "$["),
        ("$[ $]", "invalid_include", "invalid inclusion", "$["),
        ("$[ book.mm $]", "cycle", "Cyclic include", "$[ book.mm $]"),
        ("bad/label $a x $.", "statement", "invalid statement", "bad/label"),
        ("$p x $.", "statement", "invalid statement", "$p"),
        ("x $a $.", "empty", "empty $a", "x"),
        ("x $a x", "unterminated", "EOF before $.", "x"),
        ("$( no end", "unclosed_comment", "unclosed comment", "$("),
        ("$( x$( $)", "comment_delimiter", "unexpected comment delimiter", "x$("),
    ],
)
def test_failure_precedence_and_sites(
    tmp_path: Path, native: Backend, text: str, code: str, message: str, anchor: str
) -> None:
    entry = put(tmp_path, "book.mm", "$( 注 $)\r\n$c x $.\r" + text)
    with pytest.raises((ValueError, MMError)) as reference:
        list(iter_statements(entry, IncludeGraph(tmp_path)))
    assert message in str(reference.value)
    for audit in (True, False):
        with pytest.raises(Rejected) as rejected:
            capture(native, tmp_path, entry, audit=audit)
        err = rejected.value
        assert err.code == code
        file, start, end, line = err.site
        assert (file, line) == (0, 3)
        assert entry.read_bytes()[start:end].decode() == anchor
        assert not err.chain
        if isinstance(reference.value, ValueError) and code != "cycle":
            assert f"{entry}:{line}:" in str(reference.value)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink test")
def test_symlinks_never_authorize_a_read(tmp_path: Path, native: Backend) -> None:
    entry = put(tmp_path, "book.mm", "$[ alias/t.mm $]")
    put(tmp_path, "actual/t.mm", "$c x $.")
    (tmp_path / "alias").symlink_to(tmp_path / "actual", target_is_directory=True)
    with pytest.raises(Rejected, match="outside"):
        capture(native, tmp_path, entry)
    with pytest.raises(ValueError, match="symlink"):
        capture(native, tmp_path, tmp_path / "alias/t.mm")


def test_child_fault_wins_and_reports_nested_chain(
    tmp_path: Path, native: Backend
) -> None:
    root = put(tmp_path, "book.mm", "$c t $. $[ sub/a.mm $] bad")
    put(tmp_path, "sub/a.mm", "\r$[ child.mm $]")
    child = put(tmp_path, "sub/child.mm", "$( 你好 $)\n$[ book.mm $]")
    with pytest.raises(ValueError, match="Cyclic include"):
        list(iter_statements(root, IncludeGraph(tmp_path)))
    with pytest.raises(Rejected) as bad:
        capture(native, tmp_path, root)
    assert bad.value.code == "cycle"
    assert bad.value.site[::3] == (2, 2)
    assert [(i, line) for i, _, _, line in bad.value.chain] == [(0, 1), (1, 2)]
    child.write_bytes(b"a $a T $.\r\n\xff")
    with pytest.raises(Rejected) as invalid:
        capture(native, tmp_path, root)
    assert invalid.value.code == "utf8" and invalid.value.site == (2, 11, 12, 2)


def test_whitespace_and_comment_variations(tmp_path: Path, native: Backend) -> None:
    rng = Random(22)
    space = (
        " ",
        "\r\n",
        "\r",
        "\n",
        "\f",
        "\v",
        "\u00a0",
        "\u0085",
        "\u2028",
        "\x1c",
        "\x1f",
    )
    tokens = (
        "$c t $. $v x $. fx $f t x $. ${ $( first $) $( 中文 ~ a $) "
        "a $( inline $) $a t x $. $} $( $) p $p t x $= ( a ) AB $."
    ).split()
    for _ in range(80):
        source = "".join(rng.choice(space) + token for token in tokens)
        entry = put(tmp_path, "book.mm", source)
        plan, result = capture(native, tmp_path, entry)
        assert compare(plan, result)["words"] == len(tokens)


def test_empty_files_and_audit_guards(tmp_path: Path, native: Backend) -> None:
    entry = put(tmp_path, "book.mm", "$[ empty.mm $] $[ empty.mm $] $( tail $)")
    put(tmp_path, "empty.mm", "")
    plan, result = capture(native, tmp_path, entry)
    assert compare(plan, result)["counts"] == (2, 0, 2, 1, 2)
    error, counts, events, words = result
    with pytest.raises(AssertionError, match="position mismatch"):
        compare(plan, (error, counts, events, list(reversed(words))))
    with pytest.raises(AssertionError, match="events"):
        compare(plan, (error, counts, "bad", words))
    with pytest.raises(ValueError, match="complete"):
        compare(plan, plan.replay(native, audit=False))


def test_large_trace_is_transactional(tmp_path: Path, native: Backend) -> None:
    # Cross audit batch boundaries in both streams before changing file and failing.
    root = put(tmp_path, "book.mm", "$( 注 $) a $a T $. " * 25000 + "$[ child $]")
    child = put(tmp_path, "child", "bad")
    with pytest.raises(Rejected, match="statement"):
        capture(native, tmp_path, root)
    child.write_bytes(b"$c T $.")
    plan, result = capture(native, tmp_path, root)
    # This is syntax only. Duplicate labels are a later static check.
    assert compare(plan, result)["counts"] == (2, 25001, 1, 0, 2)


def test_exact_statement_capacity_and_failure(tmp_path: Path, native: Backend) -> None:
    entry = put(tmp_path, "book.mm", "$[ child $] $v x $.")
    put(tmp_path, "child", "$c T $.")
    plan, _ = capture(native, tmp_path, entry)
    assert len(plan.index(native, 2)) == 64
    with pytest.raises(ValueError, match="nonconsecutive"):
        replace(plan, edges=(replace(plan.edges[0], child=7),)).index(native, 2)
    with pytest.raises(ValueError, match="incomplete"):
        replace(
            plan,
            paths=(*plan.paths, tmp_path / "other"),
            contents=(*plan.contents, b"unused"),
        ).index(native, 2)
    for count in (0, 1, 3):
        with pytest.raises(ValueError, match="shape mismatch"):
            plan.index(native, count)
    with pytest.raises(ValueError, match="unterminated"):
        replace(plan, contents=(plan.contents[0], b"$c T")).index(native, 2)
    with pytest.raises(ValueError, match="include differs"):
        replace(plan, edges=()).index(native, 2)


linux_image = pytest.mark.skipif(
    not hasattr(os, "memfd_create"), reason="requires Linux memfd sealing"
)


@linux_image
def test_source_image_sites_pins_and_reader_lifetime(
    tmp_path: Path, native: Backend
) -> None:
    from contextlib import ExitStack

    from benchmarks.project033.mm_frontend.image import attach, publish

    entry = put(tmp_path, "main", "${ $[ child $] $[ child $] $}")
    child = put(tmp_path, "child", "$( 注 $)\r\nth $( inside $) $p T $= ax $.")
    plan, result = capture(native, tmp_path, entry)
    assert result[1] == (2, 3, 2, 1, 2)
    with ExitStack() as readers:
        with publish(native, plan, 3) as image:
            old = readers.enter_context(attach(image))
            assert old.count == 3 and old.files == 2
            assert old.row(0).file == old.row(2).file == 0
            s = old.row(1)
            assert (s.file, s.line) == (1, 2)
            assert old.read(1, s.start, s.label_end) == b"th"
            assert old.read(1, s.opcode, s.opcode + 2) == b"$p"
            assert (
                old.read(1, s.description_start, s.description_end).decode()
                == "$( 注 $)"
            )
            with pytest.raises(OSError):
                os.pwrite(image.fd, b"x", 0)
            for change in (
                replace(image, plan="0" * 64),
                replace(image, digest="0" * 64),
            ):
                with pytest.raises(ValueError, match="mismatch"), attach(change):
                    pytest.fail("wrong pin accepted")
        # The publishing descriptor is closed. The old view owns its lifetime.
        child.write_bytes(b"new $a T $.")
        fresh, _ = capture(native, tmp_path, entry)
        with publish(native, fresh, 3) as revised, attach(revised) as new:
            assert image.plan != revised.plan
            assert new.read(1) == child.read_bytes()
            assert old.read(1) == plan.contents[1]
            with pytest.raises(IndexError):
                new.row(-1)
            with pytest.raises(IndexError):
                new.row(3)
            with pytest.raises(ValueError):
                new.read(0, 0, len(entry.read_bytes()) + 1)
            with pytest.raises(ValueError):
                new.read(-1)
    with pytest.raises(ValueError):
        old.read(1)


@linux_image
def test_reject_unsealed_or_malformed_image(tmp_path: Path, native: Backend) -> None:
    import fcntl
    from hashlib import sha256
    from importlib import import_module
    from struct import pack_into

    from benchmarks.project033.mm_frontend.image import attach, publish

    shared = import_module("benchmarks.project030.native.shared_worker")
    plan, _ = capture(native, tmp_path, put(tmp_path, "main", "$c T $."))
    with publish(native, plan, 1) as image:
        raw = os.pread(image.fd, os.fstat(image.fd).st_size, 0)
    for offset, message in (
        (56, "table"),
        (64, "directory"),
        (96, "file id"),
        (104, "span"),
    ):
        # Even with the right digest reject bad offsets before any slice.
        buf = bytearray(raw)
        pack_into("<I", buf, offset, 2**32 - 1)
        with os.fdopen(
            os.memfd_create("test-033", os.MFD_ALLOW_SEALING), "wb"
        ) as stream:
            stream.write(buf)
            stream.flush()
            bad = replace(image, fd=stream.fileno(), digest=sha256(buf).hexdigest())
            with pytest.raises(ValueError, match="unsealed"), attach(bad):
                pytest.fail("missing seals")
            fcntl.fcntl(bad.fd, shared.ADD_SEALS, shared.SEALS)
            with pytest.raises(ValueError, match=message), attach(bad) as reader:
                reader.row(0)


def _need_tool(name: str) -> Path:
    path = os.getenv(name)
    if path and Path(path).is_file():
        return Path(path)
    if os.getenv("SKFD_R22_STRICT") == "1":
        pytest.fail(f"set {name} for R22")
    pytest.skip(f"set {name} for the optional worker exercise")


@linux_image
def test_shared_seed_does_not_authorize_a_cycle(
    tmp_path: Path, native: Backend
) -> None:
    from hashlib import sha256
    from importlib import import_module

    from benchmarks.project033.mm_frontend.image import attach, publish
    from skfd.proof.workspace import ProofWorkspace

    extension = _need_tool("SKFD_RPN_EXPERIMENT")
    shared = import_module("benchmarks.project030.native.shared_worker")
    path = put(tmp_path, "seed", "$c t $. ax $a t $. A $p t $= ax $. B $p t $= ax $.")
    plan, _ = capture(native, tmp_path, path)
    with publish(native, plan, 4) as image, attach(image) as reader:
        ws = ProofWorkspace(
            reader.read(0),
            verified_sha256=sha256(path.read_bytes()).hexdigest(),
            helpers={"A": {"B"}, "B": {"A"}},
        )
        a, b = ws.session("A"), ws.session("B")
        with shared.checkpoint_image(a) as first, shared.checkpoint_image(b) as second:
            with shared.shared_replay(extension, {"A": second}):
                wrong = a.start_attempt()
                wrong.replace_steps(0, 1, ("B",), revision=0)
                with pytest.raises(ValueError, match="binding mismatch"):
                    wrong.check()
            with shared.shared_replay(extension, {"A": first, "B": second}):
                left, right = a.start_attempt(), b.start_attempt()
                left.replace_steps(0, 1, ("B",), revision=0)
                right.replace_steps(0, 1, ("A",), revision=0)
                assert left.check().status == right.check().status == "accepted_locally"
                left.commit(revision=1)
                with pytest.raises(ValueError, match="dependency_cycle"):
                    right.commit(revision=1)
                assert (a.proof_tokens, b.proof_tokens) == (("B",), ("ax",))
                assert reader.read(0) == plan.contents[0]


@linux_image
def test_worker_sessions_and_independent_acceptance(native: Backend) -> None:
    from benchmarks.project033.mm_frontend.workers import team

    _need_tool("SKFD_RPN_EXPERIMENT")
    _need_tool("METAMATH_KNIFE")
    result = team()
    assert result["packed_checks"] == 4
    assert result["commit_order"] == ("syl", "mpd", "diamond")
    assert result["stale_packet"] == result["stale_attempt"] == "rejected"
    assert result["verifiers"] == {"knife": 0, "mmverify": 0}
    assert result["old_readers"] == "stable"


@pytest.mark.parametrize(
    ("first", "gap", "code", "site"),
    [
        (b"$p x $.\n", 0, "utf8", (0, 2)),
        (b"$p x $.\n", 100000, "statement", (0, 1)),
        (b"$( unfinished\r\n", 100000, "utf8", (0, 2)),
        (b"$[ child $]\r", 100000, "empty", (1, 1)),
        (b"th $p x\r\n", 100000, "utf8", (0, 2)),
    ],
)
def test_mixed_fault_precedence(
    native: Backend,
    tmp_path: Path,
    first: bytes,
    gap: int,
    code: str,
    site: tuple[int, int],
) -> None:
    entry = tmp_path / "main"
    put(tmp_path, "child", "bad $a $.")
    entry.write_bytes(first + b" " * gap + b"\xff")
    with pytest.raises(ValueError) as reference:
        list(iter_statements(entry, IncludeGraph(tmp_path)))
    if code == "utf8":
        assert isinstance(reference.value, UnicodeDecodeError)
    else:
        assert {"statement": "invalid statement", "empty": "empty $a"}[code] in str(
            reference.value
        )
    with pytest.raises(Rejected) as fault:
        capture(native, tmp_path, entry)
    assert fault.value.code == code and fault.value.site[::3] == site
