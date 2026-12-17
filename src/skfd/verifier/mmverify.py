# skfd/verifier/mmverify.py
#!/usr/bin/env python3
# mmverify.py -- Proof verifier for the Metamath language
# Copyright (C) 2002 Raph Levien raph (at) acm (dot) org
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License

# Usage:
#   $ python3 mmverify.py set.mm
#

from __future__ import annotations

import argparse
import collections
import itertools
import os.path
import re
import sys
from collections.abc import Iterator, Sequence
from typing import TextIO

verbosity = 1


class MMError(Exception):
    pass


class MMKeyError(MMError, KeyError):
    pass


def vprint(vlevel, *args):
    if verbosity >= vlevel:
        print(*args, file=sys.stderr)


class toks:
    def __init__(self, lines: TextIO) -> None:
        self.lines_buf = [lines]
        self.tokbuf: list[str] = []
        self.imported_files: set[str] = set()
        self._resume: list[tuple[list[str], int]] = []
        self.line_num = 0

    def read(self) -> str | None:
        while not self.tokbuf:
            if not self.lines_buf:
                return None
            line = self.lines_buf[-1].readline()
            if not line:
                self.lines_buf.pop().close()
                if not self._resume:
                    return None
                self.tokbuf, self.line_num = self._resume.pop()
            else:
                self.line_num += 1
                self.tokbuf = line.split()
                self.tokbuf.reverse()
        return self.tokbuf.pop()

    def _skip_comment(self) -> None:
        # Read raw tokens so an inclusion inside a comment stays inert.
        while True:
            tok = self.read()
            if tok is None:
                raise MMError("unclosed comment at end of file")
            if tok == "$)":
                return
            if "$(" in tok or "$)" in tok:
                raise MMError(f"unexpected comment delimiter in {tok!r}")

    def _include_token(self) -> str:
        while (tok := self.read()) == "$(":
            self._skip_comment()
        if tok is None:
            raise MMError("unclosed inclusion at end of file")
        return tok

    def readf(self) -> str | None:
        tok = self.read()
        while tok == "$[":
            filename = self._include_token()
            if filename == "$]" or self._include_token() != "$]":
                raise MMError("expected a filename followed by $] in inclusion")
            filename = os.path.realpath(filename)
            if filename not in self.imported_files:
                # Resume the parent line only after the included file ends.
                self.lines_buf.append(open(filename))
                self.imported_files.add(filename)
                self._resume.append((self.tokbuf, self.line_num))
                self.tokbuf = []
                self.line_num = 0
            tok = self.read()
        return tok

    def readc(self) -> str | None:
        while (tok := self.readf()) == "$(":
            self._skip_comment()
        return tok

    def readstat(self) -> tuple[list[str], int]:
        stat: list[str] = []
        start_line = self.line_num
        tok = self.readc()
        while tok != "$.":
            if tok is None:
                raise MMError("EOF before $.")
            stat.append(tok)
            tok = self.readc()
        return stat, start_line


class Frame:
    def __init__(self) -> None:
        self.c: set[str] = set()
        self.v: set[str] = set()
        self.d: set[tuple[str, str]] = set()
        # Insertion order gives the mandatory proof order, keys identify scope.
        self.hypotheses: dict[str, tuple[str, tuple[str, ...]]] = {}
        self.f_labels: dict[str, str] = {}


