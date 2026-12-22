# Batch RPN replay experiment

This Linux benchmark loads a PyO3 extension into a dedicated worker process.
The optional `proof-scaffold-native` wheel builds the same packed kernel. Its installed adapter handles independent seed edits in the public session and CLI. The worker below also exercises experimental checkpoint sharing and revision strategies.
Maturin also enables the `review` feature to include the Project 033
[single-file review API](../../../docs/analysis.md#native-review-in-030)
in the same extension. The direct Cargo benchmark below keeps that feature off.
See the [release matrix](../../../RELEASE.md) for supported wheel targets.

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

## Sealed checkpoint image experiment on Linux

The packed kernel checks each mandatory distinct-variable pair against the caller’s active variables and distinct-variable declarations after matching the essential hypotheses. Scoped provider variables have their own symbol IDs. On failure the diagnostic identifies the provider pair and the first offending pair of caller variables in lexical order.

`shared_worker.py` prepares a per-target, little-endian uint32 image from a
checked seed. The header binds the artifact, checking environment and proof
digests. Section offsets locate the seed RPN, a deduplicated formula arena
and stacks of formula IDs at the original 64-step checkpoints and seed end.
The coordinator seals the memfd against writes, shrink and growth, and sends
the file descriptor and SHA-256 to each independently launched worker. Each
worker checks the seals, digest and local session bindings before attachment.
Closing the last descriptor and mapping releases the image.

A candidate submits one independent closed patch. Rust restores one working
stack from the nearest prefix checkpoint and compares it directly with mapped
seed formulas at shifted suffix boundaries. Only the patch and terminal
counts/diagnostic cross the extension boundary. The immutable seed image is
shared; substituted formulas, mutable stacks and the worker's rule table
are private. Python still applies the ordinary workspace and dependency
checks. Each candidate keeps the seed and its edited interval. On the default
uncached stream, a verdict or diagnostic can be delivered without building
a Python tuple for the full candidate. Committing an accepted edit materializes
the tuple. Enabling the queue's complete-proof result cache also requests it.
The worker selects its attempt implementation in its own execution context.
Use `--eager` as a control to assemble the tuple on every edit. The experiment covers
unbudgeted, single-edit attempts on the seed with DV-free imports. It relies
on a trusted coordinator for the provisional snapshot; release verification
still cold-rebuilds the artifact and runs the independent verifiers.

Build the same extension as above. The Proof Lab `shared_checkpoints.py`
runner creates and passes the descriptors. Its private-image control maps
the same sealed file copy-on-write and dirties one byte on every page
before timing, preserving all bytes while preventing physical page sharing.

### Consecutive revisions on one attempt

The Python experiment API accepts `shared_replay(..., revisions="resume")`.
Start one attempt with suffix reuse, check the seed, then pass each returned
revision to the next `replace_steps`. Offsets refer to the current proof,
including earlier insertions and deletions. A commit publishes the accumulated
edits once. The `"seed"` control checks the same accumulated edits against
the original image on every call.

When replay reaches an unchanged suffix and its full stack matches a mapped
64-step seed checkpoint, the attempt remembers the corresponding current and
seed offsets and the end of that verified suffix. Each edit truncates or
discards this range before the next check. This also applies to edits made
without an intervening check. Replay can then restore a seed stack inside
the surviving range. An edit before it falls back to the common seed prefix.
The range belongs to a single attempt. Python still assembles and encodes
the interval spanning the earliest and latest edits, which costs more for
widely separated changes. The API supports closed, unbudgeted edits on an
uncommitted seed attempt with DV-free imports.

Use `shared_replay(..., revisions="resume", history_size=4)` to keep up to
four verified ranges on each attempt. The default retains one. Each record
stores the two matching offsets and the end of the unchanged interval.
Stacks remain in the sealed image. Every edit clips or discards all affected
records, even when two edits arrive between checks. Replay starts at the
furthest valid mapped checkpoint. With larger capacities, an already covered
match consumes no new slot, and the oldest remaining record is evicted when
the configured count is exceeded.

For cumulative revisions, `trim_restored_tail=True` compares the final
replacement labels with the corresponding seed labels, working backward
within both sides of the splice. Each exact match moves one label back
into the implicit seed suffix before encoding. The next edit still uses
current-proof coordinates. A complete restoration allows the following
edit to start directly from the seed. Checkpoint invalidation uses the
submitted edit bounds, and early acceptance still requires exact stack
convergence. The default leaves the composed interval intact.

Use `trim_restored_prefix=True` to omit matching leading labels from the
packed replacement as well. With both options enabled, the worker trims the
suffix first, then compares the remaining replacement against the corresponding
seed prefix. It advances the splice start by exactly the number of matches
and preserves the seed stop and the current proof length. The edit supplied
by the caller still determines checkpoint invalidation and dependency updates.
Both options default to false.

With `segmented_payload=True`, the revision worker tracks an ordered tuple of
seed-coordinate replacements. Each submitted edit uses current coordinates.
The worker updates the ranges it touches and keeps gaps implicit. Rust gets
two offsets and the literal label IDs for each range, looks up unchanged gaps
in the mapped seed, and runs the same stack checker and suffix convergence
check. Range lookup uses binary search. Python retains the contiguous splice
for diagnostics, dependency bookkeeping and commit. This opt-in experiment
compares the cost of sending a single interval with the cost of maintaining
and sending its segments. The default uses the contiguous payload.

With `segmented_payload="adaptive"`, the cumulative worker maintains both
representations across revisions of the same attempt. For each check it sends
segments when the contiguous splice would encode at least 512 more label IDs
than the sum of the segment literals. It uses the contiguous splice below
that threshold. Descriptors still cross PyO3 on every segmented call. Switching
uses the same checkpoint history and stack checker as the fixed transports.
This threshold comes from the Proof Lab Task 06 fixed-size edit experiment.

Pass a fresh `ReplayTimings()` as `timings=` to collect cumulative worker
wall-clock nanoseconds. The five counters cover contiguous splice composition
and trimming, segment index updates, transport selection, Python label and
descriptor encoding, and the call into the native checker (including PyO3
argument and result conversion). Read deltas between checks to isolate one
revision. The clock runs only when timings are supplied. Seed preparation,
dependency bookkeeping and IPC lie outside these five intervals.

### Private checkpoint inside an edited prefix

The optional `edited_prefix_words` argument to `shared_replay` enables one private Rust stack per attempt in cumulative resume mode. Zero disables it. The maximum budget is 16,384 uint32 words (64 KiB of encoded stack). After a patch inserts at least 64 labels, replay can capture the validated stack immediately before the last inserted label. Each formula occupies one length word followed by its token IDs. A stack that exceeds the budget is skipped.

Each edit truncates the checkpoint's validity at its start in current coordinates, including edits submitted before the next check. A checkpoint exactly at that offset still describes the unchanged prefix. Replay uses the furthest valid stack from the seed, a converged range or the edited prefix. Both contiguous and segmented payloads use the same restore path. The edited checkpoint belongs to its attempt and kernel; successful commit and rollback release the attempt's reference. The sealed seed image remains shared.

The experiment also accepts `edited_prefix_placement="middle"` to save the stack after `len(inserted) // 2` labels of the submitted replacement. The default placement is `"last"`. Both placements store a single stack, enforce the same word budget, and invalidate the checkpoint on any edit before its saved position.

The `"three_quarters"` placement saves once after `(3 * len(inserted)) // 4` labels. It provides a single-copy control for later checkpoints.

With `edited_prefix_placement="rolling"`, replay refreshes the same private stack every 64 validated labels from the start of a long insertion, while there are still inserted labels to check. Replay skips boundaries it has already resumed past or at. A failure leaves the last stack that fit the word budget available for the next edit. A correction before that checkpoint invalidates it. This placement can also copy stacks during a successful candidate. The cumulative `saves` and `copied_words` counters measure successful stack encodings and uint32 words written. `allocated_words` measures the retained buffer capacity.

Set `compare_edited_prefix=True` to keep a private checkpoint when the submitted range overlaps it but its input labels still match the previous revision. Comparison runs under the attempt lock in blocks of up to 128 labels and stops at the first unequal block. It ends at the saved position, or at the replaced range's end if its length is unchanged. For insertions and deletions it includes the shifted suffix through the saved position. A shorter proof ending before the checkpoint discards it. Each edit validates against its immediate predecessor, including multiple edits before a check. Capture scheduling still uses the submitted range. With `timings=`, `prefix_compare_ns` measures time spent comparing these ranges.
