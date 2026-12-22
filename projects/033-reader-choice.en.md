# Project 033 · R15 choosing how to look up proof readers

[中文](033-reader-choice.zh.md) · [R14](033-index-projection.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Counters](../docs/analysis.md#interpreting-static-checks) · [Replay](../benchmarks/project033/README.md#r15-reader-choice) · [R16 Joint queries](033-joint-queries.en.md)

22 December 2026. Research prototype behind `--review-cache`. The eight deterministic rules, public queries, source order of diagnostics and independent verification boundary remain unchanged.

## When is a shared column worth loading?

A single block bears the entire cost of loading a column if no other block needs it. Waiting for a second request can save a wasted lookup or add an unnecessary local check. At selection time the statement reader has yet to deliver the current tokens and later blocks have not entered the checker.

For every label with 1–16 proof readers, independent compressed headers supply the expected ordered positions. Reveal one current block at a time. Group by actual block count only for reporting. The three controls load the column immediately, load it on the second block or always use the existing tokens. Missing columns fall back to tokens without repeated searches in the same cold segment. The delayed control omits R14's persistent projections to isolate the timing decision.

A fourth control uses R13's existing recovery work at publication. Mark names whose containing blocks total at least 128 proofs. Load marked names immediately and check the rest with tokens. Charge for construction of 256 experimental pages, lookup and exact matching. Each snapshot has its own cold seed. The recovered input matched all 43,594 and 42,786 actual writer costs. No future block from the current query is required.

## Decision

Of 37,002 low-frequency names, 15,023 span multiple blocks. The advisory pages selected 10,585 of these plus 3,384 single-block names. Across the initial four rotations, subtracting the measured decision time within each round gave a median of 5.925 s. Including the decision raised it to 6.963 s, plus 58.1 ms to publish 111,712 bytes. Immediate lookup took 6.262 s. The #5436 parent showed the same reversal. The persisted summary remains experimental.

A serial full-main rerun pinned to one CPU measured 4.911 s immediate, 5.863 s second use, 6.736 s tokens and 5.830 s including forecast lookup. Even subtracting the decision gave 4.951 s. The apparent gain before charging for prediction did not reproduce. Immediate lookup won all four rotations.

R15 uses the history already available in the walk. It adds no table, persistent summary or lookahead.

1. A passing guard bypasses selection. For a certified view of fewer than 32 proofs, if exactly two names are suspect and neither is in the recent deferral history, test both in one pass over the incoming tokens. Short views already skip persistent projection writes. Record all their positions for possible guard publication. Share a successful visibility check until scope expiry. A repeat of either name resumes column selection.
2. Other narrow requests retain memory hits, direct columns and exact sequence-local results. Keep the first unresolved view length for at most 64 recent names. On a second unresolved request, add the two lengths and use the R13 thresholds 128, 512 and 2,048 to guess the starting pack band.
3. Search cyclically through at most the original four bands. New views can overlap or combine segments, so the estimate can overshoot. Always compare complete labels and project every required segment through the current spans. Incomplete evidence still invokes local recovery or ordinary checks. Requests for more than two names retain the existing token path.

## Evidence and limits

All 125,498 low-frequency positions matched. First reads fell from 56,823,172 value bytes in R14 to 39,589,293 bytes, with 27,605 and 19,826 pack loads respectively. Immediate retries read 41,682,377 and 33,363,501 bytes. Writes stayed identical. Removing all packs preserved R14 screening, splitting, hits and writes.

In serial, CPU-pinned comparisons on 1,152 cross-block names per snapshot, starting at band zero took a median 452.01 ms on main, against 374.16 ms with the estimate. On the parent the figures were 390.19 and 333.49 ms. The single-block control on main took 50.21 and 50.58 ms. Timings vary. The estimate only affects search order.

Always streaming tokens was fastest for 118 mixed pairs. Repeated `wcel` and `wi` queries favored immediate columns. The short-view cutoff protects cross-process reuse on long sequences. A follow-up should compare streaming longer pairs while retaining exact projections over the same edits, retries and undo operations.

R13 matched pressure still removes 256 pack records in two statements. The real edit adds four rows and 225 pairs. The `df-topgen` retry retains R14's 42-byte record. Main and the #5436 parent and child match the R3 reports with 975, 934 and 933 findings. These controls support lower local reads. They do not establish a consistent whole-command speedup.
