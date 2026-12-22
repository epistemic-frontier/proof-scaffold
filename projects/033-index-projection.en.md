# Project 033 · R14 recovering sparse proof readers on demand

[中文](033-index-projection.zh.md) · [R15](033-reader-choice.en.md) · [R13](033-index-retention.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Counters](../docs/analysis.md#interpreting-static-checks) · [Replay](../benchmarks/project033/README.md#r14-local-projections)

22 December 2026. Research prototype behind `--review-cache`. The eight rules, public queries, diagnostic order and independent verification boundary stay unchanged.

## Which columns should we read?

R13 packed inexpensive names together to protect block guards, locator buckets and popular columns. A request for one position can now load several kilobytes. Reconstructing the column has a second complication. A sequence can establish its own reader positions but cannot certify the absence of other positions in the original segment.

Keep the R13 layout. When one or two names are suspect in a previously checked view, handle each name independently.

1. Use an in-memory or direct column if available for every required segment. Discard partial results on any miss.
2. Try saved positions for this exact ordered proof sequence and full label. On the second unresolved request for a name during the walk, try the shared packed column. Remember at most 64 recent names. This history affects only the lookup order.
3. Screen the current canonical statements for a space followed by the name. Every proof reference has this prefix. Split only matching statements and check exact tokens in the ordinary proof or compressed header, including unused labels. Formula tokens, encoded steps, longer labels and duplicate occurrences cannot introduce extra positions. Fall back to the existing path if no position can be confirmed.
4. Check visibility in the current scope. Reschedule after expiry or failed use. Run the original ordered diagnostic loop on failure. More than two suspects or a missing view still use live tokens or ordinary checking.

## Scope and cost of retention

Save only positive positions for a sequence with existing syntax evidence. Changing any proof label, body or order changes the key. Declaration changes permit position reuse but always require current visibility. Local recovery publishes neither a global column nor new proof rows.

For sequences of at least 32 proofs, save complete lists of 1–64 positions using unsigned 16-bit gaps. Allow 16 writes per walk. The static table retains its 24 MiB limit. Above 128 local lists, remove a batch to leave the newest 96. On actual byte pressure release local lists first, then apply R13 reclamation if needed. These are experimental thresholds.

## Full database

Define the low-frequency cohort by 1–16 distinct proof readers. Query each name independently over all relevant blocks of `set.mm`. The cohort has 37,002 labels, 79,002 name/block pairs and 125,498 reader positions. Start from the same state for each name and preserve only its own writes for an immediate retry. Bytes below are stored column and local values, excluding keys, guards, views, failed lookups and physical page overhead.

| Distribution | Names | R13 first | R14 first | R14 immediate retry |
| --- | ---: | ---: | ---: | ---: |
| One block | 21,979 | 55,157,015 | 0 | 756,978 |
| Several blocks | 15,023 | 56,823,172 | 56,823,172 | 40,925,399 |
| Total | 37,002 | 111,980,187 | 56,823,172 | 41,682,377 |

First reads fell by 49.26% with 1,290,286 bytes written. Across blocks the first request still loaded the same pages and incurred additional screening in the first block. Removing all 512 packed pages forces 5,830,822 row replays under the R13 miss policy. R14 screened that many texts and split 143,692 to recover all 125,498 positions. Immediate retries hit 60,065 saved lists and still screened 378,782 texts, splitting 29,312. Short blocks skip persistence. These independent trials do not measure long-term hit rate.

## Real edit and reclamation

After R13 matched pressure on the #5436 parent, removing `df-topgen` cost two pages (4,937 bytes) and 243 row replays in R13. R14 screened 243 texts, split one and wrote 42 bytes. A fresh process and a second deletion after undo each read just those 42 bytes for the name. R13 could still read the database. Each diagnostic stream matched uncached output byte for byte.

With 5,236,544 bytes available to the old index, fill all 128 local slots with real positions. One range deletion released them. Two more removed 256 packed records, leaving the same keys and value lengths as the control, including 5,191,210 bytes of old values. All 912 guards hit on revisit. The actual edit recovered 921 rows and added four rows with 225 pairs. `wcel` still read 35,919 positions directly. At 4,186,384 bytes the locators were lost and 925 proofs needed fresh checks.

Total static value reads for the first deletion only fell from 1,572,772 to 1,567,835 bytes. Live tokens still won on the mixed sample with two changing names per block. Paired commands showed no consistent speedup. A next experiment could use guard information to predict reuse across blocks and charge for making that prediction.
