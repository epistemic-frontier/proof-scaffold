# Reference 019 · Rust semantic kernel contract

[中文](019-semantic-kernel.zh.md) · [Terminology 000](000-terminology.en.md) · [Foundation scope 010](010-foundation-scope.md) · [Proof API 013](013-proof-api-for-verification-construction-search-and-exchange.en.md) · [Review principles 018](018-deterministic-review.en.md) · [R21 evidence](../projects/033-semantic-kernel.en.md)

23 December 2026 · v0.3.x · R21–R22 draft for review. These requirements guide differential tests and migration. Type names describe logical values. Storage, cache encoding and the PyO3 API can evolve separately. See the engineering record for current behavior and gaps.

**Define the order of mandatory hypotheses once per assertion.** Linking uses that order to identify compressed slots, review compares interfaces and checking consumes operands. Each needs a different context and has different authority. The common input is an ordered statement with scope and provenance.

## 1. Input, identity and order

Bind each request to an immutable plan. Identify the entry, files by content, permitted include edges, units and exports, providers and payload digests, input profile, conformance level, requested capabilities and configuration. Paths and timestamps cannot establish content identity. Changing any semantic input or option creates a new revision. Selecting rules affects which facts are needed and what gets reported.

| Object | Recoverable information | Lifetime |
| --- | --- | --- |
| Source site | File identity, half-open raw byte range, line and include chain, or Builder origin and statement ordinal | One input. Keep a map back to raw positions through newline normalization |
| Name | Spelling, namespace, definition origin and kind | Preserve ambiguity until resolution. Distinguish unit symbols, scoped declarations and emitted names |
| Unit | Identity, kind, ordered statements, exports, evidence of explicit imports and provenance | Evidence of imports may be absent. Record the effective access policy |
| Statement | Scope boundaries, declaration kind, label, math string, proof representation and origin | Follow source or link order. Keep comments, descriptions and ownership separate from proof tokens |
| Snapshot | Semantics version, input revision, effective configuration and available relations | Symbol numbers, row indices, borrowed strings and slices belong to one snapshot |

Keep the unit key `(origin_module_id, local_name, kind)`. Distinguish definitions from different origins and retain each binding site for inputs with redeclarations. Use the relocation table for emitted names. Join LIR `typecode` and `expr` exactly once when comparing full formulas. Across implementations compare names in an agreed namespace, declaration order and content. Numeric IDs are local addresses. Preserve allocation order explicitly wherever it affects existing relocation.

## 2. From statements to assertions

1. Expand native includes in lexical order. Ignore directives inside comments, resolve permitted relative paths, include each file once and check the active chain for cycles before deduplication. The Python authoring layer interprets DSL notation and types, then supplies a unit with origins via Builder. No implicit notation, dependencies or premises in the kernel.
2. **Resolve visibility before decoding.** A single entry follows expanded order. For multiple units resolve names, check exports and access, then derive ordering edges from written references. Use every ordinary proof label or the entire compressed table. At most one foundation may exist. It is dependency-free and emits first even for an empty table. Keep origins on cycles, collisions and invisible references. Preserve deterministic tie handling and order within each unit.
3. Fold scope over the final order. Track active variables, ordered `$f/$e`, `$d` and label bindings. Pop local bindings on scope exit. Retain the frames captured by assertions at declaration. Isolate ordinary units. Apply 010 to ambient top-level foundation floating hypotheses. Foundation import has its own restrictions on top-level `$e/$d`. Record checks of closure exports separately from checks of direct imports against a manifest.
4. For each `$a/$p` derive the two views below. Bind the assertion for subsequent use. Self and forward references are invalid. When variables, typing or bindings are insufficient for checking, report the missing evidence. A readable static projection alone cannot serve as an executable context.

Let `V` be the active variables, `H` the active hypotheses in declaration order, `D` the union of active disjoint variable pairs and `C` the conclusion. Let `M` contain the members of `V` occurring in `C` or any active `$e`.

| View | Contents | Question |
| --- | --- | --- |
| `AssertionFrame` | `C`, the stable subsequence of `H` containing every `$e` and each `$f` for a variable in `M`, and the pairs of `D` with both endpoints in `M` | Which operands and disjointness conditions does a caller owe? |
| `ProofContext` | Target, all active hypotheses and variables, constants, full `D`, visible prior assertions with their contracts, allowed external inputs and revision | Can this proof execute here? |

A large `$d` group can stay compact. Its logical meaning consists of all unordered pairs of different members. Deduplicate for comparison and retain the lifetimes of overlapping scopes. A floating hypothesis label, its variable and its slot are distinct. Concatenating separate lists loses interleaving. Recover the checking context on demand to avoid copying the entire environment for every assertion.

## 3. Proof representation and four dependency relations

Keep either an ordinary label sequence or a compressed table and code. Initial compressed slots contain the ordered mandatory hypotheses followed by every table entry, including duplicates. Decode into named operations, saves and recalls with source locations. The checker owns the formula stack and validates the existence of a value to save. Unknown slots, truncation, illegal characters and overflow must fail explicitly.

