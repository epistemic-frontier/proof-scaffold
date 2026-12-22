# Project 033 · R6 invalidation by assertion dependencies

[中文](033-frame-dependencies.zh.md) · [R5 blocks](033-statement-blocks.en.md) · [Principles](../references/018-deterministic-review.en.md)

22 December 2026 · Engineering experiment. Keep the native reader, public queries, eight rules, opt-in caching and verification boundary. Defer cross-language rule exchange.

## Acceptance question

R5 projects all 51,708 contracts again after adding an unused root float to set.mm. Aim for zero fresh projections, including the edited first block. Adding a member to a local `$d` group and reverting it should each affect exactly 30 contracts. Undo may restore some directly from an earlier block. Compare full named contracts, CLI reports, diagnostics and order. Include a root edit that does affect contracts to detect unconditional reuse.

## Validity

Keep R5's whole-block fast path. When the bytes or incoming stack differ, check the dependencies of each assertion. Its label and conclusion only locate a candidate. Validate every active `$e`, floating lookups for tokens in the conclusion and essentials including absent bindings, the relative order of named hypotheses and relevant disjointness constraints. Resolve current hypothesis objects without trusting old absolute stack positions. Replay all scope operations. Resolve includes, references, owners, earlier matches and policy in the current environment.

Count direct reuse, reuse after dependency checks and `Contract.from_active` projections separately. Check counters against independent call instrumentation and an uncached reference. Measure storage, cold, warm and edited runs.

## Two levels of reuse

### Symbols read by a block

As the native reader accepts a fragment, `BlockReader` records all tokens in `$a` and `$p` conclusions and `$e` formulas, including symbols without a floating hypothesis. On entry add the tokens from every currently active `$e` to obtain a set S. Proof bodies do not contribute to S. Resolve proof names and compressed slots against the current environment.

In each incoming scope retain every `$e`, each `$f` whose variable belongs to S and intersections of `$d` groups with S having at least two members. Preserve names, formulas, order and empty scopes in the digest. Direct restoration requires matching bytes, requested projections and restricted entry state. Replay every event, including blocks with no assertions. Resolve includes live and check individual projections in blocks containing an include.

Nonnegative references index the filtered entry sequence. Negative references count newly declared hypotheses backwards from the current stack top. A pop can only remove a suffix. Thus every surviving new local comes after all surviving entry hypotheses. Inserting an unrelated entry hypothesis cannot change those negative offsets. This works even after popping an incoming scope and reusing one of its former positions for a fresh declaration.

### Individual dependency records

After a block miss, in a small file or during include expansion, find a candidate by format version, assertion label and conclusion. Reuse requires all of the following.

1. Partition the symbols of the prior conclusion and essential premises by the result of floating lookup. Every absent binding must still be absent. Every bound variable must still be bound.
2. Retrieve all declarations for those bound variables and all live `$e` hypotheses. Check a digest of their interleaved kinds, names, full formulas and multiplicities in current order. A changed essential premise fails this check even if it introduces a variable outside the old partition.
3. Equal active `$d` group digests license reuse of the disjoint pairs. Otherwise check the relevant pairs only. Reject a new pair immediately. Each previously required pair must still be supported by at least one active group. Reordering, splitting or duplicating groups can preserve this relation.

The block test conservatively covers every assertion's possible inputs. The individual test follows from R4 projection semantics. Equal conclusions, equal essential hypotheses and matching positive and negative lookups fix the set of mandatory variables. The ordered named hypotheses and mandatory disjoint pairs then determine the contract. Bind current objects on success. Project with `Contract.from_active` on failure. This assumes fixed reader and projection semantics, a trusted cache and collision-free digests.

## Persistence and costs

Use the same opt-in `--review-cache DIR`. The block key version changes. R5 slot histograms and provider summaries remain reusable. The private SQLite table `frames_v1` retains one record per key with a checksum bound to its key. Cap each record at 256 KiB and evict in insertion order at commit to retain at most 64 MiB of values. Indexes, pages, lexical blocks and slots are separate costs. Aborting the collector rolls back writes. A direct block hit does not refresh the individual record, so cycling between versions can require further checks or projection. Damaged or evicted records allow recomputation.

`frames_reused` includes direct restorations and `frames_rebound`. The latter counts successful checks among `frame_checks` individual candidates. `frames_built` counts actual projections. The full input, static checks and rule selection still run. See [queries](../docs/analysis.md) and [replay](../benchmarks/project033/README.md).

## Whole-database controls

`scope_probe.py` uses uncached R5 as a reference and independently records the assertion label at each `Contract.from_active` call. Compare locations, labels, kinds, conclusions, ordered named mandatory hypotheses and disjoint pairs. The first four rows share one evolving cache and 51,708 assertions. The last row is a separate comparison on 50,681 assertions.

| Operation | Contracts changed from preceding state | R5 projected | R6 individual checks | R6 projected |
| --- | ---: | ---: | ---: | ---: |
| Add `A` to a local `$d` group | 30 | 85 | 85 | 30 |
| Undo local edit | 30 | 62 | 62 | 25 |
| Add an unused root float | 0 | 51,708 | 46 | 0 |
| Return to original input and swap `wph` and `wps` | 5,144 | 51,708 | 21,880 | 5,144 |
| Replace the complete database across #5436 | 2 | 953 | 952 | 2 |

Undo restored five changed contracts directly from the original lexical block. The 25 fresh labels were all in the affected set. The unused root float required individual checks only in the first block. The remaining 942 needed none. The ordered projected labels exactly matched the changed labels on the local edit and root swap. Only `f1resrcmplf1dlem` and `f1resfz0f1d` required fresh projections on #5436. One conclusion changed key and one individual check failed. The swap tests ordering. Its compressed proofs have not been re-encoded or verified.

On this host the single unused-root CLI pair fell from 20.653 s to 16.504 s. The median of three unedited warm runs rose from 16.878 s to 17.911 s. The single #5436 pair rose from 16.452 s to 17.045 s. Initial population time and disk use increased too. Keep reuse opt-in and measure storage overhead, static checks and global reconstruction separately before further optimization.

[R7](033-call-graph.en.md) measures the remaining warm work and maintains the local call graph across edits.
