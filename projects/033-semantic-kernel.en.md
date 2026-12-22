# Project 033 · R21 Rust semantic kernel architecture and differential controls

[中文](033-semantic-kernel.zh.md) · [Contract 019](../references/019-semantic-kernel.en.md) · [R20](033-memory-layout.en.md) · [Replay](../benchmarks/project033/README.md#r21-semantic-contract)

23 December 2026 · First phase of v0.3.x. Source baseline `b1e81719dabed2212093c64ddfd1611791710682`, release control [v0.3.0](https://github.com/epistemic-frontier/proof-scaffold/tree/342739c51f8aa4b603fb14473857f78f84ef3318). R21 adds design records, differential adapters and tests. Production code, compatibility entry points, versions and proof authority are unchanged.

**Let Rust interpret ordered statements and provide separate views of public contracts, checking contexts and dependencies.** Native MM and Builder can first converge at the statement layer. Independent acceptance must continue to read the delivered artifact. Two counterexamples constrain the design. Decoding too early can reject a valid link input. Dropping local disjointness too early can remove the evidence needed to reject a faulty proof.

## 1. What each subsystem knows today

Python paths start at `src/skfd/`. [Project 033 native review](../benchmarks/project033/native/src/) and [Project 030 local checking](../benchmarks/project030/native/src/) ship through one extension and receive different inputs.

| Subsystem | Existing implementation and overlap | Distinctions to retain |
| --- | --- | --- |
| Parser | [Authoring](../src/skfd/authoring/parsing.py) uses `core.peg`, notation registries and precedence. [Native input](../src/skfd/interop/mm.py) reuses `mmverify.toks` through `_Tokens` and resolves includes in `iter_statements`. Rust `lexer.rs / parse.rs` independently scan a single file | The DSL interprets notation. MM needs token order, provenance, descriptions and proof encoding. Review never executes Builder. Active includes fail in native 0.3.0 |
| IR | [Proof IR](../src/skfd/proof/ir.py) retains author steps, rules and references. [Builder](../src/skfd/builder_v2/builder.py) via `LIRVisitor` and `read_unit` both produce [ProofUnitIR](../src/skfd/core/unit.py) and [LIR](../src/skfd/core/lir.py) | One author step may expand several times. LIR retains relocatable units and origins. Rust `Snapshot` projects facts for queries. It lacks complete units, raw proof operations and emission origins. Counts cannot reconstruct LIR |
| Linker | [LinkerV1](../src/skfd/linker/api.py) resolves and checks access, extracts preliminary contracts, sorts units, extracts final contracts, projects disjointness, plans scopes, relocates and emits. Stage 2 and analysis both derive mandatory hypotheses and usage | Unit scopes, foundation, exports and relocation are specific to linking. `mandatory_vars` contains `$f` labels, `mandatory_var_ids` contains variables. `direct_dependencies` can include hypotheses. Level 1 checks access within the supplied closure. `ProofUnitIR` lacks a direct imports table |
| Lint | [Static checking](../src/skfd/interop/style.py) checks statements and visibility. [Analysis](../src/skfd/analysis/source.py) and [slicing](../src/skfd/proof/slice.py) share `Contract.from_active`. Linking and analysis share `core.proof_steps`. Rust implements `State / decode / Literal / Queries` and eight rules | Literal matching retains variable spellings and ignores hypothesis names. Direct calls preserve first use and multiplicity. Static errors, findings, skipped evidence and proof verdicts have separate meanings. Projects, package rules and disk caching still use Python |
| Checker | `TheoremSlice` scans a pinned monolith. The [module function `_advance`](../src/skfd/proof/session.py) and [packed.rs](../benchmarks/project030/native/src/packed.rs) execute substitution, stack and disjointness checks. `NativeAttempt` selects eligible edits | Local checking needs all active hypotheses and disjointness. The native path currently takes a Python-packed environment and edits. Open attempts and budgets retain Python paths. [mmverify](../src/skfd/verifier/mmverify.py), metamath-knife and the [axiom audit](../src/skfd/verifier/axiom_audit.py) have independent duties |

`from_verified` compares a digest supplied by the caller, who needs independent full verification evidence. Python source analysis, linking and mmverify share some reading or decoding paths. Their agreement cannot count as three independent proofs. We also used metamath-knife on the small verdict controls.

## 2. Proposed module boundaries

`source` pins files and sites. `unit` accepts ordered LIR from Builder or statements from native input. `resolve` supplies bindings and written references. `plan` determines final order. `scope` interprets that order to derive ordered frames and recoverable checking contexts. `proof` decodes with the frame available, feeding call counts or local evaluation. Isolate modules by dependency direction in one Rust workspace first. Decide crate boundaries after the interfaces stabilize.

```mermaid
flowchart TD
    M["Native MM"] --> U["Ordered units and sites"]
    B["Python Builder"] --> U
    U --> V["Binding and visibility"]
    V --> S["Unit order and scope"]
    S --> F["Frames and proof operations"]
    V --> L["Static checks and review"]
    F --> L
    F --> E["Relocation and emission"]
    F --> C["Local checking"]
    E --> A["Independent acceptance"]
```

| Request | Required projection | Work that can be omitted |
| --- | --- | --- |
| Static checks | Tokens, declarations, sites and visibility | Review, full formula stack and reverse callers |
| `lint --review` | Selected `Queries`, descriptions and ownership | Unrequested relations, local evaluation, emission |
| `link` | Bound units, order, scope plan, relocation, original proofs and origins | Review and proof search. Preserve representation or apply requested compression |
| Local edit | Target context, external contracts, operations, checkpoints and versions | Resident checking contexts for every other target |
| Full acceptance | Actual cold-built bytes, policy and expected exports | No shortcut from kernel state to a pass |

Proposed coarse requests are `open(plan, requirements)` for a session with negotiated versions and capabilities, `update(base, changes)` for checked revision handoff, `query(revision, selection)` for batches of facts, `link(revision, options)` for bytes, sites and diagnostics, and `check(revision, target, attempt, budget)` for provisional results. These signatures are design sketches. Keep the return shapes of `lint(path, targets)` and `Resident.lint` and the independent Python path when the extension is absent.

Python chooses permitted files, package versions, rules and presentation. Rust interprets authorized contents deterministically. Python can authorize a table of pinned files, leaving expansion at directive sites to Rust. If more input is needed, return a missing-file list and resume against the same pinned revision. The kernel cannot bypass the root, access the network or execute package Python. Keep the [package policy](../docs/package-lint.md) and defer cross-language rule representation.

### Memory and invalidation

Retain R20 single-writer buffers and compact rows. Keep blocks, reusable facts and scope recovery conditions resident. Materialize a target's `ProofContext` from checkpoints and later events. Checking sessions need an immutable projection or a pinned old generation. The writer must respect live readers. R20 moves rows in place and does not offer arbitrary historical snapshots. Measure extraction per target before measuring the cost of retaining a generation.

| Change | Recheck | Potentially reusable with existing guards |
| --- | --- | --- |
| Add or remove an unused compressed entry | Visibility, relocation, shifted recalls and encoding | Counts after confirming equal decoded calls |
| Change proof-only `$d` | Affected checking contexts and local decisions | Unchanged public frames and literal matches |
| Reorder mandatory hypotheses | Contract digest, slots, affected proofs and callers | The statement anchor if still equal under v1 |
| Change descriptions or preceding line counts | Markup, sites, maps and reports | Mathematical facts with unchanged semantic inputs after rebinding |
| Change provider or include closure | Bindings, visibility, ownership and affected imported frames | Blocks whose content and semantic reads still match |

## 3. Link order counterexample

Supply already resolved units to `LinkerV1.link` at `conformance_level=1`. Vary only the list order, keeping symbol allocation fixed. Foundation F declares `$c T $. $v x $. fx $f T x $. ax $a T x $.`. Ordinary U declares `goal $p T x $= … $.`. The last group adds ordinary D with `spare $a T x $.`.

| Proof in U | Valid permutations | Accepted by 0.3.0 | Accepted after ordering |
| --- | ---: | ---: | ---: |
| `fx ax` | 2 | 2 | 2 |
| `( ax ) AB` | 2 | 1 | 2 |
| `( ) A` | 2 | 1 | 2 |
| `( ax spare ) AB` | 6 | 6 | 6 |

The first two compressed cases raise `unknown compressed proof reference` for `[U,F]`. Preliminary extraction has yet to see `fx` and misses one mandatory slot. The fourth group happens to retain enough slots to decode. Staying in bounds cannot establish correct provisional binding. Only `spare` in the table requires D before U. This reproduces a low-level API fault. It does not establish a failure of ordinary driver-ordered CLI builds.

The [control](../benchmarks/project033/semantic_contract.py) keeps Stage 1, builds edges from `Theorem.references` and exporters, applies foundation precedence, then runs Stages 2 and 3 once in final order, reusing Stages 5, 6 and emission. All 12 results matched the respective ordered baselines in bytes and source maps. Both verifiers passed all four distinct outputs. Both permutations of invalid `( ax ) AC` still failed. The experiment compares default emission on resolved acyclic units. A production change must preserve Stage 4 cycle diagnostics and origins and cover compressed emission, independent ties and direct extraction in the [theorem browser](../src/skfd/web/theorem_browser.py).

## 4. Evidence across implementations

The [Python controls](../tests/feature/test_semantic_contract.py) ran both without the extension and with the released pair. Strict mode requires Rust review facts, PyO3, mmverify and metamath-knife 0.3.9. Each fixture compares only outputs that its layers can provide. The [Rust controls](../benchmarks/project033/native/tests/semantic_contract.rs) use actual `Queries` to test row aliasing across revisions, five call outcomes and compressed recalls.

| Controlled change | Observation | Migration requirement |
| --- | --- | --- |
| Interleaved `fx, h, fy` with `x` only in `$e`, another `fz` and a three-variable `$d` | The public frame keeps the first three and only `(x,y)`. Reverse label allocation in Builder gives the same frame after emission. Swapping `h, fy` and adjusting the proof preserves the statement hash but changes the contract digest | Slot order follows declaration order |
| Substitute `z` for `y` in `drop` and remove `$d x z` at the call site | Public contract and `drop` multiplicity stay fixed. Both verifiers switch from acceptance to rejection | Local cache reads include the full checking context |
| Compare `AZDB` to `AAB`, then remove the binding of the unused slot | Both original codes pass and use `a` once and twice respectively. A missing table label triggers `MM005` | Separate written labels, executed set and counts |
| A hypothesis alone, out-of-range recall, conclusion with wrong typecode | Known empty calls, unavailable calls, successful lint with failed verification respectively | Neither missing facts nor clean static status implies validity |
| Wrong essential and disjoint violation together | Both local backends report `essential_mismatch` at offset 3 on `a`. mmverify reports disjointness first. Both full verifiers reject | Compare local diagnostics field by field and independent verdicts by outcome |
| Commented, repeated and cyclic includes, top-level foundation `$d` | Python respects the root and rejects cycles. Native 0.3.0 rejects active includes. A valid monolith's top-level `$d` can fail foundation import | State input profile and capabilities |

### Coverage of complete databases

The [census](../benchmarks/project033/semantic_census.py) checks R17 input digests, streams the current Rust full `--facts` export and checks the frozen R18 digests. A repeated call counts one proof with any directly invoked assertion used more than once.

| Source | Fact rows | Frames | With disjoint pairs | Compressed proofs | Repeated calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| `4117c0ce` | 274,181 | 51,708 | 17,809 | 48,618 | 44,695 |
| #5436 before `9eb2c7bd` | 267,914 | 50,681 | 17,516 | 47,673 | 43,811 |
| #5436 after `83661b14` | 267,917 | 50,681 | 17,516 | 47,673 | 43,811 |

All three had zero ordinary proofs, zero frames with a mandatory `$f` after an `$e` and zero proofs with an unused assertion in the compressed header. The last metric excludes hypotheses. All three digests matched. This establishes agreement for the exported facts. Slot counterexamples, full linking and full verification require separate evidence.

On the released packages, 103 small cases matched the Python CLI byte for byte through both native entry points. The resident API matched existing reports on #5436 for the initial load and 16 edit/undo pairs, 33 requests total. Another eight covered the main sample, root hypothesis, description, targets, invalid input and recovery. R21 makes no new performance claim.

## 5. Six phases within v0.3.x

These milestones can share a version. R26 is a proposed separate integration phase. Patch numbers and changes to defaults depend on evidence.

| Round | Work | Evidence required to advance |
| --- | --- | --- |
| R21 current | Inventory, contract and counterexamples | Bilingual contract, replayable positive and negative controls and three pinned fact streams |
| R22 | Rust MM front end, file plan and statement events | Compare tokens, raw spans, notes, error sites and order for single files and include closures. Cover CRLF, escapes from the root, cycles, repeated includes and malformed input. Retain DSL entries |
| R23 | Unit IR, scope and public contracts | Converge Builder and native units. Compare interleaving, local bindings, disjointness, digests and full facts. Replay R19–R20 edits and fallback |
| R24 | Link planning, relocation and emission | Correct premature decoding and cover the browser. Compare normal and compressed output, source maps, access, cycle diagnostics and both verifiers. Allow documented corrections of baseline defects |
| R25 | Proof operations shared by lint and local checking | Compare eight rules, package configuration, R3 outputs and Python local edits. Cover open attempts, budgets, invalidation and stale commits. Keep independent acceptance |
| R26 proposed | Integration, fallback and version compatibility | Test installation with and without the extension, capability gaps and version mismatches on supported platforms. Remeasure full commands, #5436 first edit, undo, 16 cycles and peaks. Check cold builds and rollback before deciding defaults |

Keep a reference path for each phase. On an unexplained discrepancy retain the inputs, versions, relation and first difference at the earliest divergent layer. Stop expanding default use until resolved. R20's proposed work on large displacements and bounded transfer remains a performance question with bidirectional replacement controls.

Mingli Yuan set the research question and version scope. Codex performed the source inventory, differential experiments and drafting. Human review is pending.
