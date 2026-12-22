# Project 033 · R11 incremental storage and selective reads of static names

[中文](033-static-index.zh.md) · [R10](033-static-visibility.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Counters](../docs/analysis.md#interpreting-static-checks) · [Replay](../benchmarks/project033/README.md#r11-static-index-storage) · [R12 index recovery](033-index-recovery.en.md)

22 December 2026 · Keep `--review-cache` opt-in. Preserve R10 visibility,
the shared statement stream, all eight rules, public queries, diagnostics
and the independent verifier. Cross-language exchange remains deferred.

## Acceptance

1. Remove `df-topgen`, `ax-1`, `wi` and `wcel` independently from the
   pinned set.mm. From one initial segment require a single column per
   edit, one position per actual reader and the original ordered list of
   diagnostics. Compare stdout bytes at the same path, exit status, first
   error, location and undo.
2. Restore 921 rows across the nine changed blocks of #5436 and append
   only four rows. Then remove `wcel`. Check order and multiplicity after
   combining both generations. Superseded positions must neither trigger
   duplicate diagnostics nor hide current readers.

## Storage

Identify a row by the digest of the proof label and complete body. Keep
each written name once per proof, including hypotheses and unused slots.
The lexer excludes whitespace inside tokens. The original proof order
still determines the first error. R7 assertion calls omit some reads.

| Private record | Role |
| --- | --- |
| Body guard | Reuse R9 keys and external groups by incoming scope stage. A pass skips all reader data. |
| Sequence view | `static.readers.3`. Proof and scope order, sites of relevant local declarations, a prior guard locator and ordered spans into immutable segments. |
| Locator bucket | `static.rows.2`. The first 12 digest bits select a bucket. Match all 32 bytes before using a segment identifier and ordinal. |
| Forward page | `static.page.1`. A page holds 64 rows for reordered sequences or broad changes. |
| Reverse column | `static.column.2`. Independently checked and compressed per segment and name. Store the first position and successive gaps as unsigned little-endian 16-bit values. |

The ordered digests of new rows determine each segment's identity. A
segment holds up to 65,536 positions. A batch with at least 16 MiB of
staged name text also flushes before the next block. The native reader
bounds a block to 512 KiB. Each view references rows directly. It can
select, reorder and mix old and new rows without chaining through old
views. Consecutive positions form spans. For mixed segments, keep each
segment's set of contributing names. This distinguishes a legitimately
absent column from lost evidence.

All records share the existing 24 MiB `static_v1` value budget and 2 MiB
record limits. Only blocks adding no diagnostics contribute new rows.
A missing or damaged required column sends the entire block through the
forward path. Missing pages require extracting names from known syntax
or rerunning the original checks. R10 body guards and syntax evidence
remain usable. Whole-body passes do not backfill reader data.

## Correctness and cost

For equal proof sequences, compare the relative order of proof sites and
scope instructions. For each previously read local declaration, compare
its kind and the number of preceding proof sites and scope instructions.
Add removed or moved declarations to the suspects. Validate the old
external groups at the **current** entry. Collisions, duplicate labels,
insufficient scope depth and ambiguous layouts require full row checks.
Registration, duplicate checks, local constants and scope transitions
remain live even on whole-body hits.

A column lookup bisects the sorted positions at both ends of each span
and maps the selected positions to current proof ordinals in span order.
Only these positions can trigger an ordered check. Older versions remain
in storage. If any required segment is unavailable, discard partial answers.

For at most four suspect names, retrieve their columns. With more names
scan rows and intersect with the suspect set. This experimental cutoff
comes from a 118-block lookup sample. Both paths test a name at first use,
share success until the actual scope pop, and retry failed reads on the
next use. Check before activating the current proof. Several missing names
in one proof still cause only one ordered loop.

## Results and limits

Four independent deletions decoded 1, 165, 11,651 and 36,588 positions.
Edit #5436 appended four rows and 225 pairs. It also restored 921 rows
containing 27,493 names from 23 pages. Removing `wcel` after the edit
decoded 35,923 positions and checked 35,919 current proofs. Undo restored
all 933 findings from the edited input.

Source traversal, entry guards, rules and diagnostic output still cost
time. Superseded positions consume space and can increase read volume.
Cold, unchanged warm and #5436 trials showed no end-to-end speedup.
Keep caching opt-in and study reclamation, evictions and maintenance
cost over longer edit histories.
