"""Linux experiment: sealed uint32 seed checkpoints shared by independent workers."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import mmap
import os
import sys
from array import array
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter_ns
from typing import BinaryIO, Iterator, Literal, Protocol

from skfd.proof.agent_handoff import main
from skfd.proof.session import (
    Attempt,
    Diagnostic,
    LocalResult,
    ProofSession,
    Step,
    _ProofSplice,
    attempt_backend,
)
from skfd.proof.slice import TheoremSlice

MAGIC = b"SKFDCP01"
# Linux UAPI constants, also used by Python builds without the fcntl aliases.
ADD_SEALS = getattr(fcntl, "F_ADD_SEALS", 1033)
GET_SEALS = getattr(fcntl, "F_GET_SEALS", 1034)
SEALS = 0x0F  # SEAL | SHRINK | GROW | WRITE
HEADER_SIZE = len(MAGIC) + 3 * 32
SEGMENT_GAP_THRESHOLD = 512


def binding(session: ProofSession) -> bytes:
    return MAGIC + bytes.fromhex(
        session.environment.digest + session.environment_hash + session.proof_hash
    )


def dictionary(entries: list[str]) -> dict[str, int]:
    return {name: i for i, name in enumerate(sorted(set(entries)))}


def frame_symbols(env: TheoremSlice) -> dict[str, int]:
    symbols = dictionary([*env.constants, *env.variables])
    # A provider can have a floating variable whose scope ended before the target.
    formal = {
        h.formula[1]
        for r in env.imports.values()
        for h in r.hypotheses
        if h.kind == "$f"
    }
    for name in sorted(formal - symbols.keys()):
        symbols[name] = len(symbols)
    return symbols


def _write_seed(session: ProofSession, stream: BinaryIO) -> None:
    if sys.byteorder != "little" or array("I").itemsize != 4:
        raise ValueError("expected little-endian uint32")
    env = session.environment
    if session.proof_tokens != env.proof:
        raise ValueError("expected an unedited seed")
    parent = session.start_attempt()
    if parent.check().status != "accepted_locally":
        raise ValueError("seed rejected")
    labels = dictionary([*env.hypotheses, *env.imports])
    symbols = frame_symbols(env)
    proof = array("I", (labels[label] for label in env.proof))
    formula_offsets, tokens = array("I", [0]), array("I")
    checkpoint_offsets, ids = array("I", [0]), array("I")
    interned: dict[tuple[str, ...], int] = {}
    for position in sorted(parent._points):
        stack, opened = parent._points[position]
        if opened:
            raise ValueError("open checkpoint")
        for formula in stack:
            if formula not in interned:
                interned[formula] = len(interned)
                tokens.extend(symbols[s] for s in formula)
                formula_offsets.append(len(tokens))
            ids.append(interned[formula])
        checkpoint_offsets.append(len(ids))
    parts = [proof, formula_offsets, tokens, checkpoint_offsets, ids]
    offsets = array("I", [len(parts) + 1])
    for part in parts:
        offsets.append(offsets[-1] + len(part))
    stream.write(binding(session))
    for part in [offsets, *parts]:
        part.tofile(stream)


@contextmanager
def checkpoint_image(session: ProofSession) -> Iterator[tuple[int, str]]:
    """Prepare once from a checked seed; the last descriptor/mapping owns its lifetime."""
    fd = os.memfd_create("skfd-030-checkpoints", os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
    try:
        with os.fdopen(os.dup(fd), "wb") as stream:
            _write_seed(session, stream)
        del session
        fcntl.fcntl(fd, ADD_SEALS, SEALS)
        with mmap.mmap(fd, 0, access=mmap.ACCESS_READ) as image:
            digest = hashlib.sha256(image).hexdigest()
        yield fd, digest
    finally:
        os.close(fd)


@dataclass(frozen=True, slots=True)
class SeedTail:
    # At (begin, seed_begin) both stacks are identical. The subsequent RPN
    # tokens agree through end (exclusive). Earlier edits invalidate this range.
    begin: int
    seed_begin: int
    end: int

    def before_edit(self, start: int) -> SeedTail | None:
        if start < self.begin:
            return None
        if start >= self.end:
            return self
        return SeedTail(self.begin, self.seed_begin, start)

    def covers(self, other: SeedTail) -> bool:
        return (
            self.begin <= other.begin
            and self.end >= other.end
            and self.seed_begin - self.begin == other.seed_begin - other.begin
        )

    def last_checkpoint(self) -> tuple[int, int]:
        distance = (self.end - self.begin) // 64 * 64
        return self.begin + distance, self.seed_begin + distance


Fault = tuple[str, int, list[int], list[int]]


def replace_segments(
    seed: tuple[Step, ...],
    parts: tuple[_ProofSplice, ...],
    start: int,
    stop: int,
    steps: tuple[Step, ...],
    *,
    trim_tail: bool,
    trim_prefix: bool,
) -> tuple[_ProofSplice, ...]:
    """Update seed-coordinate replacements from one edit in current coordinates."""
    delta = 0
    first = 0
    for part in parts:
        if part.start + delta + len(part.steps) >= start:
            break
        delta += len(part.steps) - (part.stop - part.start)
        first += 1

    left, right = start - delta, stop - delta
    prefix: tuple[Step, ...] = ()
    suffix: tuple[Step, ...] = ()
    last = first
    for part in parts[first:]:
        current = part.start + delta
        if current > stop:
            break
        if current <= start:
            left = part.start
            prefix = part.steps[: start - current]
        last += 1
        if stop <= current + len(part.steps):
            right = part.stop
            suffix = part.steps[stop - current :]
            break
        delta += len(part.steps) - (part.stop - part.start)
        right = stop - delta

    updated = _ProofSplice(seed, left, right, prefix + steps + suffix)
    if trim_tail:
        updated = updated.trim_seed_tail()
    if trim_prefix:
        updated = updated.trim_seed_prefix()
    middle = (updated,) if updated.steps or updated.start != updated.stop else ()
    return parts[:first] + middle + parts[last:]


class EditedPrefix(Protocol):
    position: int | None
    allocated_words: int
    restores: int
    saves: int
    copied_words: int

    def before_edit(
        self, start: int, inserted: int, *, prefix_unchanged: bool = False
    ) -> None: ...


class Kernel(Protocol):
    def new_prefix_cache(
        self, limit: int, *, midpoint: bool = False, placement: str | None = None
    ) -> EditedPrefix: ...

    def check(
        self, start: int, stop: int, steps: list[int], warm: bool, suffix: bool
    ) -> tuple[int, int, Fault | None]: ...

    def check_revision(
        self,
        start: int,
        stop: int,
        steps: list[int],
        warm: bool,
        suffix: bool,
        resume: tuple[int, int] | None,
        prefix: EditedPrefix | None = None,
    ) -> tuple[int, int, Fault | None, int | None]: ...

    def check_segments(
        self,
        segments: list[tuple[int, int, list[int]]],
        warm: bool,
        suffix: bool,
        resume: tuple[int, int] | None,
        prefix: EditedPrefix | None = None,
    ) -> tuple[int, int, Fault | None, int | None]: ...


def attach(
    module_path: Path, fd: int, digest: str, session: ProofSession, private: bool
) -> tuple[Kernel, dict[str, int], list[str]]:
    if fcntl.fcntl(fd, GET_SEALS) & SEALS != SEALS:
        raise ValueError("unsealed checkpoint image")
    mapping = mmap.mmap(fd, 0, access=mmap.ACCESS_COPY if private else mmap.ACCESS_READ)
    if hashlib.sha256(mapping).hexdigest() != digest or mapping[
        :HEADER_SIZE
    ] != binding(session):
        mapping.close()
        raise ValueError("checkpoint image binding mismatch")
    if private:
        # Identical bytes and layout, with a physically private copy of each page.
        for offset in range(0, len(mapping), mmap.PAGESIZE):
            mapping[offset] = mapping[offset]
    words = memoryview(mapping)[HEADER_SIZE:].cast("I").toreadonly()
    env = session.environment
    symbols = frame_symbols(env)
    labels = dictionary([*env.hypotheses, *env.imports])
    rules = []
    rule_pairs = {}
    hyps = []
    for label in labels:
        hyp = env.hypotheses.get(label)
        hyps.append([symbols[t] for t in hyp.formula] if hyp else None)
        rule = env.imports.get(label)
        if rule and rule.disjoint:
            slots = {
                h.formula[1]: i for i, h in enumerate(rule.hypotheses) if h.kind == "$f"
            }
            rule_pairs[labels[label]] = [
                (slots[x], slots[y]) for x, y in sorted(rule.disjoint)
            ]
        rules.append(
            (
                [
                    (h.kind == "$f", [symbols[t] for t in h.formula])
                    for h in rule.hypotheses
                ],
                [symbols[t] for t in rule.conclusion],
            )
            if rule
            else None
        )
    spec = importlib.util.spec_from_file_location("skfd_rpn_experiment", module_path)
    if not spec or not spec.loader:
        raise ValueError("cannot load packed kernel")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    goal = [symbols[t] for t in env.conclusion]
    if rule_pairs:
        variables = {symbols[v] for v in env.variables}
        active = {(symbols[x], symbols[y]) for x, y in env.disjoint}
        kernel = module.PackedKernel(
            words, hyps, rules, goal, dv=(variables, active, rule_pairs)
        )
    else:
        kernel = module.PackedKernel(words, hyps, rules, goal)
    return kernel, labels, list(symbols)


@dataclass(slots=True)
class ReplayTimings:
    """Cumulative, non-overlapping worker wall times for benchmark measurements."""

    splice_ns: int = 0
    index_ns: int = 0
    select_ns: int = 0
    encode_ns: int = 0
    kernel_ns: int = 0
    prefix_compare_ns: int = 0


def _matches_saved_prefix(
    previous: tuple[Step, ...] | _ProofSplice,
    current: _ProofSplice,
    start: int,
    stop: int,
    position: int,
) -> bool:
    if position > len(current):
        return False
    # At equal length the suffix beyond the submitted range did not move.
    # With a length change it may supply labels on either side of the checkpoint.
    end = min(stop, position) if len(previous) == len(current) else position
    for left in range(start, end, 128):
        right = min(left + 128, end)
        old = (
            previous.segment(left, right)
            if isinstance(previous, _ProofSplice)
            else previous[left:right]
        )
        if old != current.segment(left, right):
            return False
    return True


@contextmanager
def shared_replay(
    extension: Path,
    images: dict[str, tuple[int, str]],
    private: bool = False,
    *,
    eager: bool = False,
    revisions: Literal["seed", "resume"] | None = None,
    history_size: int = 1,
    trim_restored_tail: bool = False,
    trim_restored_prefix: bool = False,
    segmented_payload: bool | Literal["adaptive"] = False,
    timings: ReplayTimings | None = None,
    edited_prefix_words: int = 0,
    compare_edited_prefix: bool = False,
    edited_prefix_placement: Literal[
        "last", "middle", "three_quarters", "rolling"
    ] = "last",
) -> Iterator[None]:
    if type(history_size) is not int or history_size < 1:
        raise ValueError("history_size must be a positive integer")
    if history_size != 1 and revisions != "resume":
        raise ValueError("checkpoint history requires resume mode")
    if type(edited_prefix_words) is not int or not 0 <= edited_prefix_words <= 16384:
        raise ValueError("expected an edited prefix budget of 0 to 16384 words")
    if edited_prefix_placement not in ("last", "middle", "three_quarters", "rolling"):
        raise ValueError("unknown edited prefix placement")
    if edited_prefix_words and revisions != "resume":
        raise ValueError("edited prefix checkpoints require resume mode")
    trim = trim_restored_tail or trim_restored_prefix
    if type(segmented_payload) is not bool and segmented_payload != "adaptive":
        raise ValueError("expected a boolean or 'adaptive' for segmented_payload")
    if segmented_payload and revisions is None:
        raise ValueError("segmented payloads require cumulative revision replay")
    if trim and revisions is None:
        raise ValueError("splice trimming requires cumulative revision replay")
    if eager and revisions is not None:
        raise ValueError("eager control only supports independent candidates")
    kernels: dict[ProofSession, tuple[Kernel, dict[str, int], list[str]]] = {}

    def kernel_for(session: ProofSession) -> tuple[Kernel, dict[str, int], list[str]]:
        if session not in kernels:
            fd, digest = images[session.environment.target]
            kernels[session] = attach(extension, fd, digest, session, private)
        return kernels[session]

    class PackedAttempt(Attempt):
        edited_prefix: EditedPrefix | None = None
        warm = False
        verified_tails: tuple[SeedTail, ...] = ()
        edit: _ProofSplice | None = None
        segments: tuple[_ProofSplice, ...] = ()

        @property
        def uses_segmented_payload(self) -> bool:
            if segmented_payload != "adaptive":
                return segmented_payload
            if self.edit is None or len(self.edit.steps) < SEGMENT_GAP_THRESHOLD:
                return False
            # Count exactly the label IDs a segmented call would omit.
            literals = sum(len(part.steps) for part in self.segments)
            return len(self.edit.steps) - literals >= SEGMENT_GAP_THRESHOLD

        def fork(self, *, revision: int) -> Attempt:
            if revision or self._revision:
                raise ValueError("prototype forks only independent seed attempts")
            child = super().fork(revision=revision)
            assert isinstance(child, PackedAttempt)
            child.warm = self.warm
            return child

        def replace_steps(
            self, start: int, stop: int, steps: tuple[Step, ...], *, revision: int
        ) -> int:
            with self._session._lock:
                self._require_current(revision)
                if (revision and revisions is None) or any(
                    not isinstance(step, str) for step in steps
                ):
                    raise ValueError(
                        "expected closed edits in the configured revision mode"
                    )
                base = self.edit if self.edit is not None else self._proof
                if (
                    trim
                    and isinstance(base, _ProofSplice)
                    and base.start == base.stop
                    and not base.steps
                ):
                    base = base.base
                if not 0 <= start <= stop <= len(base):
                    raise ValueError("invalid patch range")
                if (
                    edited_prefix_words
                    and self.edited_prefix is None
                    and len(steps) >= 64
                ):
                    kernel = kernel_for(self._session)[0]
                    if edited_prefix_placement in ("three_quarters", "rolling"):
                        self.edited_prefix = kernel.new_prefix_cache(
                            edited_prefix_words, placement=edited_prefix_placement
                        )
                    elif edited_prefix_placement == "middle":
                        self.edited_prefix = kernel.new_prefix_cache(
                            edited_prefix_words, midpoint=True
                        )
                    else:
                        self.edited_prefix = kernel.new_prefix_cache(
                            edited_prefix_words
                        )
                if timings is not None:
                    start_ns = perf_counter_ns()
                edit = (
                    base.replaced(start, stop, steps)
                    if isinstance(base, _ProofSplice)
                    else _ProofSplice(base, start, stop, steps)
                )
                if trim_restored_tail:
                    edit = edit.trim_seed_tail()
                if trim_restored_prefix:
                    edit = edit.trim_seed_prefix()
                if timings is not None:
                    timings.splice_ns += perf_counter_ns() - start_ns
                cache = self.edited_prefix
                preserve = False
                if (
                    compare_edited_prefix
                    and cache is not None
                    and (position := cache.position) is not None
                    and start < position
                ):
                    if timings is not None:
                        start_ns = perf_counter_ns()
                    preserve = _matches_saved_prefix(base, edit, start, stop, position)
                    if timings is not None:
                        timings.prefix_compare_ns += perf_counter_ns() - start_ns
                if segmented_payload:
                    if timings is not None:
                        start_ns = perf_counter_ns()
                    self.segments = replace_segments(
                        edit.base,
                        self.segments,
                        start,
                        stop,
                        steps,
                        trim_tail=trim_restored_tail,
                        trim_prefix=trim_restored_prefix,
                    )
                    if timings is not None:
                        timings.index_ns += perf_counter_ns() - start_ns
                if self.verified_tails:
                    self.verified_tails = tuple(
                        prefix
                        for tail in self.verified_tails
                        if (prefix := tail.before_edit(start)) is not None
                    )
                if eager:
                    super().replace_steps(start, stop, steps, revision=revision)
                else:
                    self._update_import_counts(base, start, stop, steps, len(edit))
                    self._proof_data = edit
                    self._cached_proof_hash = None
                    self._revision += 1
                    self._result = None
                self.edit = edit
                if cache is not None:
                    if preserve:
                        cache.before_edit(start, len(steps), prefix_unchanged=True)
                    else:
                        cache.before_edit(start, len(steps))
                return self._revision

        def commit(self, *, revision: int) -> None:
            super().commit(revision=revision)
            self.edited_prefix = None

        def rollback(self) -> None:
            super().rollback()
            self.edited_prefix = None

        def _check_rpn(self, max_checked_steps: int | None) -> LocalResult:
            session = self._session
            env = session.environment
            if max_checked_steps is not None or not self._reuse or self._base:
                raise ValueError(
                    "prototype requires unbudgeted independent seed attempts"
                )
            kernel, labels, symbols = kernel_for(session)
            error = None
            if self.edit is not None:
                edit = self.edit
                resume = (
                    max(
                        (tail.last_checkpoint() for tail in self.verified_tails),
                        default=None,
                    )
                    if revisions is not None
                    else None
                )
                if timings is not None:
                    start_ns = perf_counter_ns()
                use_segments = self.uses_segmented_payload
                if timings is not None:
                    timings.select_ns += perf_counter_ns() - start_ns
                    start_ns = perf_counter_ns()
                if use_segments:
                    segments = [
                        (
                            part.start,
                            part.stop,
                            [labels.get(str(step), len(labels)) for step in part.steps],
                        )
                        for part in self.segments
                    ]
                else:
                    encoded = [
                        labels.get(str(step), len(labels)) for step in edit.steps
                    ]
                if timings is not None:
                    timings.encode_ns += perf_counter_ns() - start_ns
                    start_ns = perf_counter_ns()
                prefix_args = (
                    (self.edited_prefix,) if self.edited_prefix is not None else ()
                )
                matched = None
                if use_segments:
                    checked, reused, fault, matched = kernel.check_segments(
                        segments, self.warm, self._reuse_suffix, resume, *prefix_args
                    )
                elif revisions is not None:
                    checked, reused, fault, matched = kernel.check_revision(
                        edit.start,
                        edit.stop,
                        encoded,
                        self.warm,
                        self._reuse_suffix,
                        resume,
                        *prefix_args,
                    )
                else:
                    checked, reused, fault = kernel.check(
                        edit.start, edit.stop, encoded, self.warm, self._reuse_suffix
                    )
                if timings is not None:
                    timings.kernel_ns += perf_counter_ns() - start_ns
                if revisions == "resume" and matched is not None:
                    delta = len(edit) - len(edit.base)
                    new = SeedTail(matched + delta, matched, len(edit))
                    if history_size == 1:
                        self.verified_tails = (new,)
                    elif not any(tail.covers(new) for tail in self.verified_tails):
                        # Keep distinct certified ranges in insertion order.
                        kept = tuple(
                            t for t in self.verified_tails if not new.covers(t)
                        )
                        self.verified_tails = (kept + (new,))[-history_size:]
                if fault:
                    code, offset, expected, actual = fault
                    label = (
                        str(edit.step_at(offset)) if offset < len(edit) else env.target
                    )
                    error = Diagnostic(
                        code,
                        offset,
                        label,
                        tuple(symbols[t] for t in expected),
                        tuple(symbols[t] for t in actual),
                    )
            else:
                # The producer checked the seed while constructing the bound image.
                checked, reused = 0, len(env.proof)
                self.warm = True
            status: Literal["accepted_locally", "rejected"] = (
                "rejected" if error else "accepted_locally"
            )
            return LocalResult(
                status,
                env.digest,
                env.target,
                self._base,
                self._revision,
                reused,
                checked,
                error,
            )

    with attempt_backend(PackedAttempt):
        yield


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extension", type=Path, required=True)
    parser.add_argument(
        "--image",
        nargs=3,
        action="append",
        required=True,
        metavar=("TARGET", "FD", "SHA256"),
    )
    parser.add_argument(
        "--eager",
        action="store_true",
        help="materialize each edit as a benchmark control",
    )
    parser.add_argument("--private", action="store_true")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    opts = parser.parse_args()
    with shared_replay(
        opts.extension,
        {t: (int(fd), sha) for t, fd, sha in opts.image},
        opts.private,
        eager=opts.eager,
    ):
        main(opts.args)
