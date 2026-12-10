# Project 030: Incremental Proof Checking and Independent Release Acceptance

> Status: Closed on 2026-12-10 for the pinned workloads in section 7. The design was frozen on 2026-12-09. Section 9 records the phase decisions and nine initial regressions.

[中文版](030-incremental-proof-checking.zh.md)

## 1. Decision and scope

Optimize the time from a candidate edit to the first reliable diagnostic. Python retains the existing ProofBuilder script entry point. A resident process checks one theorem in a fixed environment. Release rebuilds the full dependency closure with real proofs from pinned inputs for independent verification. ProofScaffold owns building, diagnostics and verifier integration. Proof Lab owns task admission, the interpretation of natural-language implications, the scope of finite evidence and archival. Each project supplies its foundation policy under the backend boundary in Project 029.

See [Terminology 000](../references/000-terminology.en.md), [Link Model v4](../references/002_link-model_v4.md), [roadmap and definition of done](../references/003_roadmap-methodology_v2.md), [Proof API 013](../references/013-proof-api-for-verification-construction-search-and-exchange.en.md), [Project 029](029-catalog-compiler-boundaries.en.md) and the [white paper](../WHITEPAPER.zh-CN.md).

## 2. Implementation baseline

Use the v0.0.13 full build as the control and record the exact candidate revision. Authoring Step already carries label, op, args and ref. Proof retains theorem-local active DV pairs. Sessions must scope signature indexes to snapshots and avoid Python object addresses in references across revisions. Linker Stage 2 records floating and essential hypotheses separately, and its proof references may include local hypotheses. Stage 3 supplies mandatory DV. Export across processes needs a richer contract. The emitter assembles the whole text with statement-level origins, and the bundled mmverify expands compressed proofs. These facts determine tests for cache isolation, contract export, step diagnostics and peak memory. [Authoring IR](../src/skfd/proof/ir.py) · [Stage 2](../src/skfd/linker/passes/stage2_contracts.py) · [Stage 3](../src/skfd/linker/passes/stage3_disjoint.py) · [Emitter](../src/skfd/linker/emit/emit_mm.py) · [mmverify](../src/skfd/verifier/mmverify.py)

## 3. Snapshots, attempts and contracts

Provisional terms follow. A Base Snapshot identifies immutable declarations, scopes, dependency indexes and configuration by content. A ProofSession owns a snapshot and disposable caches. An Attempt Overlay holds edits, open goals and a revision for one target. Authoring reuses the ProofState semantics of Reference 013, with step IDs stable within a branch lineage. Finishing normalizes root-reachable steps into a proof. Branch creation and cancellation order must preserve the artifact digest.

Prefer flat read-only buffers addressed by offsets for large snapshot indexes. Keep deltas and stack checkpoints private to each attempt. With a fixed snapshot, measure throughput, total proportional set size (PSS) and private memory for one and multiple attempts to establish whether pages remain shared across processes.

The statement_hash anchors the admitted public statement. A separate contract_digest binds versioned stable symbol identities, the typed conclusion, mandatory $f/$e contents in their original combined declaration order, and canonically ordered mandatory $d pairs. A proof_hash identifies the proof, and an environment_hash identifies active scope, imports and rules at the target. Record provenance separately. Specify cross-process vectors for canonical serialization. Process-local SymbolId serves internal computation.

When only a helper proof changes, recheck the helper and update dependency and approval records. Callers with an identical contract may reuse local logical results. Contract, scope or checker-rule changes invalidate dependent results and prefixes. Integration must propagate a newly forbidden dependency even if the contract is unchanged.

## 4. Five levels from edit to release

1. **L0** checks patch structure, step references, scope, labels, types and the statement anchor.
2. **L1** checks rules, substitutions, the RPN stack and holes. Initially regenerate the target’s linear RPN and resume at a valid checkpoint before the earliest differing token. One author step may expand at multiple locations, all of which must be covered. A hole may provisionally push its expected formula only when its type and goal formula are fully determined with no unresolved metavariables. Dependent checkpoints carry the hole identity and revision. Filling or changing it requires rechecking from the first affected occurrence. For unresolved metavariables, authoring may collect unification constraints while RPN checking stops at the hole. The prefix encoding distinguishes real steps from holes and includes hole identity, revision and expected formula. Key checkpoints on environment, prefix content, checker version and options. Return failing step, rule, expected and actual formulas, origin and error code. A valid prefix with holes remains open.
3. **L2** verifies a complete candidate using its full local environment and imported assertion contracts. Return a provisional result bound to the snapshot and attempt revision.
4. **L3** checks public exports, actual dependencies, reverse impact, coverage and forbidden dependencies. Commit atomically after integration succeeds and both base and attempt revisions match. Rollbacks, cancellations and late results cannot overwrite newer edits.
5. **L4** cold-rebuilds the full monolith, compares repeat-build digests, independently audits approved axiom frames and expected theorem exports, and runs mmverify and metamath-knife against the same bytes. Both must actually run and pass to produce a formal acceptance record. Proof Lab then evaluates task-level admission.

