"""One pinned, read-only database per server. Both front ends call the same methods."""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
from collections import Counter, defaultdict, deque
from pathlib import Path
from threading import RLock

from .build import SCHEMA

Result = dict[str, object]
DISPLAY = "sid,label,kind,module,origin"


def _node(r: sqlite3.Row) -> Result:
    return dict(
        sid=r["sid"],
        label=r["label"],
        kind=r["kind"],
        origin_module_id=r["module"],
        origin=json.loads(r["origin"]),
    )


def _page(items: list[object], offset: int, limit: int) -> Result:
    return dict(
        items=items[offset : offset + limit],
        total=len(items),
        next_offset=offset + limit if offset + limit < len(items) else None,
    )


class Index:
    def __init__(self, path: Path) -> None:
        if not path.is_file():
            raise ValueError(f"Index not found: {path}. Run skfd index build first.")
        self.lock = RLock()
        self.db = sqlite3.connect(
            path.resolve().as_uri() + "?mode=ro&immutable=1",
            uri=True,
            check_same_thread=False,
        )
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute("PRAGMA trusted_schema=OFF")
            self.db.execute("PRAGMA query_only=ON")
            self.meta = dict(self.db.execute("SELECT key,value FROM meta"))
            if self.meta.get("schema") != SCHEMA:
                raise ValueError(
                    "Unsupported index schema, rebuild with skfd index build"
                )
            self.ids: dict[str, int] = {
                r[0]: r[1]
                for r in self.db.execute("SELECT label,sid FROM node ORDER BY sid")
            }
            self.edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
            incoming: Counter[str] = Counter()
            for src, dst, lab in self.db.execute(
                "SELECT src,dst,label FROM implication JOIN node ON sid=law ORDER BY law"
            ):
                self.edges[src].append((dst, lab))
                incoming[dst] += 1
            self.classes = sorted(self.edges.keys() | incoming.keys())
            self.conditions: dict[str, list[str]] = defaultdict(list)
            self.uses: dict[str, list[str]] = defaultdict(list)
            for cl, lab in self.db.execute(
                "SELECT class,label FROM requirement JOIN node ON sid=law ORDER BY class,law"
            ):
                self.uses[cl].append(lab)
                self.conditions[lab].append(cl)
            self.catalog = [
                dict(
                    name=c,
                    outgoing=len(self.edges.get(c, ())),
                    incoming=incoming[c],
                    laws=len(self.uses.get(c, ())),
                )
                for c in sorted(set(self.classes) | self.uses.keys())
            ]
            self.counts = dict(
                assertions=len(self.ids),
                dependencies=self.db.execute(
                    "SELECT count(*) FROM dependency"
                ).fetchone()[0],
                implications=sum(incoming.values()),
                linked_classes=len(self.classes),
                indexed_classes=len(self.catalog),
            )
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        self.db.close()

    def _id(self, label: str) -> int:
        if label not in self.ids:
            raise ValueError(f"Unknown assertion: {label}")
        return self.ids[label]

    def _row(self, label: str) -> sqlite3.Row:
        row: sqlite3.Row = self.db.execute(
            "SELECT * FROM node WHERE sid=?", (self._id(label),)
        ).fetchone()
        return row

    def _ids(self, sid: int, reverse: bool) -> list[int]:
        sql = (
            "SELECT src FROM dependency WHERE dst=? ORDER BY src"
            if reverse
            else "SELECT dst FROM dependency WHERE src=? ORDER BY dst"
        )
        return [r[0] for r in self.db.execute(sql, (sid,))]

    def source_bytes(self) -> bytes:
        """Recover exact verified bytes, including from pre-extension v1 indexes."""
        recorded = self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='line_ending'"
        ).fetchone()
        endings = (
            dict(self.db.execute("SELECT number,ending FROM line_ending"))
            if recorded
            else {}
        )
        buf = io.BytesIO()
        for number, line in self.db.execute(
            "SELECT number,text FROM line ORDER BY number"
        ):
            buf.write(line.encode())
            buf.write(endings.get(number, "\n").encode())
        data = buf.getvalue()
        if hashlib.sha256(data).hexdigest() == self.meta["sha256"]:
            return data
        if not recorded:
            # Old indexes had no per-line endings. Accept only an exact digest.
            for base in (data.removesuffix(b"\n"), data):
                for candidate in (base, base.replace(b"\n", b"\r\n")):
                    if hashlib.sha256(candidate).hexdigest() == self.meta["sha256"]:
                        return candidate
        raise ValueError("Cannot recover pinned source digest. Rebuild the index.")

    def index_info(self) -> Result:
        """Describe the pinned source digest, snapshot, schema and graph counts."""
        return dict(**self.meta, **self.counts)

    def witness_scopes(self) -> Result:
        """Discover witness joins, synchrony, rigidity, bracket charts, observer covers, reverse rules and coherent_lifts with joint_design hints. These are candidates only."""
        from skfd.proof.scopes import discover
        from skfd.proof.slice import Contract, Hypothesis
        from collections.abc import Iterator

        def contracts() -> Iterator[tuple[str, Contract]]:
            rows = self.db.execute(
                "SELECT label,statement,hypotheses,dv FROM node WHERE kind='theorem' ORDER BY sid"
            )
            for label, stat, hyps, dv in rows:
                yield (
                    label,
                    Contract(
                        tuple(
                            Hypothesis(t, k, tuple(f)) for k, t, f in json.loads(hyps)
                        ),
                        tuple(stat.split()),
                        frozenset((a, b) for a, b in json.loads(dv)),
                    ),
                )

        return discover(contracts(), self.meta["sha256"]).describe()

    def witness(self, spec: str) -> Result:
        """Analyze skfd.witness.v1 JSON text against this index. No paths or proof edits."""
        from skfd.proof.witness import Witness

        w = Witness.read(spec.encode("utf8"))
        w.check(self.meta["sha256"])
        for k in (*w.callers, *w.requirements):
            self._id(k)
        return {**w.describe(), "snapshot_checked": True}

    def search(
        self, query: str = "", mode: str = "label", offset: int = 0, limit: int = 20
    ) -> Result:
        """Search labels, statements or wiki text. Use mode label, statement or wiki."""
        if mode not in ("label", "statement", "wiki"):
            raise ValueError("Unknown search mode")
        sql = f" FROM node WHERE instr(lower({mode}),lower(?))"
        total = self.db.execute("SELECT count(*)" + sql, (query,)).fetchone()[0]
        rows = self.db.execute(
            f"SELECT {DISPLAY},substr({mode},1,300) AS snippet"
            + sql
            + " ORDER BY sid LIMIT ? OFFSET ?",
            (query, limit, offset),
        )
        return dict(
            items=[{**_node(r), "snippet": r["snippet"]} for r in rows],
            total=total,
            next_offset=offset + limit if offset + limit < total else None,
        )

    def assertion(self, label: str) -> Result:
        """Read an emitted assertion, its ordered mandatory hypotheses, DV pairs and provenance."""
        r = self._row(label)
        return {
            **_node(r),
            "conclusion": r["statement"],
            "hypotheses": [
                dict(label=k, kind=t, formula=" ".join(s))
                for k, t, s in json.loads(r["hypotheses"])
            ],
            "dv": json.loads(r["dv"]),
            "membership_classes": self.conditions.get(label, []),
            "line": r["line"],
            "docstring": r["doc"][:2000],
            "wiki": r["wiki"][:2000],
        }

    def proof_neighbors(
        self,
        label: str,
        direction: str = "depends_on",
        logical_only: bool = False,
        offset: int = 0,
        limit: int = 20,
    ) -> Result:
        """Page actual direct assertion references. Direction is depends_on or used_by. May reveal proofs."""
        if direction not in ("depends_on", "used_by"):
            raise ValueError("Invalid dependency direction")
        src, dst = ("src", "dst") if direction == "depends_on" else ("dst", "src")
        clause = f" FROM dependency JOIN node ON sid={dst} WHERE {src}=?" + (
            " AND logical=1" if logical_only else ""
        )
        sid = self._id(label)
        rows = self.db.execute(
            "SELECT label" + clause + " ORDER BY sid LIMIT ? OFFSET ?",
            (sid, limit, offset),
        )
        total = self.db.execute("SELECT count(*)" + clause, (sid,)).fetchone()[0]
        return dict(
            relation="actual_direct_references",
            label=label,
            direction=direction,
            logical_only=logical_only,
            items=[r[0] for r in rows],
            total=total,
            next_offset=offset + limit if offset + limit < total else None,
        )

    def mm_context(self, label: str, radius: int = 4) -> Result:
        """Read bounded emitted Metamath context. May reveal the original proof."""
        row = self._row(label)
        center = row["line"]
        lines = [
            dict(no=i, text=t)
            for i, t in self.db.execute(
                "SELECT number,text FROM line WHERE number BETWEEN ? AND ? ORDER BY number",
                (center - radius, center + radius),
            )
        ]
        return dict(
            sid=row["sid"],
            label=label,
            mm_line=center,
            origin=json.loads(row["origin"]),
            start=lines[0]["no"],
            end=lines[-1]["no"],
            lines=lines,
        )

    def concepts(self, query: str = "", offset: int = 0, limit: int = 20) -> Result:
        """List named classes indexed by membership conditions or same-object implications."""
        return _page(
            [x for x in self.catalog if query.casefold() in str(x["name"]).casefold()],
            offset,
            limit,
        )

    def _paths(
        self, start: str, before: str, exclude: list[str] | None
    ) -> dict[str, list[str]]:
        cutoff = self._id(before)
        for name in exclude or []:
            self._id(name)
        if start not in self.classes and start not in self.uses:
            raise ValueError(f"Unknown class: {start}")
        paths: dict[str, list[str]] = {start: []}
        todo = deque([start])
        while todo:
            x = todo.popleft()
            for y, n in self.edges.get(x, ()):
                if y in paths or self.ids[n] >= cutoff or n in (exclude or ()):
                    continue
                paths[y] = [*paths[x], n]
                todo.append(y)
        return paths

    def concept_path(
        self, start: str, target: str, before: str, exclude: list[str] | None = None
    ) -> Result:
        """Shortest class implication path strictly before a label. Exclude direct references only. No object-level proof."""
        if target not in self.classes and target not in self.uses:
            raise ValueError(f"Unknown class: {target}")
        path = self._paths(start, before, exclude).get(target)
        return dict(
            relation="class_implication_path",
            start=start,
            target=target,
            before=before,
            exclude=exclude or [],
            exclusion_scope="direct_only",
            found=path is not None,
            witness=[
                dict(label=x, statement=self._row(x)["statement"]) for x in path or []
            ],
            verified_application=False,
        )

    def theory_candidates(
        self,
        start: str,
        before: str,
        query: str = "",
        exclude: list[str] | None = None,
        offset: int = 0,
        limit: int = 20,
    ) -> Result:
        """Earlier law/class pairs with reachable membership conditions. Query filters labels. Check substitutions, hypotheses and DV separately."""
        paths = self._paths(start, before, exclude)
        hits: list[object] = []
        for c, via in paths.items():
            for label in self.uses.get(c, ()):
                if self.ids[label] >= self.ids[before]:
                    break
                if (
                    label not in (exclude or ())
                    and query.casefold() in label.casefold()
                ):
                    hits.append(dict(law=label, matched_class=c, via=via))
        return dict(
            relation="candidate_law_class_pairs",
            start=start,
            before=before,
            exclude=exclude or [],
            exclusion_scope="direct_only",
            verified_application=False,
            **_page(hits, offset, limit),
        )

    def legacy(
        self, api: str, sid: int = 0, query: str = "", context: int = 6
    ) -> Result:
        """Compatibility with the original skfd serve routes."""
        if api == "graph":
            nodes = [
                _node(r)
                for r in self.db.execute(
                    "SELECT " + DISPLAY + " FROM node ORDER BY sid"
                )
            ]
            edges: dict[int, list[int]] = {i: [] for i in self.ids.values()}
            reverse: dict[int, list[int]] = {i: [] for i in self.ids.values()}
            for src, dst in self.db.execute(
                "SELECT src,dst FROM dependency ORDER BY src,dst"
            ):
                edges[src].append(dst)
                reverse[dst].append(src)
            return dict(nodes=nodes, edges=edges, reverse_edges=reverse)
        if api == "search":
            rows = self.db.execute(
                """SELECT sid,label,kind,substr(wiki,1,300) AS snippet,
              10*(instr(lower(label),lower(?))>0)+5*(instr(lower(wiki),lower(?))>0) AS score
              FROM node WHERE score>0 ORDER BY score DESC,sid LIMIT 50""",
                (query, query),
            )
            return dict(results=[dict(r) for r in rows] if query else [])
        r = self.db.execute("SELECT * FROM node WHERE sid=?", (sid,)).fetchone()
        if r is None:
            raise ValueError("not found")
        if api == "mm_context":
            return self.mm_context(r["label"], max(0, min(context, 50)))
        return dict(
            node=_node(r),
            deps=self._ids(sid, False),
            reverse_deps=self._ids(sid, True),
            docstring=r["doc"],
            wiki=r["wiki"],
        )
