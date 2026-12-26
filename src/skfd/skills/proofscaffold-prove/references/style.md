# Check proof sources before verification

Run these commands from a trusted checkout or use a project path. A directory with a Metamath entry selects exactly its include closure. Other projects select the sources under src if present. A bare installed unit name selects a read-only copy.

```sh
skfd lint . --json
skfd lint --review . --json
skfd format --check .
skfd format --diff --width 88 package.mm
skfd format --width 88 draft.mm
skfd lint identity.py --require setmm
```

Lint reads code without importing the Python builder. It checks include paths, scope, duplicate and inactive labels, proof holes, compressed proof syntax and the payload pins of direct Metamath dependencies. The Python checks include compilation and literal `ctx.deps["unit"]` lookups against explicit imports. Computed keys, Python exports and full proof semantics require a build. An unknown proof reference can be checked statically only when all providers are native Metamath sources.

## Review a Metamath contribution

Run `skfd lint --review .` from a project with its direct imports installed. For
a single extension, use `skfd lint --review extension.mm --require setmm`.
Add `--json` to save every source location. Review is advisory and read-only.
Ordinary lint errors still determine `ok` and the exit code. Each entry with
static errors is omitted from the review, so check `diagnostics` first. Python
files receive the usual static checks only.

Use `skfd lint --review-rule RV002 .` for one built-in or repeat the flag for
a selection. Selecting built-ins omits dependency advisories. RV008 requires
at least one `--review-target`. Any target also requests RV008.

On a checkout with `--review-base`, compare two local Metamath entries
using `skfd lint --review-base OLD NEW --json`. Review RV009 through RV012
for covered distinct pairs, propagated axiom changes, changed lemma callers
and frame variants. Inspect `comparison` and `skipped` first. For one linked
proof use `skfd lint --review-dv LABEL NEW --json` and read `dv_usage` even
when no finding fires. A caller may rely on a shared declaration. Reverify
the full linked unit after any manual edit. Only request
`--review-axiom-bound 'LABEL=@REFERENCE,-ax-x,+ax-y'` when a reviewer or
project has supplied the intended bound. Use `--sarif` in place of `--json`
for locations suitable for a code scanner. No upload is performed.

For set.mm-style declarations, run `skfd lint --review-usage NEW --json`.
Inspect `usage_checks.incomplete` and `skipped` first. Trace RV026 via
`evidence.path`. A violated `$j usage` claim concerns the written proof.
Leave the annotation and proof for the author to reconcile. With
`--review-base OLD` also inspect dependency changes, revision tags and
withdrawn guards. To check the label log supply `--review-base OLD
--review-changes OLD_TABLE NEW_TABLE NEW`. Historical corrections and
section notes can require a manual comparison.

For repeated reviews, use `skfd lint --review-cache "$HOME/.cache/skfd-review" .`
with a private directory outside source and installed packages. This opts in to
review and stores local statement blocks, frame projections, compressed slot
counts, calls, static checks, written proof references, description syntax,
name lookups and summaries of direct MM providers. Treat the directory as
sensitive source material. It can contain proof tokens, descriptions, paths, formulas
and labels. Use only a directory you control. Add
`--review-cache-stats` to send counters to stderr without changing JSON stdout.
For RV001 through RV003, inspect `texts_scanned` and `texts_reused` for distinct
descriptions. RV003 also reports `targets_checked` and `targets_reused` for
distinct references, including missing names. A moved or repeated reference
can change the report even when these counters show full reuse.
For static checks, compare `static_proofs_checked` with `static_proofs_reused`.
Among the reused proofs, `static_proofs_rebound` entered the ordered name
check, stopping at the first error. `static_proofs_guarded` shared checks
through an index of written names, including unused compressed slots.
`static_proofs_indexed` counts newly stored proof rows. A changed proof
sequence can reuse existing positions (`static_rows_reused`) in a new order.
`static_predicted_rows` counts adjacent positions confirmed by full digests.
`static_replayed_rows` counts proofs whose written names were extracted from
current tokens. This includes proofs that reused a stored position.
`static_route_hits` counts large-batch addresses verified against a full
digest. A short route tag alone cannot certify a proof.
`static_column_reads` and `static_column_pairs` count retrieved name lists
and their decoded positions, including old positions filtered out by the
current input. A packed lookup can load several pages (`static_pack_reads`)
while decoding just one name. `static_pack_hits` counts the names found.
For a narrow request the first direct miss can be resolved from the
current proof sequence. `static_projection_rows` counts proof texts
screened per name, `static_projection_candidates` counts those split
for exact matching and `static_projection_pairs` counts positions found.
`static_projection_hits` counts previously saved sequence-local results.
These are positions only. Visibility is always checked at the current site.
`static_projection_bytes` and `static_projection_write_bytes` count stored
value bytes read and written for these results. Broader failures may
scan tokens (`static_dense_scans`).
`static_budget_scans` counts full static value-size reconciliations and
`static_reclaimed_bytes` counts evicted values, excluding SQLite overhead.
`static_pack_evictions` counts discarded pages. `static_eviction_batches`
counts nonempty static DELETE statements. One statement can remove many
physical records, and one packed record can hold many logical names.
Whole-block checks and live scope handling still run. Review skips an entry
on a static error. Omit the cache option for an independent run. Cache
files are disposable.

