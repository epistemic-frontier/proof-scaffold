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
import sys
from collections.abc import Iterator, Sequence

verbosity = 1


class MMError(Exception):
    pass


class MMKeyError(MMError, KeyError):
    pass


def vprint(vlevel, *args):
    if verbosity >= vlevel:
        print(*args, file=sys.stderr)


class toks:
    def __init__(self, lines):
        self.lines_buf = [lines]
        self.tokbuf = []
        self.imported_files = set()
        self.line_num = 0

    def read(self):
        while self.tokbuf == []:
            line = self.lines_buf[-1].readline()
            self.line_num += 1
            if not line:
                self.lines_buf.pop().close()
                if not self.lines_buf:
                    return None
            else:
                self.tokbuf = line.split()
                self.tokbuf.reverse()
        return self.tokbuf.pop()

    def readf(self):
        tok = self.read()
        while tok == "$[":
            filename = self.read()
            endbracket = self.read()
            if endbracket != "$]":
                raise MMError("Incusion command not terminated")
            filename = os.path.realpath(filename)
            if filename not in self.imported_files:
                self.lines_buf.append(open(filename))
                self.imported_files.add(filename)
            tok = self.read()
        return tok

    def readc(self):
        while 1:
            tok = self.readf()
            if tok is None:
                return None
            if tok == "$(":
                while tok != "$)":
                    tok = self.read()
            else:
                return tok

    def readstat(self):
        stat = []
        start_line = self.line_num
        tok = self.readc()
        while tok != "$.":
            if tok is None:
                raise MMError("EOF before $.")
            stat.append(tok)
            tok = self.readc()
        return stat, start_line


class Frame:
    def __init__(self):
        self.c = set()
        self.v = set()
        self.d = set()
        self.f = []
        self.f_labels = {}
        self.e = []
        self.e_labels = {}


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

    def add_v(self, tok):
        frame = self[-1]
        if tok in frame.v:
            raise MMError("var already defined in scope")
        if tok in frame.c:
            raise MMError("var already defined as const in scope")
        frame.v.add(tok)

    def add_f(self, var, kind, label):
        if not self.lookup_v(var):
            raise MMError(f"var in $f not defined: {var}")
        if not self.lookup_c(kind):
            raise MMError(f"const in $f not defined {kind}")
        frame = self[-1]
        if var in frame.f_labels.keys():
            raise MMError("var in $f already defined in scope")
        frame.f.append((var, kind))
        frame.f_labels[var] = label

    def add_e(self, stat, label):
        frame = self[-1]
        frame.e.append(stat)
        frame.e_labels[tuple(stat)] = label

    def add_d(self, stat):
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

    def lookup_e(self, stmt):
        stmt_t = tuple(stmt)
        for frame in reversed(self):
            try:
                return frame.e_labels[stmt_t]
            except KeyError:
                pass
        raise MMKeyError(stmt_t)

    def make_assertion(self, stat):
        # frame = self[-1]
        e_hyps = [eh for fr in self for eh in fr.e]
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

        f_hyps = collections.deque()
        for fr in reversed(self):
            for v, k in reversed(fr.f):
                if v in mand_vars:
                    f_hyps.appendleft((k, v))
                    mand_vars.remove(v)

        vprint(18, "ma:", (dvs, f_hyps, e_hyps, stat))
        return (dvs, f_hyps, e_hyps, stat)


class MM:
    def __init__(self):
        self.fs = FrameStack()
        self.labels = {}

    def read(self, toks):
        self.fs.push()
        label = None
        tok = toks.readc()
        while tok not in (None, "$}"):
            if tok == "$c":
                stat, _ = toks.readstat()
                for tok in stat:
                    self.fs.add_c(tok)
            elif tok == "$v":
                stat, _ = toks.readstat()
                for tok in stat:
                    self.fs.add_v(tok)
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
                self.labels[label] = ("$a", self.fs.make_assertion(stat))
                label = None
            elif tok == "$e":
                stat, _ = toks.readstat()
                if not label:
                    raise MMError("$e must have label")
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
                    self.verify(label, stat, proof)
                except MMError as e:
                    # Enrich error with line number
                    print(f"?Error at line {lnum}: {e}", file=sys.stderr)
                    # Re-raise to ensure exit code 1
                    raise
                self.labels[label] = ("$p", self.fs.make_assertion(stat))
                label = None
            elif tok == "$d":
                stat, _ = toks.readstat()
                self.fs.add_d(stat)
            elif tok == "${":
                self.read(toks)
            elif tok[0] != "$":
                label = tok
            else:
                print("tok:", tok)
            tok = toks.readc()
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

    def compressed_steps(
        self, stat: list[str], proof: list[str]
    ) -> Iterator[str | int | None]:
        """Yield a label, a zero-based saved formula index, or None for Z."""
        try:
            end = proof.index(")")
        except ValueError:
            raise MMError("unterminated compressed label table") from None

        _, floating, essential, _ = self.fs.make_assertion(stat)
        labels = [self.fs.lookup_f(v) for _, v in floating]
        labels.extend(self.fs.lookup_e(h) for h in essential)
        mandatory = set(labels)
        for label in proof[1:end]:
            if label not in self.labels or label in mandatory:
                raise MMError(f"invalid compressed label: {label}")
            kind, data = self.labels[label]
            if kind == "$e" or (kind == "$f" and self.fs.lookup_f(data[1]) != label):
                raise MMError(f"inactive or mandatory hypothesis: {label}")
            labels.append(label)

        prefix = 0
        can_save = False
        saved_count = 0
        for i in range(end + 1, len(proof)):
            for ch in proof[i]:
                if "A" <= ch <= "T":
                    index = 20 * prefix + ord(ch) - ord("A")
                    prefix = 0
                    if index < len(labels):
                        yield labels[index]
                    elif index < len(labels) + saved_count:
                        yield index - len(labels)
                    else:
                        raise MMError("unknown compressed proof reference")
                    can_save = True
                elif "U" <= ch <= "Y":
                    prefix = 5 * prefix + ord(ch) - ord("U") + 1
                    if 20 * prefix >= len(labels) + saved_count:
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

    def verify(self, stat_label: str, stat: list[str], proof: list[str]) -> None:
        if not proof:
            raise MMError("empty proof")
        stack: list[tuple[str, ...]] = []
        saved: list[tuple[str, ...]] = []
        steps = self.compressed_steps(stat, proof) if proof[0] == "(" else proof
        for label in steps:
            if label is None:
                saved.append(stack[-1])
                continue
            if isinstance(label, int):
                stack.append(saved[label])
                continue
            steptyp, stepdat = self.labels[label]
            vprint(10, label, ":", self.labels[label])

            if steptyp in ("$a", "$p"):
                (distinct, mand_var, hyp, result) = stepdat
                vprint(12, stepdat)
                npop = len(mand_var) + len(hyp)
                sp = len(stack) - npop
                if sp < 0:
                    raise MMError("stack underflow")
                subst = {}
                for k, v in mand_var:
                    entry = stack[sp]
                    if entry[0] != k:
                        raise MMError(
                            (
                                "stack entry ({0}, {1}) doesn't match "
                                + "mandatory var hyp {2!s}"
                            ).format(k, v, entry)
                        )
                    subst[v] = entry[1:]
                    sp += 1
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
                for h in hyp:
                    entry = stack[sp]
                    subst_h = self.apply_subst(h, subst)
                    if entry != subst_h:
                        raise MMError(
                            (
                                "stack entry {0!s} doesn't match " + "hypothesis {1!s}"
                            ).format(entry, subst_h)
                        )
                    sp += 1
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
