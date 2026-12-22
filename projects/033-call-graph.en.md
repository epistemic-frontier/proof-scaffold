# Project 033 · R7 incremental call graph

[中文](033-call-graph.zh.md) · [R6 frames](033-frame-dependencies.en.md) · [R8 descriptions](033-description-dependencies.en.md) · [Evidence and authority](../references/018-deterministic-review.en.md)

22 December 2026 · Native engineering experiment. Keep the public queries, review rules, verification boundary and opt-in flag. Defer cross-language rule exchange.

## Acceptance question

Can an unchanged set.mm and the R6 unused root float avoid all 48,618 proof-to-call computations while still observing a single changed invocation at both ends of an edge? Compare the ordered forward and reverse relations, closures, global bindings and entire review output against fresh analyses. Check additions, deletions, reordering, disappearing bindings and previously unused compressed header slots. Measure actual work, time and space separately.

## Design boundary

Use the ordered sequence of local proofs to assemble the current relation from reusable caller rows. A candidate needs identical proof tokens, the same compressed mandatory slot count and live agreement on assertion versus hypothesis for every explicit reference. Keep first-use order and multiplicity. Invert rows in bounded groups. Reuse a reverse group only when its exact ordered contributions survive. Never infer an empty relation from partial input. Keep positions, providers, owners, literal predecessors, static checks, rule selection and diagnostics live.

## Which global fact?

During an R6 warm run on the pinned 48,618-proof set.mm, roughly a quarter of the initial CPU samples landed in the compressed slot path and the rest of `Source._declare` excluding separately classified work. A sparse reverse query accounted for about one percent. This motivated retaining the resolved contribution of each proof and deriving a small index for queries in the opposite direction. The experiment keeps the eight rule implementations untouched.

### When is an outgoing row still valid?

A row is an ordered list of distinct assertion spellings with multiplicities. Its order is first invocation, even for repeated names in a compressed table. A replay of a saved result adds no invocation. Table membership by itself says nothing about use.

1. Select an old candidate by page and caller label. Hash the entire space-joined proof token vector with a fixed-width prefix giving the mandatory slot count for a compressed proof, zero for ordinary proofs. Metamath tokens contain no whitespace. Exact tokens fix the encoding, the written references and their order. The prefix fixes the numbering of the explicit and saved slots.
2. Immediately before resolving this proof, check its explicit names in the current environment. Prior invoked and unused assertions must all still be assertions. Each prior hypothesis must be active or a qualified imported float, and must have no overriding assertion. Keep local assertions after their declaration, mask the current proof's own label and account for intervening `$e` declarations. Imports retain the same precedence as ordinary resolution. Any change triggers the existing resolver, including all errors and the R4 slot path. An invalid proof makes the relation unavailable for the entire entry.
3. These tests determine for every selected slot either its unchanged spelling or its omission as a hypothesis. This fixes first-use order and counts. Implicit slots contribute no calls. The proof does not depend on which named hypothesis occupies each implicit slot **for this query**. Verification and the R6 contract have different inputs. A change of provider with unchanged name class can leave a row intact. Resolve its provenance against today's providers.

The argument assumes fixed analysis semantics, a trusted private cache and no digest collisions. Unsupported environments follow the existing `unavailable` paths. No rule is given partial negative evidence.

### When is an incoming page still valid?

Visit the expanded proof sequence in source order. Cut after each label whose CRC32 has seven low zero bits or at 256 callers. This limits one caller ordinal to one byte. The cut is a storage decision independent of physical files and the R5 lexical anchors. A directory keyed by the entry path maps each previous label to a candidate page. The key of a page covers its ordered caller labels. A page with a different membership cannot overwrite a row needed later in the same pass. A move can therefore cross the new cuts and still recover its old row. Screen each recovered row at its current source position.

This separation matters on #5436. An initial implementation looked up just the first label of each new page. Three moved proofs shifted cuts. Only four rows changed, but 325 rows went through the slot path again. A small regression moves the first and last of 616 ordinary proofs in opposite directions. The initial scheme rebuilt 142 unchanged rows. With the directory it rebuilds zero on that move and on undo.

Store one sorted dictionary of callees per page. Forward rows use dictionary indices in first-use order. Each callee's reverse postings are the increasing byte ordinals of callers in that page. Retrieve counts from their forward rows. Accept the old transpose only if the full ordered list of current callers matches and every row was restored. Otherwise transpose the current rows once. Only pages visited by this analysis belong to the result. Removed callers vanish even if their records remain on disk. Duplicate caller labels in raw analysis fall back to the original traversal. Ordinary lint still reports duplicate declarations.

For up to 128 requested labels the native batch method searches each dictionary and reads its postings. Dense requests such as RV008 use a scan and build the full reverse mapping lazily. Compute reachability from the current local graph on demand. Recompute links, literal predecessors, all sites and owners. Releasing the call relation drops the index with the rows and preserves previously issued snapshots.

### Storage and fallback

At the first proof, enable the index for an entry of at least 16 KiB or when multiple files have already been seen. This heuristic also leaves small wrappers with a local proof before their first include on the ordinary path. Only a request for `CALLS` with a usable explicit cache can write pages. The `graph_v1` table uses key-bound checksums, compressed values and the existing transaction. Limit each encoded page before and after compression to 2 MiB, and evict oldest writes above 32 MiB of retained values. Pages and the entry directory share this budget. Capacity excludes SQLite overhead and other tables. Losing the directory or changing the entry path can forfeit row reuse. A large permutation can also reload a page more than once. Corruption, eviction and oversize records can require recomputation. R6 and R7 can share the remaining tables. Never store target sets, diagnostics, policy decisions or proof verdicts.

See [counter definitions](../docs/analysis.md) and [reproduction](../benchmarks/project033/README.md).

## Whole-input evidence

The 4117c0ce input has 51,708 assertions, 48,618 proofs, 1,539,708 distinct local caller/callee pairs and 3,754,853 invocations. One entry directory and 446 reverse pages cover it. The #5436 inputs each have 47,673 proofs and 440 pages.

| Operation | Rows reused | Rows computed | Pages transposed |
| --- | ---: | ---: | ---: |
| Warm, unchanged | 48,618 | 0 | 0 |
| Add unused root float | 48,618 | 0 | 0 |
| Replace one explicit invocation | 48,617 | 1 | 1 |
| Undo the replacement | 48,617 | 1 | 1 |
| #5436 full replacement | 47,669 | 4 | 10 |

With identical default reports, changing the proof table of `wl-dfclel.just` from `wl-dfclel.basic` to its earlier literal match `dfclel` takes their caller counts from 1 and 38 to 0 and 39. The unchanged target `wl-dfclel` has a closure of 276 assertions, down from 278. The old and new global edge counts are equal. Comparing only totals or findings would miss a stale graph. Undo restores the original digests.

The four #5436 callers observed at the slot path were `f1resrcmplf1dlem`, `f1resrcmplf1d`, `f1resfz0f1d` and `pthhashvtx`. Those are exactly the rows with different ordered outgoing counts in independent fresh analyses. Only the first and third required fresh contract projections. Source order changed as well. The ten transposes and one directory update produced eleven graph writes. The graph grows by 15 distinct edges and 43 invocations. RV005 drops the observation on `f1resrcmplf1dlem`. The checks cover analysis behavior only. The edited input is an experiment and receives no proof verdict.
