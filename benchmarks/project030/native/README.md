# Batch RPN replay experiment

This Linux benchmark loads a PyO3 extension into a dedicated worker process.
The normal package, CLI and release verifier use the existing Python implementation.
Use the locked Rust dependencies and the same Python environment for building
and running the experiment:

```sh
export PYO3_PYTHON="$PWD/.venv/bin/python"
export CARGO_TARGET_DIR="$PWD/build/native-rpn"
cargo build --release --locked --manifest-path benchmarks/project030/native/Cargo.toml
export SKFD_RPN_EXPERIMENT="$CARGO_TARGET_DIR/release/libskfd_rpn_experiment.so"
.venv/bin/python -m pytest tests/feature/test_native_rpn_experiment.py --no-cov
.venv/bin/python benchmarks/project030/native/worker.py "$SKFD_RPN_EXPERIMENT" --help
```

The worker keeps the target's hypotheses and imported rule frames in Rust.
Each call replays a block up to the next regular or shifted checkpoint.
Labels and the stack cross PyO3 as strings, including the resulting stack or
diagnostic. Python maintains checkpoints, suffix convergence, dependency checks
and commit semantics. The experiment supports closed, unbudgeted RPN proofs
with prefix checkpoints and imports free of mandatory DV constraints, as in
the pinned Task 06 trace. Unsupported inputs fail the experiment.

The Proof Lab comparison runs the standard JSON stream protocol in fresh
Python and native workers with suffix reuse enabled. It also integrates the
original archived repairs in each mode for cold rebuild and dual verification.