class FrameStack(list):
    def push(self):
        self.append(Frame())

    def add_c(self, tok):
        frame = self[-1]
        if tok in frame.c:
            raise MMError("const already defined in scope")
        if tok in frame.v:
            raise MMError("const already defined as var in scope")
        frame.c.add(tok)

    def add_v(self, tok: str) -> None:
        frame = self[-1]
        if self.lookup_v(tok):
            raise MMError("var already defined in scope")
        if self.lookup_c(tok):
            raise MMError("var already defined as const in scope")
        frame.v.add(tok)

    def add_f(self, var: str, kind: str, label: str) -> None:
        if not self.lookup_v(var):
            raise MMError(f"var in $f not defined: {var}")
        if not self.lookup_c(kind):
            raise MMError(f"const in $f not defined {kind}")
        frame = self[-1]
        if any(var in fr.f_labels for fr in self):
            raise MMError(f"var in $f already defined in scope: {var} ({label})")
        frame.hypotheses[label] = ("$f", (kind, var))
        frame.f_labels[var] = label

    def add_e(self, stat: list[str], label: str) -> None:
        frame = self[-1]
        frame.hypotheses[label] = ("$e", tuple(stat))

    def add_d(self, stat: list[str]) -> None:
        if len(stat) < 2 or len(set(stat)) != len(stat):
            raise MMError("$d requires at least two distinct variables without repeats")
        for var in stat:
            if not self.lookup_v(var):
                raise MMError(f"$d requires an active variable: {var}")
        frame = self[-1]
        frame.d.update(
            ((min(x, y), max(x, y)) for x, y in itertools.product(stat, stat) if x != y)
        )

    def lookup_c(self, tok):
        return any(tok in fr.c for fr in reversed(self))

    def lookup_v(self, tok):
        return any(tok in fr.v for fr in reversed(self))

    def lookup_f(self, var):
        for frame in reversed(self):
            try:
                return frame.f_labels[var]
            except KeyError:
                pass
        raise MMKeyError(var)

    def lookup_d(self, x, y):
        return any((min(x, y), max(x, y)) in fr.d for fr in reversed(self))

    def check_statement(self, label: str, stat: list[str]) -> None:
        if not stat or not self.lookup_c(stat[0]):
            raise MMError(f"{label}: expected an active constant as typecode")
        for symbol in dict.fromkeys(stat[1:]):
            if self.lookup_c(symbol):
                continue
            if not self.lookup_v(symbol):
                raise MMError(f"{label}: undeclared or inactive symbol {symbol}")
            try:
                self.lookup_f(symbol)
            except MMKeyError:
                raise MMError(f"{label}: no active $f for variable {symbol}") from None

    def assertion_frame(self, stat):
        e_hyps = (
            formula
            for fr in self
            for kind, formula in fr.hypotheses.values()
            if kind == "$e"
        )
        mand_vars = {
            tok
            for hyp in itertools.chain(e_hyps, [stat])
            for tok in hyp
            if self.lookup_v(tok)
        }

        dvs = {
            (x, y)
            for fr in self
            for (x, y) in fr.d.intersection(itertools.product(mand_vars, mand_vars))
        }

        hypotheses = [
            (label, kind, formula)
            for frame in self
            for label, (kind, formula) in frame.hypotheses.items()
            if kind == "$e" or formula[1] in mand_vars
        ]
        return dvs, hypotheses


def compressed_indices(parts: Sequence[str], size: int) -> Iterator[int | None]:
    """Decode absolute slot numbers, including saved results. None denotes Z."""
    prefix = 0
    can_save = False
    saved_count = 0
    for part in parts:
        for ch in part:
            if "A" <= ch <= "T":
                index = 20 * prefix + ord(ch) - ord("A")
                prefix = 0
                if index >= size + saved_count:
                    raise MMError("unknown compressed proof reference")
                yield index
                can_save = True
            elif "U" <= ch <= "Y":
                prefix = 5 * prefix + ord(ch) - ord("U") + 1
                if 20 * prefix >= size + saved_count:
                    raise MMError("unknown compressed proof reference")
                can_save = False
            elif ch == "Z" and can_save:
                yield None
                saved_count += 1
                can_save = False
            else:
                raise MMError(
                    f"invalid compressed proof character or placement: {ch}"
                )
    if prefix:
        raise MMError("incomplete compressed proof index")