Full review automatically inherits version 1 `skfd-lint.toml` declarations from
installed native dependencies. Inspect `inherited` and `skipped` before treating
an empty result as evidence. `avoid-call` concerns a direct invocation of the
publisher's assertion. `proof-encoding` requests compressed or uncompressed
local proofs. Opposite requests suspend that group only. Use
`--ignore-inherited publisher::id` or `ignore-inherited = ["publisher::id"]`
under `[tool.skfd.lint]` in the consuming project to exclude one rule.
Do not load dependency code for review.

| Code | Observation |
| --- | --- |
| `RV001` | The last comment immediately before a `$a` or `$p` label in the same file is absent, empty, a `$j` or `$t` directive, or a section heading. |
| `RV002` | A description has an unpaired backtick. A doubled backtick counts as a literal. |
| `RV003` | A trailing `~` lacks a target or an explicit `~ name` or `~name` has no matching `$a` or `$p`. Forward links and native direct imports count. The check takes label tokens only and skips math, `~~`, URLs and the [reserved mm page prefix](https://github.com/metamath/metamath-exe/blob/580b4bd5ae6f2a0d746398b0033cddccba1b418b/src/mmwtex.c#L2547-L2575). |
| `RV004` | An earlier `$p` has the same conclusion tokens, ordered mandatory `$f` and `$e` formulas and mandatory `$d` pairs. Hypothesis labels and proof bodies may differ. Variable names must match. |
| `RV005` | A theorem has the literal form `\|- ( P -> ( ( A /\ B ) -> C ) )`, an essential premise `\|- ( P -> ... )` and exactly one local caller. Inspect that caller before deciding whether separate `$e` inputs are useful. |
| `RV006` | A proof uses a `$p` or `$a` label from another marked mathbox. Each caller and label pair appears once. |
| `RV007` | A `$a`, `$e` or `$p` formula contains a constant declared by `$c` in another marked mathbox. The related site identifies that constant. |
| `RV008` | A local assertion lies outside the union of the selected proof closures. This observation requires an explicit `--review-target`. |

The `review` array has one report per successful Metamath entry. Each report
counts local `theorems` and lists `axiomatic_statements` with their locations.
This is an inventory of all reachable `$a` statements, including syntax and
definitions. Use an extension as the input and install the base separately to
isolate a contribution. The command does not compute a Git diff.

Each finding includes `path`, `line`, `label`, `code` and `message`. The
`related` location on RV004 is the first match in direct import order, then
local source order. `imports` records selected payload digests.
`compared_imports` lists only self-contained native providers. Other native
imports supply assertion names for RV003 and marked box declarations for
RV006 and RV007. Check `skipped` for unavailable evidence, including Python
providers, unknown ambient frames or undecodable proof slots. Text output
shows up to five examples per group.

### Inspect proof dependencies

For a contribution with two local goals, replace `first` and `second` below
with their `$p` labels. A target implies `--review`.

```sh
skfd lint --review-target first --review-target second extension.mm --require setmm --json
```

Each entry is independent. `usage.targets` counts local `$p` and `$a` statements
reachable from each root, including the root itself. `additional` counts
assertions absent from all earlier roots' closures in argument order. Imports
stop the traversal. `usage.callers[label]` maps each direct local calling
proof to its number of explicit invocations. A saved compressed result counts
at its construction. Recalls, unused header slots, comment links and syntax
implied by a formula add no proof edges. If any selected label is missing or
is not a local `$p`, the entry skips RV008 and returns no partial usage graph.

A zero-caller theorem may be a public result. A single-caller lemma may still
be the clearest interface. RV005 only matches a parenthesized token pattern
and points to the caller. Check whether it needs the implication itself.
Reviewers decide the mathematical role, reusability and placement of each
assertion. Counts depend on the chosen goals and input boundary.

RV006 and RV007 require two different explicit `Mathbox for NAME` headings
between matching `#*#*` separators in leading comments, as used in set.mm.
An explicit `(End of NAME's mathbox.)` ends the section. Unmarked sources
and ambiguous imports cannot establish a crossing. A grammar rule may use
only pre-existing constants, so a clean report cannot establish syntax
independence. Check the grammar in isolation before promoting a definition.

A second proof can intentionally avoid a dependency. RV004 points out
when its earlier match belongs to a different marked mathbox. Only an actual
invocation triggers RV006. Inspect both proofs before
deciding whether to share a lemma. Reviewers judge terminology, the accuracy of
the prose, generality and maintenance commitments. Keep `skfd verify`, upstream
`VERIFY MARKUP` and the project's `$j` checks in the workflow.

## Format proof sources

Format defaults to writing source files after preparing the whole change. Use `--check` for CI or `--diff` for review. Either preview returns a nonzero status for differences. Both commands support `--json` for diagnostics. The Metamath formatter normalizes whitespace, retaining line breaks, indentation and aligned statements. An explicit `--width` requests token-based wrapping, with long tokens and comments kept intact. Formatting Python requires Ruff, available in the `style` extra. Its output must preserve the Python syntax tree.

Keep historical artifacts, installation directories and hashed source inputs unchanged. Format a copy when a checksum or line number is part of the evidence. Review changes before updating any pins. Reinstall a changed source into a fresh proof path, then run `skfd verify` on the linked package and its consumers. Lint and format do not issue a proof verdict.
