# Project 033 · R12 locating, recovering and evicting old indexes

[中文](033-index-recovery.zh.md) · [R11](033-static-index.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Counters](../docs/analysis.md#interpreting-static-checks) · [Replay](../benchmarks/project033/README.md#r12-index-recovery) · [R13](033-index-retention.en.md)

22 December 2026. Research prototype behind the existing `--review-cache`
option. Preserve R10 visibility, R11 views and column projection, all eight
rules, public queries, diagnostic order and the independent verifier.

## Three independent costs

| Operation | Evidence | Fallback |
| --- | --- | --- |
| Locate an old position | An exact proof sequence view or the full 32-byte digest of a label and proof body | Try a point bucket when prediction fails. Check syntax afresh without evidence. |
| Recover written names | A body guard, projected columns or tokens from the current statement | If any required column is missing, replay the entire block from tokens. Check current visibility separately. |
| Evict old values | Transactional upper bound, reconciled against actual sizes on overflow | Bootstrap accounting from the static table. Evict only on measured overflow. Missing records can never establish non-use. |

### Location

A matching sequence view supplies positions without individual hashing.
For a new sequence, start each block with a point lookup. The previous
position suggests the next ordinal. New `static.digests.1` pages contain
up to 64 full digests. Confirm every suggested position by exact comparison.
A single-row segment needs no page. Keep at most eight pages per traversal,
including misses. After two failed predictions wait for adjacent point hits
before trying again. Reordering, replacement, missing pages and integrity
failures can all take the ordinary point path.

### Recovery

R12 neither writes nor loads `static.page.1` forward name pages. The
statement reader already splits each proof. When names are needed, take
them from the current tokens in first-occurrence order, including unused
compressed header slots. Require syntax evidence for this shortcut. Fresh
proofs run the original checker. Failure still enters the ordered reference
loop before the theorem itself becomes visible.

Request columns for up to two suspects per block. More candidates or any
missing required column select token recovery. Test visibility on first use,
after expiry or after a failed use. Publish only blocks without new errors.
A surviving view may still refer to missing columns. Such queries can keep
falling back until a new index is built.

R11 point buckets, columns, views and body guards remain usable. R9/R10
syntax evidence also works. Old segments lack digest pages and warm hits
do not force migration. An R11 client reopening an R12 directory retains
its existing missing-page fallback.

### Eviction

The `static_v1` budget remains 24 MiB of stored values, with a 2 MiB
record limit. Reconcile sizes on first static publication. SQLite triggers
charge the entire inserted or updated value to `static_budget_v1` within the
same transaction, including writes from older clients. Overwrites and
deletions can overstate usage. Reconcile on overflow before deleting.
Read-only hits skip maintenance. Rollback also reverses the charges.

If actual usage exceeds the budget, delete oldest row IDs in a batch to
reach seven eighths of the limit. Keep a lone newest record if it fits.
The reserve amortizes repeated evictions at the cost of potentially losing
more useful history. Check the separate slot limit only when that table
changed. Value bytes exclude keys, database pages and journals. Freed
SQLite pages can be reused without reducing file length.

## Evidence and limits

Of 921 old proofs in the nine changed blocks of #5436, 900 were confirmed
at the predicted position. Point lookup decoded 338 entries, down from
10,525. Only four new proofs and 225 pairs were appended. After removing
`wcel`, the current views again selected 35,919 ordered checks from 35,923
positions. Restoring the declaration recovered the same 933 findings.

Shuffling each changed block independently yielded zero predicted hits
and 15 extra digest pages. Local order matters. On the complete set.mm
sample static value bytes fell by 18.8% and the SQLite file by about 1.2%.
Measure cold builds and end-to-end latency separately.

A surviving view can save syntax checks while requiring every written
name to be recovered. Record priorities are experimental interventions
on scratch copies. The implementation retains FIFO. Compare recovery and
eviction costs across more histories before choosing a retention policy.
