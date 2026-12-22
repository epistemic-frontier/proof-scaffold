# Project 033 · R8 description and name dependencies

[中文](033-description-dependencies.zh.md) · [R7](033-call-graph.en.md) · [R9 static checks](033-static-checks.en.md) · [Principles](../references/018-deterministic-review.en.md)

22 December 2026 · Native experiment. Keep the eight predicates, report order, raw `Queries.description` words, package boundaries and independent verification. Continue to defer cross-language exchange.

## Acceptance

Use the pinned complete set.mm, the #5436 pair and the R7 baseline. Adding and deleting a forward target should change the status of exactly that name even when its readers never change. Preserve every occurrence, path, line and order. Compare raw comments and extracted syntax, positive and negative name lookups, entire reports and work observed at the scanner and resolver. Include a text-only edit, relocation, hidden links, stale or corrupt storage, unavailable names and duplicate references. Report costs separately for the complete review and for RV001–RV003.

## Design

Factor scanning out of RV001–RV003. Store syntactic evidence relative to the first word. Validate previous name lookups only after include expansion. The visible assertion domain includes local `$a` and `$p` labels and imported assertion spellings. Treat changed membership and new reads as dependencies. Keep locations and decisions live. No cached diagnostic or proof verdict.

### Three units of work

The main database has 51,708 assertions and 1,309,925 description words. R7 makes 155,124 calls to `description` across three rules. Keep that query intact and offer `markup(q)` for syntax. Start with the reader's last leading comment. Collapse horizontal space and preserve line differences. Scan a distinct text once for the first word, a possible unmatched opening backtick, and the raw targets and lines of unescaped tildes outside math. The empty text has a record too.

1. There are 47,815 distinct texts and 3,893 extra occurrences of the same texts. Moving the entire comment preserves syntax. Changing a line break between words can change it.
2. There are 22,218 eligible name occurrences. Keep repetitions in source order and anchor a split reference at the tilde. Headers, directives, escapes, math spans, external links and spelling eligibility follow the existing predicates. A final tilde without a target needs no lookup.
3. There are 9,575 distinct spellings. `absent_names(q, targets)` reuses both present and absent observations. Walk the current occurrences to emit findings with current paths and line offsets. Both helpers work with backends implementing only the R3 protocol.

### Visibility

Let D₀ and D₁ be the old and new sets of visible assertion names. Let T₀ and T₁ be the two queried sets. With a valid previous batch, check precisely

```text
(T₁ − T₀) ∪ (T₁ ∩ (D₀ △ D₁))
```

The first term can change with no edit to declarations. The second can change with no edit to descriptions. Reordering, changing a proof or switching between `$p` and `$a` does not change membership. Neither `$f` nor `$e` supplies a target. Take the union with direct import keys before the symmetric difference. Removing one of two providers of a bare spelling preserves existence. Unique attribution is a separate query. Unknown exports prevent the rule from running. Forward references are allowed here. Proof calls still resolve at their point of use.

An initial implementation rebuilt a JSON list of names from every declaration. Reading that list and building its replacement was expensive even when no target needed checking. The revised implementation uses the assertion keys already captured by the reader, including assertions with no comment. Local labels are individual tokens, so one space-delimited string suffices. Build sets only on change. When the entire single file is served by statement blocks, the ordered digest of block keys can certify the local component. An ordinary reader fallback, multiple files or a changed block sequence requires current local evidence. Fall back to final declarations if descriptions were omitted or if a duplicate essential shadowed an assertion in raw analysis. Check import keys independently even on a local hit. File size and timestamp cannot certify identity.

### Storage and lifetime

- Only an explicit `AnalysisCache` or `--review-cache DIR` writes persistent data. Native snapshots share one lazy scan even without disk storage. CLI retirement drops descriptions after their last use. Previously issued snapshots remain valid.
- Group syntax records by the first byte of the normalized text digest. Use full SHA-256 keys within each of the 256 buckets. When a write brings a bucket above 512 rows retain just the current batch. Entry paths locate the previous set of name reads. Removed targets are forgotten. Both record types use `docs_v1` with the existing integrity checks, compression, a 2 MiB individual limit and 16 MiB value budget. Use a private directory. Missing, oversized and damaged records can cost extra computation.
- Description plans without frames can use independent lexical block keys for entry files of at least 16 KiB. Smaller entries use the usual reader. RV001 through RV003 need no projections, slot counts or call graph. A full hit still reads and statically checks input, hashes texts, visits occurrences and constructs the report.

## Complete input checks

| Operation | Texts scanned | Names checked | RV003 findings |
| --- | ---: | ---: | ---: |
| Initial population | 47,815 | 9,575 | 0 |
| No edit | 0 | 0 | 0 |
| Edit only the `idi` comment to mention `r8future` twice | 1 | 1 | 2 |
| Append its target reusing existing text | 0 | 1 | 0 |
| Delete that target | 0 | 1 | 2 |
| Shift all lines down by two | 0 | 0 | 2 |
| Take the original input and rename `ax-13` | 0 | 1 | 656 |
| Restore original | 0 | 1 | 0 |
| Real #5436 edit in a separate cache | 2 | 0 | 0 |

The rename disrupts proof references and serves only as a syntax stress test. The extra axiom is synthetic too. All edits use temporary copies. The probe intercepts scans and actual lookups. Reconstruct syntax independently from R7 absolute token lines and compare raw words, occurrences, name membership and complete reports. Each side of #5436 has 50,681 assertions, 46,780 distinct texts and 9,229 distinct queried spellings. Only `f1resfz0f1d` and `f1resrcmplf1dlem` have newly scanned descriptions. The change from 934 findings to 933 still comes from RV005.

[Replay and resource measurements](../benchmarks/project033/README.md#r8-descriptions-and-name-reads) · [Queries and counters](../docs/analysis.md#interpreting-description-statistics)