## 5. Local verification and release trust boundary

For a fixed target and input contracts, local and full modes should agree on the target proof. This requires version-matched contracts, visible references and an acyclic dependency graph after applying the edit.

Orient edges from caller to callee. Start from an acyclic snapshot and overlay outgoing-edge replacements from the current revision. Before emitting stubs, L2 checks each new edge B → A for identity or a path from A back to B in the effective graph. Return the cycle path on failure. If a reachability index is missing or stale, traverse the affected subgraph or defer the verdict. L3 rechecks the integrated graph before atomic commit to catch cycles introduced jointly by concurrent candidates.

Emit a stub only for each externally referenced assertion. Isolate its mandatory hypotheses, DV projected to mandatory variables and replacement $a in a scoped block. Preserve the target’s active environment, including proof-only floating hypotheses and DV. Allocate temporary labels via relocation and sort stubs by stable identity. A valid cache hit bypasses whole-library topology. Build or report missing contracts explicitly and account for cold-start costs.

Write development output in an isolated directory (proposed build/dev/*.dev.mm) marked DEV_STUBBED. Release takes output from a cold build. An independent auditor reconstructs each complete $a frame from the delivered bytes using Metamath token and scope semantics, checks an independently maintained approval manifest including syntax axioms, and checks expected $p identities and contracts. First-version acceptance covers self-contained monoliths and rejects includes, incomplete proofs, development markers and unapproved frames. Record policy, inputs and verifier versions with the artifact.

**Approved frame comparison.** Pin the released assertion label and literal constants, including typecodes, in the manifest. For each manifest and delivered frame, scan mandatory hypotheses in original declaration order, then the conclusion, reading tokens left to right. Number variables by first occurrence. Retain hypothesis kinds, order, typecodes and token positions. Ignore local hypothesis label spellings. Apply the same variable map to the conclusion and mandatory DV, sort the endpoints of each unordered pair and compare the full pair sets. Consistent variable renaming passes. Variable coalescing, changed typecodes, swapped distinguishable hypotheses or missing DV fail. Renaming an approved axiom label requires an explicit manifest change.

## 6. Optional deterministic compression and diagnostics

Stage 7a consumes one RPN proof at a time, checks stack arity and interns subproofs by label and ordered children. Count child-edge multiplicity only when creating a distinct node. Emit postorder with an explicit stack, saving and referencing repeated non-leaf subproofs with Z. Mandatory hypotheses occupy implicit slots. Order remaining labels by descending emitted frequency and ascending stable symbol key. Stage 7b uses standard one-based variable-length encoding and fixed-width wrapping. In COMPRESSED mode every proof uses `$= ( label_table ) encoded $.`. Short proofs may skip subtree interning and omit Z. Keep the parentheses even for an empty label table. Keep normal emission as the differential control and measure streaming, compressed size and peak memory of both verifiers.

**Compressed release gate.** The initial normal monolith retains mmverify and knife. Before enabling compressed releases, have mmverify execute the encoded stream directly. Z saves a reference to the immutable verified stack-top formula and a backreference pushes that result. Check saves on an empty stack, invalid references and malformed encodings. Compare against normal verification on nested sharing and measure peak memory, elapsed time and live formula sizes. Both verifiers must pass within pinned budgets. Timeout or memory exhaustion leaves acceptance incomplete. If budgets remain infeasible, separately review knife plus the official C verifier metamath, validating the pair on identical delivered bytes and negative fixtures before changing L4 policy.

Preserve the original compressed bytes on failure. For a localized theorem, restore its environment and replay normal RPN with step origins. If both paths fail, report the earliest attributable proof step. A compressed-only failure yields an encoding diagnostic. Without a theorem label, return an artifact-level diagnostic. Release may omit step maps. Measure the cost of localization indexes and replay inputs separately.

## 7. Delivery sequence and acceptance

1. **Baseline and release oracle.** Pin a real long downstream theorem, one helper, a candidate trace, hardware and tool versions. Capture the normal monolith digest, expected exports and dependencies, dual-verifier results, and positive and negative fixtures for independent axiom audit. Time loading, compilation, linking, emission and verification separately.
2. **Minimal Python slice.** Support replace_steps and fill_hole in one session for one target. Compare A, cold full builds, B, a resident environment rechecking the entire target slice, and C, B with only linear RPN prefix caching. Evaluate an incremental author-DAG to RPN-range index after measuring C. Exit when the hot path performs zero full builds, valid prefixes are reused, target verdicts agree with the control, and a clean final rebuild is reproducible.
3. **Scale and measure.** Add deduplication, parallelism, cancellation and budgets. Evaluate normal versus compressed release separately. Report p50/p95 time to first reliable diagnostic, distinct-candidate throughput, rechecked/edited steps, cache hits, peak memory and final dual-verification time. Account for model time separately. The proposed 1–5 ms, 5–10× compression and historical observation of about 40 seconds all require a pinned workload for measurement.
4. **Optional PyO3.** Select a hotspot from a profile of C. Cross the language boundary with a patch batch or theorem slice and reuse resident data. Compare Python and Rust on the same workload. Expand migration only after repeatable end-to-end gains and passing correctness and determinism checks.

### Initial regression cases

| Input or perturbation | Observable result |
|---|---|
| Repair one suffix step and open sessions with different same-name lemmas | Reuse the valid prefix, isolate signatures and match the full script statement |
| N4-style inactive scope and N6-style swapped floating inputs | Identify the inactive reference or first observable formula mismatch, rule and expected/actual inputs |
| Interleaved mandatory hypotheses, cross-module DV violation, proof-only variable | Restore declaration order. Both paths reject the invalid substitution and accept legitimate auxiliary variables |
| Break a helper proof while preserving its contract, then separately introduce a forbidden dependency | Reuse caller-local results. Full verification and dependency audit respectively reject the builds |
| Cancel an attempt, complete checks out of order, retain grounded and unresolved holes | Stale results cannot commit. Only grounded holes permit provisional stack checkpoints. Both block L2 |
| Consistently rename variables and local hypothesis labels, then separately change a typecode, remove a premise or mandatory DV, or strip the marker and inject a stub | The first case passes. Independent axiom audit rejects all others |
| Depth over 5000, shared subproofs, permuted symbol allocation and indices 20/21 | No recursion overflow, identical bytes for fixed inputs, T/UA for 20/21 |
| Given A → B, candidate B references A through its old contract | Before emitting stubs, L2 reports B → A → B and withholds provisional acceptance |
| Corrupt a backreference while normal replay succeeds | Classify an encoding failure and retain failing bytes |

## 8. Review and compatibility

Review the canonical contract representation, prerequisites for L2 equivalence, authority for approving axiom frames, and a replayable benchmark corpus. Preserve script and project verification entry points. Expose experiments explicitly and version initial formats. Each implementation PR describes inputs and outputs, invariants, sanity and adversarial tests, determinism and diagnostic evidence. Formal releases follow the existing tag and CI process. [Contributing](../CONTRIBUTING.md) · [Engineering standards](../AGENT.md) · [Release policy](../RELEASE.md)

## 9. Implementation acceptance record (2026-12-10)

The performance baselines are ProofScaffold `c3f3387` and Proof Lab `5c568f4`. Findings apply to the pinned inputs and cases below.

| Section 7 phase | Assessment and evidence |
| --- | --- |
| 1 · Baseline and release checks | Accepted. The 5,117-step `minimp-syllsimp` and helper `mp2b` have pinned inputs, export and axiom policies, a monolith digest, stage timings and both verifier outcomes. [Reproduction and results](../benchmarks/project030/README.md) |
| 2 · Minimal Python slice | Accepted. A cold build, B resident full-target recheck and C prefix reuse use fixed candidates. B/C hot checks run inside an existing session. A separate cold rebuild compares the committed artifact digest. [Benchmark](../benchmarks/project030/README.md) · [Cold rebuild tests](../tests/feature/test_workspace_integration.py) |
| 3 · Extensions and measurements | Measured on the pinned workloads. Tests cover all nine initial regression scenarios below. Results cover deduplication, parallelism, cancellation, budgets, feedback latency, throughput, rechecked steps, memory and normal/compressed releases. The 24-slot comparison covers 576 terminal replies. A separate experiment measures worker RSS peaks during editing and resumption. Median resume peaks on the two targets fell from 51.54/52.97 MiB with default storage to 40.17/40.53 MiB with compact storage. [Phase measurements and limits](https://github.com/epistemic-frontier/proof-lab/blob/9c8420d7402937b2692a22d4a52d8707cea02b2c/tasks/task_06_dining_cryptographers/reports/project030-window.md#worker-rss-peaks-during-editing-and-resumption) [Task 06 report](https://github.com/epistemic-frontier/proof-lab/blob/5c568f46d1324d7262e40655769c32c51e4dddb4/tasks/task_06_dining_cryptographers/reports/project030-window.md) |
| 4 · Optional PyO3 | Completed the differential trial of the first checkpoint-block prototype. Mixed-candidate round trips on the two Task 06 targets took 58.7× and 54.6× as long as Python (median of six paired ratios). All 576 terminal replies matched the archive. Final artifact and cold-rebuild digests matched in both modes and both verifiers passed. Retain the prototype for reproduction, keep Python in production and stop expanding the native migration. [Comparison and scope](https://github.com/epistemic-frontier/proof-lab/blob/196fe7b238b3f8ace4d99c78d4bc5cc66d0651ca/tasks/task_06_dining_cryptographers/reports/project030-window.md#python-and-pyo3-checkpoint-block-replay) |

Across 25 operand replacements, C replayed 714 steps before the edit and executed 19,139 from the edit through diagnosis. [Work accounting](../benchmarks/project030/README.md#work-before-and-after-the-first-changed-instruction)

### Initial regression evidence and gaps

| RFC input | Observable outcome and evidence |
| --- | --- |
| Suffix repair and same-name signatures | Prefix reuse and signature isolation across sessions. [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| N4 scope and N6 operand order | Reject invisible references and locate the first observable premise mismatch. [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| Interleaved hypotheses, DV and dummy variables | Separate fixtures cover interleaved frames, cross-unit DV and target stub replay. [test_compressed_emit](../tests/linker/test_compressed_emit.py) · [test_module_disjoint_contract](../tests/linker/test_module_disjoint_contract.py) · [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| Damaged helper or forbidden dependency | Transitive policy checks cover unchanged exports. One trace verifies the seed, damages the helper, then observes a zero-step caller cache hit and rejection by both full verifiers. [Combined regression](../tests/feature/test_workspace_integration.py) [test_dependency_workspace](../tests/feature/test_dependency_workspace.py) |
| Cancellation, stale results and both hole kinds | Cancelled or stale candidates cannot commit. Open holes cannot certify a closed proof. [test_candidate_queue](../tests/feature/test_candidate_queue.py) · [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| Frame renaming, tampering and extra axioms | The independent audit accepts consistent renaming and rejects changed or unapproved frames. [test_axiom_audit](../tests/feature/test_axiom_audit.py) |
| Deep proofs, sharing, stable order and 20/21 | Assertions cover a 6,000-deep chain, two symbol allocations, nested sharing and mixed-radix boundaries. [test_compressed_emit](../tests/linker/test_compressed_emit.py) |
| Candidate and concurrent commit cycles | Checks cycle witnesses and permits only one commit of concurrent opposite edges. [test_dependency_workspace](../tests/feature/test_dependency_workspace.py) |
| Corrupted compressed back-reference | Redirecting the second recall to the first valid slot triggers rejection by both verifiers. Normal single-theorem replay succeeds, the driver reports an encoding fault and the original failing bytes are retained. [Combined regression](../tests/feature/test_workspace_integration.py) [test_compressed_replay](../tests/driver/test_compressed_replay.py) · [test_mmverify](../tests/feature/test_mmverify.py) |

Source attribution depends on the entry point. Task 04 preserves Python locations for authored repairs. Replays from emitted bytes use theorem labels and RPN offsets. [Task 04 source repair](https://github.com/epistemic-frontier/proof-lab/blob/5c568f46d1324d7262e40655769c32c51e4dddb4/tasks/task_04_hats/reports/project030-source-repair.md)

### Closeout verification

The closeout revisions are ProofScaffold `2f500cc` and Proof Lab `4adf631`. Sections 4–6 specify the inputs, outputs and invariants of each checking stage. The matrix above maps sanity, adversarial, determinism and diagnostic cases to tests under the repository's completion criteria. The Python workflow passed acceptance on the pinned corpus. The optional PyO3 trial reached the performance stopping condition in section 7. [Repository definition of done](../references/003_roadmap-methodology_v2.md#8-definition-of-done-dod)

A fresh-directory `integrate` run used the pinned seed, independent policies and two archived Task 06 repairs. The delivered monolith was 993,150 bytes with SHA-256 `25254758059b41ea591dd6e2b7b122b02f22440c3ee74eb114e3113abe18eb7b`. The cold rebuild reproduced the digest. The audit matched 58 axiom frames and six export frames, and mmverify and knife both passed. The verification record matched the archive. [Machine-readable acceptance record](https://github.com/epistemic-frontier/proof-lab/blob/4adf631bc18a8f9a8b4ded700698f2acce2bafa4/artifacts/task_06/project030-middle/native-comparison.json)
