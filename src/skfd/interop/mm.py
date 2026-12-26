"""Compile ordinary Metamath statements into the same LIR as Python build units."""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from skfd.core.lir import (
    Axiom,
    CompressedProof,
    ConstDecl,
    DisjointVar,
    EssentialHyp,
    FloatingHyp,
    LIRStmt,
    ScopeEnter,
    ScopeExit,
    Theorem,
    VarDecl,
)
from skfd.core.origin import OriginRecord, OriginTable
from skfd.core.symbols import SymbolInterner, SymbolKind
from skfd.core.unit import ProofUnitIR, UnitKind
from skfd.verifier.mmverify import MMError, toks


def has_includes(data: bytes) -> bool:
    """Recognize active directives without reading paths inside comments."""
    comment = False
    for match in re.finditer(rb"\$[()\[]", data):
        word = match.group()
        if word == b"$(":
            comment = True
        elif word == b"$)":
            comment = False
        elif not comment:
            return True
    return False


Comment = list[tuple[int, str]]
DescriptionHandler = Callable[[Path, int, str, str, Comment], None]
CommentHandler = Callable[[Comment], None]


class _Tokens(toks):
    leading: Comment | None = None

    def readf(self) -> str | None:
        # File selection belongs to the resolver below, never the process cwd.
        return self.read()

    def readstat(self) -> tuple[list[str], int]:
        """Batch ordinary tokens. Leave every delimiter to the original lexer."""
        start = self.line_num
        body: list[str] = []
        while (word := self.readc()) != "$.":
            if word is None:
                raise MMError("EOF before $.")
            body.append(word)
            buf = self.tokbuf
            if buf and "$(" not in buf and "$." not in buf:
                body.extend(reversed(buf))
                buf.clear()
            else:
                while buf and buf[-1] not in ("$(", "$."):
                    body.append(buf.pop())
        return body, start


class _DescriptionTokens(_Tokens):
    """Retain only the last comment before a statement, using the same lexer."""

    _recording = False
    on_comment: CommentHandler | None = None

    def _skip_comment(self) -> None:
        self.leading = []
        self._recording = True
        super()._skip_comment()
        self._recording = False
        if self.on_comment:
            self.on_comment(self.leading)

    def read(self) -> str | None:
        word = self.tokbuf.pop() if self.tokbuf else super().read()
        if self._recording and self.leading is not None and word and word != "$)":
            self.leading.append((self.line_num, word))
        return word


@dataclass
class IncludeGraph:
    root: Path
    seen: set[Path] = field(default_factory=set)
    active: list[Path] = field(default_factory=list)
    edges: list[dict[str, object]] = field(default_factory=list)
    # Only the physical read changes. Resolve includes and report sites in the source tree.
    overlay: Mapping[Path, Path] = field(default_factory=dict)
    absent: set[Path] = field(default_factory=set)

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def resolve(self, parent: Path, filename: str, line: int) -> Path:
        if Path(filename).is_absolute():
            raise ValueError(f"{parent}:{line}: absolute include {filename!r}")
        # Prefer the including file's directory, then the package root.
        for base in (parent.parent, self.root):
            child = Path(os.path.abspath(base / filename))
            if not child.is_relative_to(self.root) or child.resolve() != child:
                raise ValueError(
                    f"{parent}:{line}: include outside package or through a symlink: {filename}"
                )
            if child not in self.absent and self.overlay.get(child, child).is_file():
                self.edges.append(
                    {
                        "from": self.relative(parent),
                        "line": line,
                        "to": self.relative(child),
                        "reused": child in self.seen,
                    }
                )
                return child
        raise ValueError(f"{parent}:{line}: missing inclusion {filename!r}")


Statement = tuple[Path, int, str, str, list[str]]
FileReader = Callable[[Path], Iterator[Statement]]


