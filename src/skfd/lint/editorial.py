"""Narrow, optional set.mm conventions. Leave editorial judgment to the author."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator

from skfd.analysis import Queries, Site

from .model import Context

CREDIT = re.compile(r"\((?:Contributed|Revised|Proof shortened) by [^()]+\)")
_ALT = re.compile(r"Alternate (?:proof|version) of ~ ([a-zA-Z0-9_.-]+)")
_ISSUE = re.compile(r"https?://github\.com/[\w.-]+/[\w.-]+/issues/\d+\b")


def prose(q: Queries, k: str) -> Iterator[tuple[int, str]]:
    """Do not match example formulas or bridge the text on either side."""
    math = False
    for line, w in q.description(k):
        if "`" in w:
            if w.count("`") % 2:
                math = not math
            yield line, "`"
        elif not math:
            yield line, w


def credits(q: Queries, k: str) -> list[str]:
    return CREDIT.findall(" ".join(w for _, w in prose(q, k)))


def _alt(q: Queries, k: str) -> str | None:
    main = k[:-3]
    if main not in q.declarations or q.declarations[main].kind != "$p":
        return None
    text = " ".join(w for _, w in prose(q, k))
    match = _ALT.match(text)
    if match and match[1] in (main, main + "."):
        return None
    return main


def alternates(ctx: Context) -> None:
    q, base = ctx.facts, ctx.revisions.base
    for d in ctx.theorems():
        k = d.site.label
        if not k.endswith("ALT") or not (main := _alt(q, k)):
            continue
        if (
            base
            and k in base.declarations
            and base.declarations[k].kind == "$p"
            and _alt(base, k) == main
        ):
            continue
        ctx.observe(
            d.site,
            f"Check opening for alternate proof of ~ {main}",
            {"original": main},
            q.declarations[main].site,
        )


def _reversed(q: Queries, k: str) -> bool:
    tags = credits(q, k)
    if not tags or tags[0].startswith("(Contributed by "):
        return False
    return any(tag.startswith("(Contributed by ") for tag in tags[1:])


def credit_order(ctx: Context) -> None:
    base = ctx.revisions.base
    for d in ctx.assertions():
        k = d.site.label
        if _reversed(ctx.facts, k) and not (
            base
            and k in base.declarations
            and base.declarations[k].kind in ("$p", "$a")
            and _reversed(base, k)
        ):
            ctx.emit(d.site, "Contribution tag follows a revision or shortening tag")


def _issues(q: Queries) -> Iterator[tuple[str, str, int]]:
    for k, d in q.declarations.items():
        if d.kind in ("$p", "$a"):
            for line, word in prose(q, k):
                if "github.com/" in word:
                    for url in _ISSUE.findall(word):
                        yield k, url, line


def issue_links(ctx: Context) -> None:
    base = ctx.revisions.base
    prior = Counter((k, url) for k, url, _ in _issues(base)) if base else Counter()
    for k, url, line in _issues(ctx.facts):
        if prior[k, url]:
            prior[k, url] -= 1
            continue
        d = ctx.facts.declarations[k]
        ctx.observe(
            Site(d.site.path, line, k),
            f"Review GitHub issue link in description: {url}",
            {"url": url},
        )