| Relation | Derivation | Consumers |
| --- | --- | --- |
| Written references | Ordinary labels or compressed table in order with duplicates | Visibility, static diagnostics, unit order and relocation |
| Executed named steps | Resolve slots to hypotheses and assertions. Saves and recalls add no named steps | Replay, step locations and the linker's deduplicated set |
| Direct assertion calls | Filter named steps to assertions, aggregate counts in first-use order | Review, reverse callers, closure. The knowledge index can project unique edges |
| Reads of facts | Record binding, scope, absence, configuration and input observations | Invalidation. Looking up an unused table entry still establishes a dependency |

With no mandatory hypotheses, `( a join spare ) AZDB` uses `a` once, saves the value, recalls it and invokes `join`. Removing `spare` moves the recall to `C`. Writing `AAB` instead uses `a` twice. All three versions have the same set of calls. Only the first two have identical counts.

## 4. Queries, reuse and evidence

Check input profile and capabilities before execution. An unsupported capability can select the complete Python path explicitly at that point. Report malformed input, static issues, rejection and budget exhaustion without retrying them as capability misses. Publish diagnostics alone for a statically invalid input. A previously accepted snapshot keeps its own revision.

For a valid snapshot distinguish an unrequested relation, an unavailable relation with cause, a missing declaration, an inapplicable declaration kind and a value. An empty collection is a value. Only a complete relation supports inference from absence. One decoding failure can currently invalidate the entire call relation. A partial prefix cannot supply a complete reverse closure. Static issues determine ordinary lint failure. Review observations are advisory.

| Comparison | Minimum evidence |
| --- | --- |
| Sources, artifacts and sites | Raw bytes and plan or output digest, plus a separate source map comparison. Rebind positions even for equal contents |
| Literal lint matches | Ordered hypothesis kinds and formulas, conclusion and public disjoint pairs under the rule. Retain variable spelling |
| Named statement and application interface | Preserve `skfd.statement.v1` and `skfd.contract.v1` canonicalization and vectors. Equal statements may still change slots |
| Local execution | Same checking semantics, all inputs to `environment_hash`, proof content, starting state, options and version. Check base and attempt revision again before commit |
| Release | Same delivered bytes and independent verifier and policy evidence under Project 030 |

Snapshots can share immutable data. A single writer validates before handoff. Cancelled and stale requests cannot publish. An old index identifies candidates. Reuse requires full content and semantic read guards. Recompute if these cannot be established. Compare fresh, first edit, undo and sustained edits against corresponding new results. Matching native rows, public contracts or diagnostics alone cannot authorize reuse of a check.

### Sessions and read-only inputs across processes

A workspace may own distinct target sessions. Share immutable source and sites by input revision. Bind proof checkpoints to artifact, execution environment and proof. Address contiguous sections by bounded offsets across processes. Check image version, expected identity and section bounds before use. Each reader owns a valid mapping. Publishing a revision must preserve pages in use. Mapping lifetime and commit eligibility are independent.

Workers keep edits and checking state private. One coordinator owns the writable workspace. It checks task and response bindings, target version and attempt revision, then rechecks cycles and policy against the current graph. Local acceptance applies to the examined context. One target's commit may affect another target's eligibility. A lock within one process cannot serialize other processes. See [R22](../projects/033-mm-frontend.en.md) for a layout and controls.

## 5. Rust, Python and independent acceptance

| Layer | Intended responsibility |
| --- | --- |
| Rust kernel | MM scanning within a supplied plan, binding, scope, contracts, proof operations, facts, link planning and local RPN execution. Static checks, review, emission and local checking consume separate views |
| Python | DSL, Builder and proof construction, installation and provider selection, file access policy, project and package rule configuration, CLI, presentation, session coordination and compatibility backend |
| PyO3 | Exchange pinned inputs or revisions in batches. Negotiate semantics and capabilities. Return selected projections, diagnostics or artifacts and origins. Avoid per-token callbacks and raw row numbers across revisions |
| Acceptance | Audit axioms and exports from fresh output and run mmverify and metamath-knife. Record actual success, rejection or incomplete execution. Preserve independent parsing and checking paths |

For local evaluation take operands in frame order. Build typed substitutions from floating hypotheses, check essentials and distinct variables, then push the substituted conclusion. For each public disjoint pair every cross-pair of active variables in the two substituted expressions must differ and have a disjointness condition at the call site. A closed proof must leave exactly the target. Distinguish open attempts, exhausted budgets, rejection and local success. Compare structured diagnostics and status between Python and Rust local backends on their common domain. Compare independent verifier decisions on identical bytes and retain their own error ordering and messages.

[Project 030](../projects/030-incremental-proof-checking.en.md) levels L0–L4 remain in force. A public interface grants no axiom permission. Lint cannot issue proof verdicts. Local success cannot replace integration or release evidence. Retain Python controls, read-only review rules and the existing rule language during this work.