class MM:
    def __init__(self):
        self.fs = FrameStack()
        self.labels = {}
        self.hypothesis_order: dict[str, list[tuple[str, str, tuple[str, ...]]]] = {}

    def record_assertion(self, label: str, kind: str, stat: list[str]) -> None:
        distinct, hypotheses = self.fs.assertion_frame(stat)
        self.hypothesis_order[label] = hypotheses
        # Preserve the four-field contract exposed through the label database.
        floating = collections.deque(
            tuple(expr) for _, k, expr in hypotheses if k == "$f"
        )
        essential = [list(expr) for _, k, expr in hypotheses if k == "$e"]
        self.labels[label] = (kind, (distinct, floating, essential, stat))

    def read(self, toks: toks) -> None:
        self.fs.push()
        label = None
        tok = toks.readc()
        while tok is not None and tok != "$}":
            if tok in ("$c", "$v"):
                if tok == "$c" and len(self.fs) > 1:
                    raise MMError("$c is allowed only in the outermost scope")
                stat, _ = toks.readstat()
                if not stat:
                    raise MMError(f"empty {tok} declaration")
                declare = self.fs.add_c if tok == "$c" else self.fs.add_v
                for symbol in stat:
                    if "$" in symbol:
                        raise MMError(
                            f"unexpected token {symbol!r} in {tok} declaration"
                        )
                    declare(symbol)
            elif tok == "$f":
                stat, _ = toks.readstat()
                if not label:
                    raise MMError("$f must have label")
                if len(stat) != 2:
                    raise MMError("$f must have be length 2")
                vprint(15, label, "$f", stat[0], stat[1], "$.")
                self.fs.add_f(stat[1], stat[0], label)
                self.labels[label] = ("$f", [stat[0], stat[1]])
                label = None
            elif tok == "$a":
                stat, _ = toks.readstat()
                if not label:
                    raise MMError("$a must have label")
                self.fs.check_statement(label, stat)
                self.record_assertion(label, "$a", stat)
                label = None
            elif tok == "$e":
                stat, _ = toks.readstat()
                if not label:
                    raise MMError("$e must have label")
                self.fs.check_statement(label, stat)
                self.fs.add_e(stat, label)
                self.labels[label] = ("$e", stat)
                label = None
            elif tok == "$p":
                if not label:
                    raise MMError("$p must have label")
                stat, lnum = toks.readstat()
                proof = None
                try:
                    i = stat.index("$=")
                    proof = stat[i + 1 :]
                    stat = stat[:i]
                except ValueError:
                    raise MMError("$p must contain proof after $=") from None
                vprint(1, "verifying", label)
                try:
                    self.fs.check_statement(label, stat)
                    self.verify(label, stat, proof)
                except MMError as e:
                    # Enrich error with line number
                    print(f"?Error at line {lnum}: {e}", file=sys.stderr)
                    # Re-raise to ensure exit code 1
                    raise
                self.record_assertion(label, "$p", stat)
                label = None
            elif tok == "$d":
                stat, _ = toks.readstat()
                self.fs.add_d(stat)
            elif tok == "${":
                self.read(toks)
            elif tok[0] != "$":
                if not re.fullmatch(r"[A-Za-z0-9_.-]+", tok):
                    raise MMError(f"invalid label: {tok}")
                if tok in self.labels:
                    raise MMError(f"duplicate label: {tok}")
                label = tok
            else:
                raise MMError(f"unexpected directive: {tok}")
            tok = toks.readc()
            if label is not None and tok not in ("$f", "$e", "$a", "$p"):
                raise MMError(f"expected $f, $e, $a or $p after label {label}")
        if tok == "$}" and len(self.fs) == 1:
            raise MMError("unexpected $}")
        if tok is None and len(self.fs) > 1:
            raise MMError("unclosed ${")
        self.fs.pop()

    def apply_subst(
        self, stat: Sequence[str], subst: dict[str, tuple[str, ...]]
    ) -> tuple[str, ...]:
        result: list[str] = []
        for tok in stat:
            if tok in subst:
                result.extend(subst[tok])
            else:
                result.append(tok)
        vprint(20, "apply_subst", (stat, subst), "=", result)
        return tuple(result)

    def find_vars(self, stat):
        vars = []
        for x in stat:
            if x not in vars and self.fs.lookup_v(x):
                vars.append(x)
        return vars

    def check_proof_label(self, label: str) -> None:
        # Assertions retain their recorded frames. Only hypotheses expire.
        if label not in self.labels:
            raise MMError(f"unknown proof label: {label}")
        if self.labels[label][0] in ("$e", "$f") and not any(
            label in frame.hypotheses for frame in reversed(self.fs)
        ):
            raise MMError(f"inactive hypothesis: {label}")

    def compressed_steps(
        self, stat: list[str], proof: list[str]
    ) -> Iterator[str | int | None]:
        """Yield a label, a zero-based saved formula index, or None for Z."""
        try:
            end = proof.index(")")
        except ValueError:
            raise MMError("unterminated compressed label table") from None

        _, hypotheses = self.fs.assertion_frame(stat)
        labels = [label for label, _, _ in hypotheses]
        mandatory = set(labels)
        for label in proof[1:end]:
            self.check_proof_label(label)
            if label in mandatory:
                raise MMError(f"invalid compressed label: {label}")
            labels.append(label)

        for index in compressed_indices(proof[end + 1 :], len(labels)):
            if index is None:
                yield None
            elif index < len(labels):
                yield labels[index]
            else:
                yield index - len(labels)

    def verify(self, stat_label: str, stat: list[str], proof: list[str]) -> None:
        if not proof:
            raise MMError("empty proof")
        stack: list[tuple[str, ...]] = []
        saved: list[tuple[str, ...]] = []
        compressed = proof[0] == "("
        steps = self.compressed_steps(stat, proof) if compressed else proof
        for label in steps:
            if label is None:
                saved.append(stack[-1])
                continue
            if isinstance(label, int):
                stack.append(saved[label])
                continue
            if not compressed:
                self.check_proof_label(label)
            steptyp, stepdat = self.labels[label]
            vprint(10, label, ":", self.labels[label])

            if steptyp in ("$a", "$p"):
                (distinct, _, _, result) = stepdat
                hypotheses = self.hypothesis_order[label]
                vprint(12, stepdat)
                npop = len(hypotheses)
                sp = len(stack) - npop
                if sp < 0:
                    raise MMError("stack underflow")
                subst = {}
                for i, (_, kind, formula) in enumerate(hypotheses):
                    if kind != "$f":
                        continue
                    k, v = formula
                    entry = stack[sp + i]
                    if entry[0] != k:
                        raise MMError(
                            (
                                "stack entry ({0}, {1}) doesn't match "
                                + "mandatory var hyp {2!s}"
                            ).format(k, v, entry)
                        )
                    subst[v] = entry[1:]
                vprint(15, "subst:", subst)
                for x, y in distinct:
                    vprint(16, "dist", x, y, subst[x], subst[y])
                    x_vars = self.find_vars(subst[x])
                    y_vars = self.find_vars(subst[y])
                    vprint(16, "V(x) =", x_vars)
                    vprint(16, "V(y) =", y_vars)
                    for x, y in itertools.product(x_vars, y_vars):
                        if x == y or not self.fs.lookup_d(x, y):
                            raise MMError(f"disjoint violation: {x}, {y}")
                for i, (_, kind, h) in enumerate(hypotheses):
                    if kind != "$e":
                        continue
                    entry = stack[sp + i]
                    subst_h = self.apply_subst(h, subst)
                    if entry != subst_h:
                        raise MMError(
                            (
                                "stack entry {0!s} doesn't match " + "hypothesis {1!s}"
                            ).format(entry, subst_h)
                        )
                del stack[len(stack) - npop :]
                stack.append(self.apply_subst(result, subst))
            elif steptyp in ("$e", "$f"):
                stack.append(tuple(stepdat))

            vprint(12, "st:", stack)
        if len(stack) != 1:
            raise MMError("stack has >1 entry at end")
        if stack[0] != tuple(stat):
            raise MMError("assertion proved doesn't match")

    def dump(self):
        print(self.labels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Proof verifier for the Metamath language"
    )
    parser.add_argument("filename", help="Metamath database file to verify")
    args = parser.parse_args()

    mm = MM()
    try:
        with open(args.filename) as f:
            mm.read(toks(f))
    except FileNotFoundError:
        print(f"Error: File '{args.filename}' not found.", file=sys.stderr)
        sys.exit(1)
