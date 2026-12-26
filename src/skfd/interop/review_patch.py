"""Strict unified diffs for read-only lint. No checkout, offset search or external filters."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from hashlib import sha1, sha256
from io import BytesIO
from pathlib import Path

from skfd.analysis import ChangeLog

_RANGE = re.compile(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?")
_INDEX = re.compile(rb"index ([a-f0-9]{4,64})\.\.([a-f0-9]{4,64})(?: 100(?:644|755))?")
_NO_EOL = b"\\ No newline at end of file"


@dataclass
class Version:
    files: dict[Path, Path] = field(default_factory=dict)
    absent: set[Path] = field(default_factory=set)


@dataclass
class ReviewPatch:
    before: Version = field(default_factory=Version)
    after: Version = field(default_factory=Version)
    entries: list[Path] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)

    def changes(self, entry: Path) -> ChangeLog | None:
        table = entry.with_name("changes-set.txt")
        if entry.name != "set.mm" or (
            table not in self.after.files and not table.is_file()
        ):
            return None
        if table in self.before.absent or table in self.after.absent:
            raise ValueError("Expected an existing changes-set.txt on both sides")
        return ChangeLog.compare(
            self.before.files.get(table, table),
            self.after.files.get(table, table),
            logical=table,
        )


@dataclass(frozen=True)
class Hunk:
    old: int
    new: int
    left: list[bytes]
    right: list[bytes]


def _hunk(lines: list[bytes], i: int) -> tuple[Hunk, int]:
    m = _RANGE.fullmatch(lines[i].rstrip(b"\r\n"))
    if not m:
        raise ValueError(f"Invalid unified range at patch line {i+1}")
    na, nb = int(m[2] or b"1"), int(m[4] or b"1")
    old, new = int(m[1]) - int(na > 0), int(m[3]) - int(nb > 0)
    if min(old, new) < 0 or na + nb == 0:
        raise ValueError(f"Invalid patch coordinates at line {i+1}")
    i += 1
    a: list[bytes] = []
    b: list[bytes] = []
    while len(a) < na or len(b) < nb:
        if i == len(lines) or lines[i][:1] not in (b" ", b"-", b"+", b"\n"):
            raise ValueError(f"Truncated hunk at patch line {i+1}")
        code, body = lines[i][:1], lines[i][1:]
        if code == b"\n":
            body = b"\n"
        i += 1
        if i < len(lines) and lines[i].rstrip(b"\r\n") == _NO_EOL:
            body = body.removesuffix(b"\n")
            i += 1
        if code != b"+":
            a.append(body)
        if code != b"-":
            b.append(body)
    if (len(a), len(b)) != (na, nb):
        raise ValueError("Hunk line counts disagree with its header")
    return Hunk(old, new, a, b), i


def _name(raw: bytes) -> str:
    name = raw[4:].rstrip(b"\r\n").split(b"\t", 1)[0].decode("utf-8")
    if name == "/dev/null":
        return ""
    if (
        not name
        or name.startswith('"')
        or "\\" in name
        or ":" in name
        or "\0" in name
        or any(part in ("", "..", ".", ".git") for part in name.split("/"))
    ):
        raise ValueError(f"Unsafe or unsupported patch path {name!r}")
    return name


@dataclass(frozen=True)
class Edit:
    name: str
    created: bool
    deleted: bool
    ids: tuple[bytes, bytes] | None
    hunks: list[Hunk]


def _edits(raw: bytes) -> Iterator[Edit]:
    lines = BytesIO(raw).readlines()
    i = 0
    while i < len(lines):
        ids = None
        git_paths = None
        if lines[i].startswith(b"diff --git "):
            git_paths = lines[i].rstrip(b"\r\n").decode("utf-8")
            i += 1
            while i < len(lines) and not lines[i].startswith(b"--- "):
                header = lines[i].rstrip(b"\r\n")
                if match := _INDEX.fullmatch(header):
                    if ids is not None:
                        raise ValueError("Repeated Git index header")
                    ids = (match[1], match[2])
                elif not re.fullmatch(
                    rb"(?:new file|deleted file|new|old) mode 100(?:644|755)", header
                ):
                    raise ValueError(f"Unsupported Git metadata at patch line {i+1}")
                i += 1
        if (
            i + 1 >= len(lines)
            or not lines[i].startswith(b"--- ")
            or not lines[i + 1].startswith(b"+++ ")
        ):
            raise ValueError(f"Expected unified file headers at patch line {i+1}")
        a, b = _name(lines[i]), _name(lines[i + 1])
        if (not a or a.startswith("a/")) and (not b or b.startswith("b/")):
            a, b = a[2:], b[2:]
        if not (a or b) or (a and b and a != b):
            raise ValueError(
                "Expected matching patch paths. Use --no-renames for moves"
            )
        name = a or b
        if git_paths and git_paths not in (
            f"diff --git a/{name} b/{name}",
            f"diff --git {name} {name}",
        ):
            raise ValueError("Git and unified patch paths disagree")
        i += 2
        hunks = []
        while i < len(lines) and lines[i].startswith(b"@@"):
            h, i = _hunk(lines, i)
            hunks.append(h)
        if not hunks:
            raise ValueError(f"No text hunks for {a or b}")
        yield Edit(a or b, not a, not b, ids, hunks)


def _apply(source: bytes, edit: Edit, reverse: bool) -> bytes:
    # Keep the unchanged spans verbatim, including line endings. A position
    # and every old/context line must match. Never search for a nearby match.
    stream = BytesIO(source)
    out = BytesIO()
    pos = offset = 0
    unterminated = False
    for h in edit.hunks:
        old, new, left, right = (
            (h.new, h.old, h.right, h.left)
            if reverse
            else (h.old, h.new, h.left, h.right)
        )
        if unterminated or any(not s.endswith(b"\n") for s in right[:-1]):
            raise ValueError(f"{edit.name}: misplaced end-of-file marker")
        unterminated = bool(right and not right[-1].endswith(b"\n"))
        if old < pos or new != old + offset:
            raise ValueError(f"{edit.name}: overlapping or inconsistent hunk positions")
        while pos < old:
            line = stream.readline()
            if not line or not line.endswith(b"\n"):
                raise ValueError(
                    f"{edit.name}: hunk extends past the end of the source"
                )
            out.write(line)
            pos += 1
        for line in left:
            if not line or stream.readline() != line:
                raise ValueError(f"{edit.name}:{pos+1}: patch context mismatch")
            pos += 1
        out.writelines(right)
        offset += len(right) - len(left)
    tail = stream.read()
    if unterminated and tail:
        raise ValueError(f"{edit.name}: misplaced end-of-file marker")
    out.write(tail)
    return out.getvalue()


def _matches(data: bytes, oid: bytes) -> bool:
    if not oid.strip(b"0"):
        return not data
    # Git may use SHA-1 or SHA-256 object names, also in abbreviated form.
    for digest in (sha1, sha256):
        h = digest(f"blob {len(data)}\0".encode())
        h.update(data)
        if h.hexdigest().encode().startswith(oid):
            return True
    return False


def materialize(
    raw: bytes, root: Path, folder: Path, *, head: bool = False
) -> ReviewPatch:
    patch = ReviewPatch()
    for edit in _edits(raw):
        path = root / edit.name
        if path.suffix != ".mm" and path.name != "changes-set.txt":
            patch.ignored.append(edit.name)
            continue
        if not path.is_relative_to(root) or path.resolve() != path:
            raise ValueError(f"Patch path outside root or through symlink: {path}")
        if path in patch.before.files:
            raise ValueError(f"Repeated patch for {path}")
        absent = edit.deleted if head else edit.created
        if (absent and path.exists()) or (not absent and not path.is_file()):
            raise ValueError(
                f"{edit.name}: unexpected file state on the supplied side of the patch"
            )
        source = b"" if absent else path.read_bytes()
        other = _apply(source, edit, head)
        before, after = (other, source) if head else (source, other)
        if (edit.created and before) or (edit.deleted and after):
            raise ValueError(f"{edit.name}: incomplete creation or deletion")
        if edit.ids and (
            not _matches(before, edit.ids[0]) or not _matches(after, edit.ids[1])
        ):
            raise ValueError(f"{edit.name}: Git blob ID mismatch")
        # Never use a path from the patch as an output filename.
        for side, v, data, missing in (
            ("base", patch.before, before, edit.created),
            ("head", patch.after, after, edit.deleted),
        ):
            storage = folder / f"{side}-{len(v.files)}"
            storage.write_bytes(data)
            v.files[path] = storage
            if missing:
                v.absent.add(path)
        entry = path if path.suffix == ".mm" else path.with_name("set.mm")
        if entry not in patch.entries:
            patch.entries.append(entry)
    return patch
