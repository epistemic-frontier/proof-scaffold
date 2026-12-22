# Project 033 · R13 retaining static indexes by recovery cost

[中文](033-index-retention.zh.md) · [R14](033-index-projection.en.md) · [R12](033-index-recovery.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Counters](../docs/analysis.md#interpreting-static-checks) · [Replay](../benchmarks/project033/README.md#r13-index-retention)

22 December 2026. Research prototype behind `--review-cache`. Keep R10 visibility, R11 view projection, R12 token recovery, the eight rules, public queries, diagnostic order and independent verification. Dependencies gain no additional permissions.

## Decision

On #5436, R12 FIFO lost 912 block guards. A second experiment preserved guards, point buckets and popular names at the cost of removing 40,295 physical records. One SQL range deletion still updates the affected rows and index entries. R13 uses the cost of a miss to choose both the physical unit of storage and the order of reclamation. Lookups do not write access counters.

| Fact | Cost on a miss | Retention |
| --- | --- | --- |
| Block guard | May replay every proof header in a block even with syntax evidence | Publish at the end of a bounded window |
| Sequence view | May need individual locations and a new projection | Publish the R11 view after new columns |
| Locations and digest pages | May need fresh checks if no other evidence remains | Reuse exact digest pages to validate short candidate addresses |
| Name column | Recover names from current tokens in affected blocks | Keep expensive or widely used columns individually, group the rest by estimated work |

For a name `n` in a new segment, estimate the number of headers replayed on a miss by

\[
C(n)=\sum_{B:\ n\text{ occurs in a new row of } B}
\#\{\text{proofs in block }B\}.
\]

Multiple readers within one block count once. Mixed views charge the full block. This is a publication-time estimate. Later reorders, omissions and revisits do not change it. Concurrent misses can share work, so the sum across names only models separate queries. Reader count measures proofs mentioning a name. The future distribution of queries is unknown.

## Representation and trust

- For at least 1,024 new proofs, route by the first ten digest bits. Each candidate holds a four-byte tag, a 32-byte segment ID and a 16-bit position. Retain at most 1,024 candidates per bucket with new arrivals first. Confirm each candidate against the full 32-byte digest in the R12 page. Tag collisions, truncation or missing pages can increase work. Small batches and old R11 or R12 point entries still use the exact format.
- For at least 1,024 distinct names, keep a direct column when at least 512 proofs mention it or `C(n) ≥ 8192`. Partition other costs into `[0,128)`, `[128,512)`, `[512,2048)` and `[2048,8192)`. Within each band use the first seven bits of the label digest for 128 buckets. Cap each page at 64 KiB. Overflow columns and small batches stay direct.
- Try the direct key first, then up to four pages. Compare the complete UTF-8 name before decoding position gaps. Any necessary column missing sends the entire block back to current tokens. Source order, layout, scope and syntax checks remain independent. No absence claim follows from a missing record.
- Flush staged guards at the 16 MiB or 65,536 record thresholds and at batch boundaries. Preserve the existing oversize and rollback paths. Older clients can ignore unfamiliar keys and recover through misses. Read-only hits leave legacy columns unchanged.

## Reclamation

Keep R12's 24 MiB stored-value limit, transactional upper bound and exact reconciliation on pressure. Distinguish packs from 32-byte legacy keys by prefix, band and length in the existing BLOB index. Reclaim lowest bands first and oldest pages within a band, at most one range deletion per affected band. Seek one eighth of free space within the last necessary band. Meeting the hard limit prevents entering the next band just for reserve.

If reclaiming all packs in this transaction still leaves the table over budget, take only the oldest remaining records needed to fit. When the transaction removed no packs, seek reserve only during the first 128 FIFO removals. Continue past that point solely to meet the hard limit. This limits collateral loss when the previous transaction happened to exhaust the last pack. Different write schedules can still yield different survivors. Free pages need not reduce the SQLite file length.

## Evidence and limits

- #5436 cold static values fell from 8,759,482 to 5,702,133 bytes, with 42,019 names on 512 pages. The same 32 competing values now cause no eviction. Under a 5,236,544-byte allowance for the old index, dropping 256 pages preserves 912 guards, four fresh edit checks and one decoded column for `wcel`. Removing `df-topgen` costs 243 header replays.
- Disable priority alone under the same R13 layout and load and all compact route buckets are lost. The edit requires 925 fresh checks. At 4,186,384 bytes the current policy also reaches this boundary. No fact is permanently pinned.
- In two complete snapshots, holding direct columns and the packed byte limit fixed, independent single-name misses cost about 16% fewer estimated replays than grouping by reader count. More individual pairs are lost. The thresholds are provisional, the snapshots share one project and the pressure is synthetic. No general query distribution or whole-command speedup follows.
- Next study on-demand repair, read amplification for rare columns and the number of locations needed across several competing histories. Retain real edits, separate transactions, shuffled input and full eviction as controls.
