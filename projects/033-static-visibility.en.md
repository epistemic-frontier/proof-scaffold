# Project 033 · R10 precise invalidation of written proof names

[中文](033-static-visibility.zh.md) · [R11](033-static-index.en.md) · [R9](033-static-checks.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Replay](../benchmarks/project033/README.md#r10-static-name-visibility)

22 December 2026 · Opt in with `--review-cache`. Keep the eight rules,
public queries, diagnostic order and independent verifier unchanged. Defer
cross-language exchange.

## Acceptance

For a proof with reusable syntax on the supported block path, enter the
original ordered name loop **exactly when a written name is unavailable
at the point of use**. Count fresh syntax, index construction, set checks
and ordered loops separately. A proof without syntax evidence must take
the original path. Measure whole-process time independently of work counts.

Removing `df-topgen` on the pinned set.mm made R9 recheck the names in
27 proofs in the declaration block and another 243 around `tgval`. Require
only `tgval` to enter the loop. Restoring the declaration at EOF must
remain too late. Compare stdout at one path, exit status, locations, entry
admission and recovery. Include widely read names, local expiry, imported
collisions, repeated names, first error order, unused compressed slots,
missing data and the #5436 edit.

## Dependencies and storage

Keep the R5 statement stream, R9 clean body guards and individual syntax
digests. Both ordinary names and all compressed header entries count as
reads. R7 calls omit hypotheses and unused slots. R8 descriptions can link
forward. Neither relation establishes proof-time availability.

| Record | Condition for reuse | Remaining checks |
| --- | --- | --- |
| Clean body | Identical ordered statement bodies | Current collisions, entry depth and external names at every stage |
| Reverse index | Same ordered `$p` labels and full bodies within the block | Current declarations, expiry and imports |
| Relevant declaration order | Same proof sequence, scope directives, proof sites and declarations of any name the sequence reads | Retrieve the old body guard and apply it to the current environment |
| Individual proof syntax | Proof sequence changed but one label and body still match | Rebuild that row from the current text and check visibility in the new order |

For each spelling store the increasing proof ordinals within its block.
Deduplicate repeats within a proof. Positions survive movement of unrelated
non-proof statements. Namespace `skfd.static.readers.2` stores the transpose
and two 32-byte digests under the existing `static_v1` budget of 24 MiB
of values, with a 2 MiB record limit. The digests identify the relevant
statement order and locate a prior body record. A missing record requires
considering all indexed names. Only a block adding no diagnostics may
publish evidence.

## Why the invalidation is exact

1. **Select candidate names.** With identical bodies or relevant statement
   order, disjoint local and incoming labels and enough incoming scopes,
   each local use has the same position relative to its declaration and
   expiry as in the clean check. Union all failed external names across
   R9's incoming scope stages. If the structural preconditions fail,
   consider all indexed names. Rebuild lost positions from known syntax.
2. **Schedule reads.** Check a candidate at its first reader. Once
   visible, it can cease to be visible only at scope exit. Take the
   hypotheses actually removed by the static checker and binary search
   each reader list for the next proof. After a failed lookup, also
   schedule the next read because a declaration may intervene. A set
   coalesces multiple reasons to check the same name at the same site.
   Always check before activating the proof's own label.
3. **Preserve diagnostic order.** If any due name is missing, run the
   original loop in written order and report only the first failure.
   Every missing name has already scheduled its own next reader, even
   if another reference hides the failure. New proofs keep their original
   early exits. The scheduler reads the live active set and never guesses
   whether an erroneous proof registered its label.
4. **Update safely.** Keep new rows separate during the walk. Merge and
   sort after success. Rebuild external groups from every read, including
   successful later reads that shared a check. Keep empty stages when two
   incoming exits occur before the next proof. A later change to an
   incoming hypothesis can make those stage boundaries observable.

Induct on the reader positions for a name. A use without a scheduled check
either passed the current block guard or has a successful earlier check
without a subsequent loss of visibility. Every invalid use therefore
causes its proof to enter the ordinary loop. Conversely, only a missing
name in the live environment triggers that loop for reused syntax.

## Boundaries and cost

Source traversal, include expansion, duplicates, local constants, scope
transitions, activation and final admission remain live. Dynamic imports,
blocks containing includes, physical files smaller than 16 KiB and
uncertain reader tails retain ordinary static checks. Included files
qualify independently. Use private, trusted storage. Visibility cannot
establish valid slot indices or proof correctness.

A whole-body hit bypasses the transpose. Its position count scales with
the number of distinct proof and spelling pairs. Each rescheduling does
a binary search in the individual name's list. A changed proof sequence
may rebuild all rows in its block. Fewer ordered loops need not recover
these costs. See [counter definitions](../docs/analysis.md#interpreting-static-checks).

## Acceptance results

In the [full database controls](../benchmarks/project033/README.md), removing
`df-topgen` cut ordered checks from 270 to one, on `tgval`. All four
independent deletions matched the original header readers in order. The
729 declaration placements also matched an independent interval model.

Edit #5436 reduced ordered checks from 925 to four and still rebuilt 925
index rows. Removing `wcel` required loading indexes for 907 blocks. Median
CPU time increased in both experiments. Keep the opt-in switch and measure
the cost of retrieving readers by name next.