def stream_statements(
    path: Path,
    stream: TextIO,
    *,
    describe: DescriptionHandler | None = None,
    on_comment: CommentHandler | None = None,
    line_offset: int = 0,
) -> Iterator[Statement]:
    """Lex one physical stream. Include directives are still unexpanded."""
    tokens = _DescriptionTokens(stream) if describe or on_comment else _Tokens(stream)
    tokens.line_num = line_offset
    while True:
        tokens.leading = None
        if isinstance(tokens, _DescriptionTokens):
            tokens.on_comment = on_comment
        word = tokens.readc()
        if isinstance(tokens, _DescriptionTokens):
            tokens.on_comment = None  # Never change sections inside a statement.
        if word is None:
            break
        leading = tokens.leading
        line = tokens.line_num
        if word == "$[":
            filename = tokens.readc()
            if not filename or "$" in filename or tokens.readc() != "$]":
                raise ValueError(f"{path}:{line}: invalid inclusion")
            yield path, line, "", "$[", [filename]
            continue
        if word in ("${", "$}"):
            yield path, line, "", word, []
            continue
        label = ""
        if word not in ("$c", "$v", "$d"):
            label = word
            word = tokens.readc() or ""
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", label) or word not in (
                "$a",
                "$e",
                "$f",
                "$p",
            ):
                raise ValueError(f"{path}:{line}: invalid statement near {label!r}")
        body, _ = tokens.readstat()
        if not body:
            raise ValueError(f"{path}:{line}: empty {word}")
        if describe and word in ("$a", "$p"):
            describe(path, line, label, word, leading or [])
        yield path, line, label, word, body


def read_statements(
    path: Path,
    *,
    physical: Path | None = None,
    describe: DescriptionHandler | None = None,
    on_comment: CommentHandler | None = None,
) -> Iterator[Statement]:
    with (physical or path).open(encoding="utf-8") as stream:
        yield from stream_statements(
            path, stream, describe=describe, on_comment=on_comment
        )


def iter_statements(
    path: Path,
    graph: IncludeGraph,
    *,
    describe: DescriptionHandler | None = None,
    on_comment: CommentHandler | None = None,
    reader: FileReader | None = None,
) -> Iterator[Statement]:
    if path in graph.active:
        chain = " -> ".join(graph.relative(p) for p in [*graph.active, path])
        raise ValueError(f"Cyclic include: {chain}")
    if path in graph.seen:
        return
    graph.seen.add(path)
    graph.active.append(path)
    statements = (
        reader(path)
        if reader
        else read_statements(
            path,
            physical=graph.overlay.get(path),
            describe=describe,
            on_comment=on_comment,
        )
    )
    for statement in statements:
        if statement[3] != "$[":
            yield statement
            continue
        _, line, _, _, filenames = statement
        yield from iter_statements(
            graph.resolve(path, filenames[0], line),
            graph,
            describe=describe,
            on_comment=on_comment,
            reader=reader,
        )
    graph.active.pop()


def collect(entry: Path, root: Path, dest: Path) -> list[dict[str, object]]:
    """Use the compiler's tokenizer to freeze exactly the reachable files."""
    root = root.resolve()
    if entry.is_symlink() or not entry.resolve().is_relative_to(root):
        raise ValueError("Invalid Metamath entry")
    graph = IncludeGraph(root)
    for _ in iter_statements(entry.resolve(), graph):
        pass
    for source in sorted(graph.seen):
        target = dest / source.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return graph.edges


class _Names:
    def __init__(self) -> None:
        self.local: dict[str, int] = {}
        self.imported: dict[str, int | None] = {}

    def bind(self, name: str, token: int, owner: str) -> None:
        if self.imported.setdefault(name, token) != token:
            self.imported[name] = None
        self.imported[owner + "::" + name] = token

    def resolve(self, name: str) -> int:
        if name in self.local:
            return self.local[name]
        if name not in self.imported:
            raise ValueError(f"Unknown or inactive symbol {name!r}")
        sid = self.imported[name]
        if sid is None:
            raise ValueError(f"Ambiguous symbol {name!r}, use unit::{name}")
        return sid


