# Project 033 · R16 joint name queries and local positions

[中文](033-joint-queries.zh.md) · [R17](033-lint-cost.en.md) · [R15](033-reader-choice.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Counters](../docs/analysis.md#interpreting-static-checks) · [Replay](../benchmarks/project033/README.md#r16-joint-queries)

22 December 2026. The prototype keeps `--review-cache`, eight deterministic review rules and the existing storage format. Independent verification does not use these records.

## What survives between edits?

Successive edits can affect overlapping sets of names. R16 keeps R14's exact ordered proof sequence and one full label as the identity of a local fragment. Each fragment records where that label was written. The current walk establishes visibility and diagnoses the first bad name.

A passing guard skips the reader. A joint query requires a certified proof view and a complete set of suspect names. Single names keep R15 recovery. The first pair shares a token pass. A later request in the walk for either name can still promote a shared column. On the first joint request for `k` names, try local fragments when `2 ≤ k ≤ 8` and the sequence has at least `16k` proofs. Otherwise stream the names together. This sample-derived threshold spends at most half of the walk's write allowance on one query.

1. Schedule resolved labels at the next required proof. Intersect the remaining set with each live compressed header or ordinary proof. Repeated slots contribute one site per proof. Unused header slots still count.
2. Process both sources on every row, even when one fails. The original ordered reference loop identifies the first failure. Only successful checks can survive until a scope exit. After failure a later declaration can change the answer.
3. Publish new fragments only after the complete proof sequence has arrived. A failed binding does not invalidate previously certified syntax. A truncated pass cannot publish partial positions or replace a block guard. When formerly local declarations move out, all their sites contribute to the external requirements at the appropriate scope depths.
4. Keep at most 64 positions per fragment, 16 writes per walk and 128 fragments overall. Drop an oversize fragment in full. Regression cases cover eviction, damage, order changes, scope exit, partial hits and interruptions.

## Measurements and limits

Take every eighth native block on the main snapshot. Each independent history removes names, retries, replaces one, reverses that replacement, restores all names and redoes the first edit. The long pair sample includes 66 histories and 4,495 proofs. The table gives median CPU milliseconds over nine rotations, with the six steps summed before taking the median. The replay notes specify the timing boundaries.

| Suspects on long views | R15 reader | R16 reader | Joint tokens alone |
| ---: | ---: | ---: | ---: |
| 2 | 120.56 | 75.20 | 91.46 |
| 4 | 152.84 | 86.05 | 95.30 |
| 8 | 149.21 | 107.97 | 109.04 |
| 32 | 148.98 | 128.63 | 125.28 |

For pairs, static values read fell from 1,541,783 to 806,832 bytes and writes rose from 3,820 to 8,870 bytes. Four-name histories read and wrote more. Skipping complete row reconstruction accounts for much of their gain. Attempting fragments at width 32 cost 301.44 ms. On the second snapshot, pairs took 117.19 ms with tokens alone and 119.26 ms with local reuse. Small differences are within the variation observed between identical paths.

Rename five nearby declarations in the full database across seven fresh commands. The first pair shares 109 rows. The retry reads 88 bytes of local positions. Extending to four names reuses two fragments, replacing one reuses three and narrowing to two reuses both. Local hits rose from four to eleven. Total static reads rose by 306 bytes and writes by 44 bytes. Cross-reading the same cache with R15 and R16 preserved byte-identical diagnostics against uncached checks.

On the same 109-proof block, the median over 201 isolated repetitions of the seven-step reader trace fell from 2.8230 to 2.4245 ms. The full commands took 89.100 versus 93.763 seconds, then 86.927 versus 90.219 seconds after reversing version order with fresh caches. Other regression work shared the host. The isolated saving of about 0.40 ms is too small to explain seconds of difference. The cause of the slower command traces remains open.

Short pair timings increased on both snapshots. At width 32 the total including guards increased slightly too. There is no evidence of a consistent whole-command speedup. R13 bulk eviction, R14's 42-byte retry and R15 single-name positions and byte counts are unchanged. Future measurements should separate common guard costs from reader selection and track allocations in short pairs.
