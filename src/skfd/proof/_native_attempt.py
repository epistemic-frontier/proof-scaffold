"""Dispatch independent, closed seed edits to the optional packed kernel."""

from __future__ import annotations

from functools import lru_cache
from importlib import import_module
from types import ModuleType
from typing import cast

from ._packed import build_kernel, image_sections
from .session import Attempt, Checkpoint, Diagnostic, LocalResult, Step, _ProofSplice


@lru_cache(maxsize=1)
def extension() -> ModuleType | None:
    try:
        return import_module("proof_scaffold_native.skfd_rpn_experiment")
    except ModuleNotFoundError as exc:
        if exc.name != "proof_scaffold_native":
            raise
        return None


class NativeAttempt(Attempt):
    # Keep the seed checkpoints by reference until we know whether a budget or
    # hole requires the Python path. replace_steps replaces the parent's index.
    _seed_points: dict[int, Checkpoint] | None = None
    _seed_edit: _ProofSplice | None = None

    def replace_steps(
        self, start: int, stop: int, steps: tuple[Step, ...], *, revision: int
    ) -> int:
        with self._session._lock:
            previous = self._proof_data
            points = self._points
            current = super().replace_steps(start, stop, steps, revision=revision)
            self._seed_edit = None
            self._seed_points = None
            env = self._session.environment
            if (
                revision == self._base == 0
                and self._reuse
                and previous is env.proof
                and all(isinstance(step, str) for step in steps)
            ):
                # Packed seed rows are at zero, multiples of 64, and the end.
                # A partially budgeted seed can have another checkpoint layout.
                n = len(env.proof)
                if len(points) == 1 or (
                    points.get(n) == ((env.conclusion,), False)
                    and len(points) == (n + 63) // 64 + 1
                    and all(i % 64 == 0 or i == n for i in points)
                ):
                    self._seed_points = points
                    self._seed_edit = _ProofSplice(env.proof, start, stop, steps)
            return current

    def rollback(self) -> None:
        with self._session._lock:
            self._seed_points = None
            self._seed_edit = None
            super().rollback()

    def _check_rpn(self, max_checked_steps: int | None) -> LocalResult:
        edit, points = self._seed_edit, self._seed_points
        self._seed_edit = None
        self._seed_points = None
        if max_checked_steps is not None or edit is None or points is None:
            return super()._check_rpn(max_checked_steps)

        session = self._session
        env = session.environment
        warm = len(points) > 1
        binding = session._packed_seed
        if binding is None or (warm and not binding[0]):
            module = extension()
            assert module is not None
            data = b"".join(image_sections(env, points))
            binding = (warm, build_kernel(module, memoryview(data).cast("I"), env))
            session._packed_seed = binding
        kernel, labels, symbols = binding[1]
        encoded = [labels.get(cast(str, step), len(labels)) for step in edit.steps]
        suffix = self._suffix
        self.last_check_backend = "native"
        if self._terminal_check:
            checked, reused, fault = kernel.check(
                edit.start, edit.stop, encoded, warm, suffix is not None
            )
        else:
            (checked, reused, fault, matched), (formulas, saved) = (
                kernel.check_recording(
                    edit.start, edit.stop, encoded, warm, suffix is not None
                )
            )
            decoded = [tuple(symbols[t] for t in row) for row in formulas]
            for position, stack in saved:
                self._points[position] = (
                    tuple(decoded[i] for i in stack),
                    False,
                )
            if matched is not None and suffix is not None:
                position = matched + len(edit) - len(edit.base)
                self._points.update(
                    (j, cp) for j, cp in suffix[1].items() if j >= position
                )
                self._suffix = None
        diagnostic = None
        if fault is not None:
            code, offset, expected, actual = fault
            label = str(edit.step_at(offset)) if offset < len(edit) else env.target
            diagnostic = Diagnostic(
                code,
                offset,
                label,
                tuple(symbols[i] for i in expected),
                tuple(symbols[i] for i in actual),
            )
        return LocalResult(
            "rejected" if diagnostic else "accepted_locally",
            env.digest,
            env.target,
            self._base,
            self._revision,
            reused,
            checked,
            diagnostic,
        )
