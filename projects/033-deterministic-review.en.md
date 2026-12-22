# Project 033 · Shared analysis and deterministic review

[中文](033-deterministic-review.zh.md) · [Principles 018](../references/018-deterministic-review.en.md) · [Reproduction and measurements](../benchmarks/project033/README.md)

22 December 2026 · Engineering record and proposal for review of the R3 prototype. This retrospective describes the implementation and applies [Methodology 003](../references/003_roadmap-methodology_v2.md) sections 6–8 to subsequent changes. The prototype passed the specified regressions. It remains unreleased. R4 is outside this decision.

## 1. Decision and scope

R1 introduced description and literal frame checks in `skfd lint --review`. R2 extracted four more predicates from reviews of lemma interfaces, mathbox moves and goal coverage. A label can appear in a compressed table and never be invoked. Counting it as an edge would affect both reachability and the number of callers.

**Adopt option B.** Keep shared facts in `skfd.analysis`. Rules consume read-only queries. Separate scope trackers and compressed proof decoders in each rule would duplicate semantics. Keep option C open. Evaluate a cross-language representation once a second implementation can reproduce the observations. `Queries` remains an experimental in-process protocol.

Follow the [capability boundaries of 029](029-catalog-compiler-boundaries.en.md) and the [acceptance responsibilities of 030](030-incremental-proof-checking.en.md). Native MM is the current input. Dedicated recognizers interpret set.mm notation. The [032 knowledge index](032-knowledge-index.en.md) supplies a cross-check on direct dependencies. Its deduplicated edges alone cannot reconstruct invocation counts. The index and optimizer have yet to migrate to this protocol.

## 2. One review

| Stage | Input and preconditions | Output and invariants |
| --- | --- | --- |
| Resolve | Entry, direct imports, selection, targets and consumer exclusions | Check direct imports. Full review also resolves package declarations. Import order affects the first literal match and confers no priority in policy conflicts. |
| Plan | Effective rules and explicit targets | `Plan.requires` computes their union. `CALLS` needs `FRAMES` and `NAMES`. `MATCHES` needs `FRAMES`. Selecting RV002 alone avoids proof decoding. |
| Collect | Reuse ordinary lint's `iter_statements` and include resolution | `Source` observes the same stream. No snapshot before completion. The CLI retains static diagnostics and omits review for an entry with source errors. |
| Query | Complete entry and requested facts | `Snapshot` retains a named `Contract`. Decoding shares `named_steps` with the linker. Reverse edges are lazy. Closures stop at direct imports. Unavailable relations raise `Unavailable`. |
| Evaluate | `Queries`, rules and their required facts | Record missing requirements in `skipped`. Order findings by path, line, label and code. Retain static results. Findings and advisory conflicts leave the exit status unchanged. |

The [query guide](../docs/analysis.md) specifies the domain of each operation. The [rule registry](../src/skfd/lint/rules.py) associates codes, required facts and checks. Try existing queries first. Give any new shared fact a definition independent of the message and a way to cross-check the result.

## 3. Acceptance scope of the eight rules

| Code | Observation | Negative control or limit |
| --- | --- | --- |
| RV001 | An assertion lacks a qualifying leading description. | Headers and directives do not qualify. No judgment of prose quality. |
| RV002 | Unpaired math backtick in a description. | A doubled backtick contributes no unmatched delimiter. |
| RV003 | An explicit `~` link has no target or an unresolved one. | Allow forward links. Exclude math and reserved page names. |
| RV004 | An earlier `$p` has the same literal frame. | Ignore local hypothesis labels. Retain variable spelling, mandatory hypothesis order and projected disjoint pairs. |
| RV005 | The outer condition also occurs in an essential premise, the inner implication has a conjunctive input and there is one local caller. | Two calls by one theorem qualify. Adding a second caller removes the finding. |
| RV006 | A proof calls an assertion in a different marked mathbox. | Unused slots and saved-result recalls add no calls. |
| RV007 | A `$a`, `$e` or `$p` formula uses a constant declared in another marked mathbox. | Syntax assembled from existing symbols may go undetected. |
| RV008 | A local assertion falls outside the union of selected local proof closures. | Off by default without targets. Invalid targets skip this rule. Order affects marginal coverage and presentation while preserving the union. |

See the [command guide](../src/skfd/skills/proofscaffold-prove/references/style.md) for exact matching conventions. Unselected rules do not run. Inspect `diagnostics`, the selection, `skipped` and `inherited` before interpreting empty `findings`.

## 4. Compatibility and package policy

Plain `lint` keeps the static output. `--review` runs RV001 through RV007 and reads installed native MM dependency declarations. `--review-target` adds RV008. Repeated `--review-rule` flags select built-ins only and may be combined with targets. Neither `verify` nor `format` executes the reviews. Successful review without declarations adds no empty `inherited` field.

[Package policy v1](../docs/package-lint.md) supports only `avoid-call`, scoped to its provider, and `proof-encoding`, scoped to the entire local entry. Inheritance follows installed MM dependencies and stops at Python units. Consumers can exclude one rule with `--ignore-inherited a::fmt`. Local settings do not propagate. Opposite encodings suspend that group. Missing transitive dependencies, cycles or incompatible transitive pins suspend the inherited phase. Bad direct imports or invalid command configuration can still fail static checks.

Installing a directory or a wheel with a descriptor includes `skfd-lint.toml` in the payload digest. Changing policy alone changes the pin. To withdraw a rule, publish distinguishable content and retain the original for replay. One payload is selected per unit name today. Opt-in style preferences, independent policy digests and concurrent versions remain open.

## 5. Evidence and the next change

- **Sanity and golden output.** An [18-line example](../tests/golden/test_project033_review.py) passes a single verifier and triggers every rule once. The [expected report](../tests/golden/project033-review.json) retains sites, related sites, ordering, coverage and call counts. A [negative control](../tests/feature/test_lint_review.py) passes review without findings and fails verification.
- **Adversarial and differential tests.** [Fact tests](../tests/feature/test_analysis.py) compare against the linker and verified index and perturb slots, scopes and labels. [Package tests](../tests/feature/test_lint_packages.py) exercise collisions, diamonds, pins, conflicts, local exclusions and invalid declarations.
- **Migration and cost.** Six existing workloads produced byte-identical R2 and R3 JSON. Peak memory on both whole databases rose from about 160 MiB to about 300 MiB. These runs support migration equivalence on those inputs. Performance improvement, false-positive rates, independent human review and release acceptance remain unestablished.

Before changing behavior, provide a [rule proposal](../CONTRIBUTING.md#review-rules) with impact and expected differences. Never reassign an old ID to a different meaning. Document the last applicable version and alternatives on withdrawal. Preserve counterexamples and account for each change to fixed output.

A separate cache proposal should compare cold and reused results while perturbing source, includes, dependency content, target order and policy individually. A separate backend proposal should identify available facts and pass the same query controls. Releases continue under the [existing policy](../RELEASE.md).

The [R4 follow-up](033-analysis-cache.en.md) records the cache design and its differential controls.
