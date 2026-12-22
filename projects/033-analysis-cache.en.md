# Project 033 · R4 fact lifetimes and incremental review

[中文](033-analysis-cache.zh.md) · [R3 decision](033-deterministic-review.en.md) · [Principles](../references/018-deterministic-review.en.md)

22 December 2026 · Engineering proposal. Keep the eight predicates, static diagnostics, report order, package policy and verification boundary fixed.

## Ownership

A collector owns one ordered entry. Finish it before exposing queries. Discard scratch state at end of input. Construction prerequisites and retained relations have different lifetimes. A consumer of proof calls needs mandatory slots while decoding, but may have no use for a table of named contracts afterwards. Keep externally issued snapshots immutable across runs. Give the CLI a single-use path that can release a relation after its last reader. Build the full reverse index only for consumers that request it.

## Unit of reuse

Use the smallest expensive deterministic function with few inputs. For a compressed proof the decoder sees a concatenation of code fragments and an initial slot count. Cache the ordered histogram of initial slot indices. Saved-result recalls are outside that interval. Resolve the header anew and project the counts onto the current labels, skipping hypotheses and summing duplicate slots in first-use order. Keep syntax errors, unknown labels and failed decodes visible.

Version the data format and decoder semantics together. Require explicit cache selection. A miss, damaged record or unavailable directory must permit recomputation. Limit retained data. The cache may be deleted at any time. Use a private directory controlled by the caller. Cache entries confer no authority on a proof.

## Change controls

Reopen includes, validate provider payloads and pins, recompute frames, owners, link targets and earlier matches, resolve package declarations and rerun the plan. These facts depend on order and environment. Never use a file timestamp, theorem label or the previous report as a substitute. Compare cold, repeated and edited runs with R3 on complete set.mm. Vary the compressed code, slot binding, mandatory count, source positions, include resolution, dependency content and order, targets, exclusions and conflict policy separately. Record wall time, peak resident memory, reuse counts and exact output identity separately from proof validation.

## Implementation and invalidation

| Data | Lifetime and reuse test |
| --- | --- |
| Tokens, proof bodies, active declarations and comparison keys | Stream once. Track active `$f` declarations by variable and preserve their order among `$e` premises. Use `Contract.from_active` to project the candidates. Intern equal mandatory disjoint sets within the entry. The first literal match uses whitespace separators outside the token alphabet, with ordered anonymous hypotheses and sorted disjoint pairs. Clear temporary indexes before handing out a snapshot. |
| Statements, notes, contracts, names, calls and origins | `Plan.requires` includes construction prerequisites. `Plan.reads` controls CLI retention. Keep one text and its first line per description, and ordered parallel tuples for each row of call counts. The last declared reader retires a relation by dropping the collector's reference. Existing snapshots keep theirs. No partial call graph on failure. |
| Reverse edges | RV005 filters by frame and asks for callers of those candidates in one pass. RV008 may construct a complete reverse graph. The full report itself can then be large. |
| Compressed slot counts | The SQLite v1 key is SHA-256 over the initial slot count as eight big-endian bytes followed by concatenated UTF-8 code. A checksum binds each record to its key. Rewrap a proof or rebind a header and the same ordinal counts can be reused. A change to slot count or code needs its own entry. The header, active labels, static checks and usage graph are always evaluated locally. Ordinary proofs are counted directly. |
| Direct native library | Recheck installation and pin first. Identify a summary by resolved files directory, manifest schema, unit, entry, payload digest, dependencies in order, foundation flag and the owner and comparison projections. Keep assertions, ambient floats, owner evidence, constants and first literal matches. Bypass this cache for trees with `__pycache__`, which the payload digest excludes. Each consumer reconstructs import order and ambiguity. |
| Consumer decisions | Never persist lint reports, authority, policy decisions, conflicts, exclusions, goal order or coverage. A changed transitive policy is resolved again even if all local slots hit. |

Use `--review-cache DIR` on repeated reviews. It implies `--review`. Without it the CLI writes no analysis cache. `--review-cache-stats` adds counters to stderr. See the [Python interface](../docs/analysis.md) and [replay](../benchmarks/project033/README.md).

SQLite retains up to 65,536 rows in insertion order at commit, each at most 256 KiB. Released pages may remain allocated. Provider summaries use one atomically replaced file per installation and projection, capped at 64 MiB of serialized data. Private caches can expose labels, paths and formulas. Checksums detect accidental damage. Treat untrusted directories as untrusted input and use a fresh private location. Storage failures allow fresh analysis. Change the corresponding format version when the decoder, representation or provider semantics change.

The principal remaining cost for a local monolith is rebuilding source context and performing static checks and queries. The implementation reuses subcomputations during a scan. It still reads every local statement. No new proof acceptance path, third-party rule executable or stable interchange format is introduced.

[R5](033-statement-blocks.en.md) extends the opt-in cache to statement text and scope-dependent projections. The slot and provider limits above remain separate.
