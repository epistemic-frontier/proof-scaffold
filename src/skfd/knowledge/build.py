"""Offline, atomic construction of a verified assertion and concept index."""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from skfd.verifier import mmverify

SCHEMA = "skfd.knowledge.v1"
DDL = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE line (number INTEGER PRIMARY KEY, text TEXT NOT NULL);
CREATE TABLE line_ending (number INTEGER PRIMARY KEY, ending TEXT NOT NULL);
CREATE TABLE node (
 sid INTEGER PRIMARY KEY, label TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
 statement TEXT NOT NULL, hypotheses TEXT NOT NULL, dv TEXT NOT NULL,
 logical INTEGER NOT NULL, line INTEGER NOT NULL,
 module TEXT NOT NULL, origin TEXT, doc TEXT NOT NULL, wiki TEXT NOT NULL);
CREATE TABLE dependency (src INTEGER, dst INTEGER, PRIMARY KEY(src,dst)) WITHOUT ROWID;
CREATE TABLE implication (src TEXT, dst TEXT, law INTEGER PRIMARY KEY);
CREATE TABLE requirement (class TEXT, law INTEGER, PRIMARY KEY(class,law)) WITHOUT ROWID;
"""


@dataclass(frozen=True)
class Info:
    module: str
    origin: dict[str, object] | None
    doc: str = ""
    wiki: str = ""


def _split(tokens: list[str], op: str) -> list[list[str]]:
    """Split a parenthesized connective only at its outermost level."""
    if tokens[:1] != ["("] or tokens[-1:] != [")"]:
        return []
    start = 1
    parts = []
    depth = 0
    for i, t in enumerate(tokens[1:-1], 1):
        if t == "(":
            depth += 1
        elif t == ")":
            depth -= 1
            if depth < 0:
                return []
        elif depth == 0 and t == op:
            parts.append(tokens[start:i])
            start = i + 1
    if depth or not parts:
        return []
    return [*parts, tokens[start:-1]]


def _members(
    tokens: list[str], subjects: set[str], constants: set[str]
) -> Iterator[tuple[str, str]]:
    if (
        len(tokens) == 3
        and tokens[1] == "e."
        and tokens[0] in subjects
        and tokens[2] in constants
    ):
        yield tokens[0], tokens[2]
    else:
        for part in _split(tokens, "/\\"):
            yield from _members(part, subjects, constants)


class _Tokens(mmverify.toks):
    start = 0

    def readf(self) -> str | None:
        token = self.read()
        if token == "$[":
            raise ValueError(
                "index expects a self-contained .mm file, expand includes first"
            )
        if token in ("$a", "$p"):
            self.start = self.line_num
        return token


class _Indexer(mmverify.MM):
    """Use the verifier's active scope and decoder, including compressed Z references."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        tokens: _Tokens,
        info: Mapping[str, Info],
        source: str,
        wiki: Path | None,
    ) -> None:
        init: Callable[[], None] = super().__init__
        init()
        self.conn = conn
        self.tokens = tokens
        self.info = info
        self.source = source
        self.wiki = wiki
        self.ids: dict[str, int] = {}
        self.constants: set[str] = set()
        self.deps: set[int] = set()
        self.identity = hashlib.sha256(SCHEMA.encode())

    def compressed_steps(
        self, stat: list[str], proof: list[str]
    ) -> Iterator[str | int | None]:
        # Observe the stream consumed by the verifier, including only labels it
        # actually uses. Header entries and saved-stack references are not calls.
        for step in super().compressed_steps(stat, proof):
            if isinstance(step, str) and step in self.ids:
                self.deps.add(self.ids[step])
            yield step

    def verify(self, stat_label: str, stat: list[str], proof: list[str]) -> None:
        self.deps.clear()
        super().verify(stat_label, stat, proof)
        if proof[0] != "(":
            self.deps.update(self.ids[x] for x in proof if x in self.ids)

    def record_assertion(self, label: str, kind: str, stat: list[str]) -> None:
        super().record_assertion(label, kind, stat)
        sid = len(self.ids) + 1
        self.ids[label] = sid
        hypotheses = self.hypothesis_order[label]
        dv = sorted(self.labels[label][1][0])
        line = self.tokens.start
        info = self.info.get(label) or Info(
            self.source, dict(module=self.source, file=self.source, line=line)
        )
        wiki = info.wiki
        if self.wiki is not None:
            path = self.wiki / (label + ".md")
            if label != "README" and path.is_file() and not path.is_symlink():
                wiki = path.read_text(encoding="utf-8")
        self.identity.update(
            json.dumps(
                [label, info.module, info.origin, info.doc, wiki], sort_keys=True
            ).encode()
        )
        row = (
            sid,
            label,
            "theorem" if kind == "$p" else "axiom",
            " ".join(stat),
            json.dumps(hypotheses),
            json.dumps(dv),
            int(stat[0] == "|-"),
            line,
            info.module,
            json.dumps(info.origin),
            info.doc,
            wiki,
        )
        self.conn.execute("INSERT INTO node VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", row)
        if kind == "$p":
            self.conn.executemany(
                "INSERT INTO dependency VALUES(?,?)",
                ((sid, d) for d in sorted(self.deps)),
            )
        if stat[0] == "class" and len(stat) == 2 and not hypotheses and kind == "$a":
            self.constants.add(stat[1])
        if stat[0] != "|-":
            return
        subjects = {s[1] for _, k, s in hypotheses if k == "$f" and s[0] == "class"}
        if not subjects:
            return
        essentials = [
            list(s[1:]) for _, k, s in hypotheses if k == "$e" and s[0] == "|-"
        ]
        parts = _split(stat[1:], "->")
        conditions: set[tuple[str, str]] = set()
        if len(parts) == 2:
            left, right = parts
            conditions.update(_members(left, subjects, self.constants))
            if (
                len(left) == len(right) == 3
                and not dv
                and all(k == "$f" for _, k, _ in hypotheses)
            ):
                for x, b in _members(right, subjects, self.constants):
                    if (x, left[2]) in conditions:
                        self.conn.execute(
                            "INSERT INTO implication VALUES(?,?,?)", (left[2], b, sid)
                        )
        for e in essentials:
            dual = _split(e, "->")
            conditions.update(
                _members(dual[1] if len(dual) == 2 else e, subjects, self.constants)
            )
        self.conn.executemany(
            "INSERT INTO requirement VALUES(?,?)",
            ((cl, sid) for cl in sorted({cl for _, cl in conditions})),
        )