def read_unit(
    path: Path,
    *,
    name: str,
    kind: UnitKind,
    interner: SymbolInterner,
    origins: OriginTable,
    dependencies: Mapping[str, Mapping[str, int]],
    root: Path | None = None,
) -> ProofUnitIR:
    """Resolve only explicit imports. The linked artifact still needs verification."""
    math, labels = _Names(), _Names()
    for dep, exports in dependencies.items():
        for token, sid in exports.items():
            sym = interner.get(sid)
            if sym is None:
                raise ValueError(f"Unknown symbol from {dep}")
            namespace = labels if sym.kind == "Label" else math
            namespace.bind(token, sid, dep)

    unit_ref = origins.intern(OriginRecord(name, str(path), 1))
    statements: list[LIRStmt] = []
    public: dict[str, int] = {}
    defined: set[str] = set()
    scoped: list[list[tuple[_Names, str]]] = [[]]
    file = path
    line = 1
    origin = unit_ref

    def declare(token: str, category: SymbolKind, export: bool) -> int:
        namespace = labels if category == "Label" else math
        if (
            "$" in token
            or token in namespace.local
            or (category == "Label" and token in defined)
        ):
            raise ValueError(f"Invalid or duplicate declaration {token!r}")
        if token in namespace.imported:
            raise ValueError(f"Local declaration would shadow import {token!r}")
        if category == "Label":
            defined.add(token)
        sid = interner.intern(
            origin_module_id=name, local_name=token, kind=category, origin_ref=origin
        )
        namespace.local[token] = sid
        if export:
            if token in public:
                raise ValueError(f"Ambiguous export {token!r}")
            public[token] = sid
        elif len(scoped) > 1:
            scoped[-1].append((namespace, token))
        return sid

    try:
        for file, line, label, op, body in iter_statements(
            path.resolve(), IncludeGraph((root or path.parent).resolve())
        ):
            origin = origins.intern(OriginRecord(name, str(file), line))
            i = len(statements)
            outer = len(scoped) == 1
            st: LIRStmt
            if op == "${":
                scoped.append([])
                st = ScopeEnter(i, origin)
            elif op == "$}":
                if outer:
                    raise ValueError("Unexpected $}")
                for ns, tok in scoped.pop():
                    del ns.local[tok]
                st = ScopeExit(i, origin)
            elif op == "$c":
                if not outer:
                    raise ValueError("Nested $c")
                st = ConstDecl(i, origin, [declare(t, "Const", True) for t in body])
            elif op == "$v":
                st = VarDecl(i, origin, [declare(t, "Var", outer) for t in body])
            elif kind == "foundation" and outer and op in ("$e", "$d"):
                raise ValueError(f"Scope {op} in a block before exporting a foundation")
            elif op == "$d":
                st = DisjointVar(i, origin, [math.resolve(t) for t in body])
            elif op == "$f":
                if len(body) != 2:
                    raise ValueError("Invalid $f")
                tc, var = map(math.resolve, body)
                st = FloatingHyp(
                    i,
                    origin,
                    declare(label, "Label", outer and kind == "foundation"),
                    tc,
                    var,
                )
            elif op == "$p":
                if "$=" not in body:
                    raise ValueError("Missing $=")
                split = body.index("$=")
                proof = body[split + 1 :]
                if not split or not proof:
                    raise ValueError("Empty theorem or proof")
                packed = None
                if proof[0] == "(":
                    stop = proof.index(")")
                    table = [labels.resolve(t) for t in proof[1:stop]]
                    code = "".join(proof[stop + 1 :])
                    if not re.fullmatch("[A-Z]+", code):
                        raise ValueError("Invalid compressed proof")
                    packed = CompressedProof(table, code)
                    steps = []
                else:
                    steps = [labels.resolve(t) for t in proof]
                formula = [math.resolve(t) for t in body[:split]]
                sid = declare(label, "Label", True)
                st = Theorem(i, origin, sid, formula[0], formula[1:], steps, packed)
            else:
                formula = [math.resolve(t) for t in body]
                sid = declare(label, "Label", op == "$a")
                st = (Axiom if op == "$a" else EssentialHyp)(
                    i, origin, sid, formula[0], formula[1:]
                )
            statements.append(st)
        if len(scoped) != 1:
            raise ValueError("Unclosed block")
        if not statements:
            raise ValueError("Empty Metamath unit")
    except ValueError as exc:
        raise ValueError(f"{file}:{line}: {exc}") from exc
    return ProofUnitIR(name, unit_ref, name, statements, list(public.values()), kind)
