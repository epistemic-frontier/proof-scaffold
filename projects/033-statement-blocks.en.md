# Project 033 · R5 statement blocks and scope invalidation

[中文](033-statement-blocks.zh.md) · [R4 lifetimes](033-analysis-cache.en.md) · [Principles](../references/018-deterministic-review.en.md)

22 December 2026 · Engineering experiment on the R4 boundary. Keep the Python query API, eight rule predicates and verification boundary intact. Defer a cross-language rule representation.

## Hypothesis and unit of work

R4 reuses compressed proof counts but still tokenizes the entire local database and projects every frame. Test whether the existing lexer can certify runs of complete statements, with positions relative to the run. Use content-dependent cut points so that a length change early in a file can resynchronize. An incomplete or invalid fragment must fall back to the ordinary reader without leaking speculative state. Keep include resolution live, including directory precedence, repeated paths and cycles.

## Two validity questions

1. Does this sequence of bytes start and end at a statement boundary under the same reader semantics? Reuse lexical events and rebase lines at the current path.
2. Does its incoming scope agree? If so, reuse projected mandatory hypotheses and disjoint pairs. Otherwise interpret the events against the current scope. Recompute the incoming state at the next boundary. Closing a scope restores its parent's input, including the order of active hypotheses.

Never let a local hit stand for global agreement. Resolve proof references, owners and ordered imports in the current environment. Rebuild earlier matches, links, usage and policy decisions in order. Static lint retains responsibility for diagnostics. The verifier does not consult the cache.

## Acceptance

Compare full CLI output with R4 for a complete set.mm, the #5436 edit, and local changes to proof text, leading comments, names, `$e`, `$f`, `$d`, scope boundaries and includes. Compare public queries as well as reports. Track lexical reuse separately from frame reuse. Record cold cost, warm cost, cache size and peak RSS. Expose cases where invalidation must continue to the end and where reuse resumes. Keep performance observations separate from proof acceptance and fixed CI timing limits.

## Implementation choices

Reuse the existing `--review-cache DIR` option. Only plans requiring `FRAMES` attempt local block reuse. Files under 16 KiB use the streaming path. Read all local bytes on each run, with the same `IncludeGraph` and `stream_statements`. R4 slot counts and provider summaries remain usable.

1. **Cuts.** Look for lines ending in `$.` or `$}` in a 512 KiB window. After 16 KiB, sample candidates on the low seven bits of CRC32 over up to 64 trailing bytes. Prefer the next candidate after half the window. Stage callbacks for descriptions and section markers until the original lexer accepts the entire fragment. When no reliable cut fits, or a trial parse fails, read the remaining file from the last confirmed boundary. CRC32 only selects positions.
2. **Events.** Hash the version, description and owner projection flags and exact bytes with SHA-256. Keep statement tokens, relative lines, requested notes and candidate section markers. Rebind paths, absolute lines and owners during traversal. Resolve `$[` anew. A block with includes can reuse lexical events alone. The next block compares the stack after expansion.
3. **Contracts.** Hash an ordered stack of scopes. Each contains interleaved `$f` and `$e` hypotheses with kinds, labels and formulas, and the sorted members of each `$d` group. Preserve empty scopes and ambient hypotheses from the foundation. A flat sequence of hypotheses could diverge after `$}`. Store mandatory positions on the active stack and mandatory disjoint pairs. Rebind positions to current named hypotheses and the current conclusion. Popping a scope restores previous positions. The static pass checks `$v` and `$c` every time. Neither declaration directly enters R4 frame projection.
4. **Propagation.** Keep one projection per lexical key, for its last incoming stack. Apply every scope operation in order. When an incoming stack changes, project with `Contract.from_active` and compare again at the next boundary. Local edits can resynchronize after `$}`. Root edits may propagate to EOF. Rebuild name binding, earlier matches, calls and policy in current order. Stack equality only licenses frame reuse.

The invariant follows by induction over blocks. Start from the current foundation hypotheses. A lexical hit reproduces the same input events. A miss uses the same reader. Since all scope transitions run, equal incoming stacks give equal active hypotheses and constraints at each assertion, so the positions still refer to the correct hypotheses. Different stacks force projection. The argument assumes a trusted cache and fixed reader and projection semantics. It makes no assumption about the rest of the file.

## Persistence and boundaries

The private SQLite table `blocks_v1` commits in the same transaction as the slot counts. Each record uses compression and a checksum bound to the key. Both raw and compressed payloads have a 2 MiB limit. At commit, evict in insertion order to retain at most 128 MiB of block values. Database pages, indexes, slot counts and provider summaries are separate costs. Closing an unfinished collector rolls back writes. Bump the block key version when lexing, description, marker selection or projection semantics change.

Treat the cache as source material. It can include local proof tokens and comments. Use a private directory you control outside sources and installed packages. Checksums detect accidental damage. The cache is off by default and disposable. See [counters](../docs/analysis.md) and [replay](../benchmarks/project033/README.md).

## Whole-database observations and decision

The [pinned input and measurement procedure](../benchmarks/project033/README.md) cover 48,618 theorems and 3,090 axiomatic statements. The nine default seven-rule outputs agreed byte for byte with 975 findings. The separate two-target RV008 report also matched R4. Median warm time over three pairs was 15.910 s for R5 and 19.545 s for R4. Cold population rose from 30.300 s to 32.628 s and disk usage from 21.4 MiB to 43.1 MiB. The real #5436 replacement reused 904 of 913 blocks. The single R4 and R5 timings of 16.480 s and 16.264 s are too close to establish an edit speedup.

`scope_probe.py` compared all 51,708 named contracts with uncached R4. All three operations used one evolving cache. Differences are relative to the original input.

| Operation | Lexical misses | Hits with a changed incoming stack | Fresh projections | Different contracts |
| --- | ---: | ---: | ---: | ---: |
| Add `A` to local `$d` at line 104002 | 1 | 2 | 85 | 30 |
| Undo that edit | 0 | 2 | 62 | 0 |
| Add an unused variable and `$f` at the root | 1 | 942 | 51,708 | 0 |

The local edit strengthened disjointness for 30 assertions including `cantnfs` and left all findings unchanged. Undo hit every lexical block and still required projection in two blocks. These cases separate report equivalence, lexical reuse and scope validity.

Keep the implementation opt-in. Use the root case to evaluate any future narrowing of the scope key. Such a change must handle newly available floating hypotheses, variables introduced by essential hypotheses and rebinding of shifted positions. Retain the uncached control and defer cross-language rule exchange.

[R6](033-frame-dependencies.en.md) addresses that root case and measures the cost of rechecking individual dependencies.