def build(
    data: bytes,
    output: Path,
    *,
    source: str,
    info: Mapping[str, Info] | None = None,
    wiki: Path | None = None,
    expected: str | None = None,
    force: bool = False,
) -> None:
    """A failed verification must never publish a partial index."""
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None and expected != digest:
        raise ValueError("source SHA-256 mismatch")
    if output.exists() and not force:
        raise FileExistsError(f"{output} exists (pass --force to replace the index)")
    if output.is_symlink() or output.suffix == ".mm":
        raise ValueError("refusing to replace a symlink or a .mm source")
    if output.exists():
        if not output.is_file():
            raise ValueError("Expected an index file")
        try:
            with closing(
                sqlite3.connect(
                    output.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
                )
            ) as old_db:
                old_db.execute("PRAGMA trusted_schema=OFF")
                meta = dict(old_db.execute("SELECT key,value FROM meta"))
                if meta.get("schema") != SCHEMA:
                    raise ValueError("Refusing to overwrite an unrelated file")
        except sqlite3.Error as exc:
            raise ValueError("Refusing to overwrite an unrelated file") from exc
    if wiki is not None and not wiki.is_dir():
        raise ValueError("expected a wiki directory")
    text = data.decode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        db = Path(tmp) / "index.sqlite"
        with closing(sqlite3.connect(db)) as con:
            con.executescript(DDL)
            con.executemany(
                "INSERT INTO line VALUES(?,?)",
                enumerate((line.rstrip("\r\n") for line in io.StringIO(text)), 1),
            )
            # Keep the existing line API. Store only exceptions to LF so that
            # CRLF, mixed endings and a missing final newline survive replay.
            if "\r" in text or not text.endswith("\n"):
                con.executemany(
                    "INSERT INTO line_ending VALUES(?,?)",
                    (
                        (n, line[len(line.rstrip("\r\n")) :])
                        for n, line in enumerate(io.StringIO(text), 1)
                        if not line.endswith("\n") or line.endswith("\r\n")
                    ),
                )
            tokens = _Tokens(io.StringIO(text))
            meter = _Indexer(con, tokens, info or {}, source, wiki)
            old = mmverify.verbosity
            try:
                mmverify.verbosity = 0
                meter.read(tokens)
            finally:
                mmverify.verbosity = old
            if not meter.ids:
                raise ValueError("no assertions in database")
            meter.identity.update(json.dumps([source, digest]).encode())
            meta = dict(
                schema=SCHEMA,
                source=source,
                sha256=digest,
                snapshot=meter.identity.hexdigest(),
            )
            con.executemany("INSERT INTO meta VALUES(?,?)", meta.items())
            con.execute("CREATE INDEX callers ON dependency(dst,src)")
            con.commit()
        if force:
            os.replace(db, output)
        else:
            os.link(db, output)
