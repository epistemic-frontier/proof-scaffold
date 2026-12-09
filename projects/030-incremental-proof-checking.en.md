# Project 030: Incremental Proof Checking and Independent Release Acceptance

> Status: Draft RFC, 2026-12-09. Review covers the workflow, contract boundary and initial experiment. Interfaces, performance targets and gates below are proposed.

[中文版](030-incremental-proof-checking.zh.md)

## 1. Decision and scope

Optimize the time from a candidate edit to the first reliable diagnostic. Python retains the existing ProofBuilder script entry point. A resident process checks one theorem in a fixed environment. Release rebuilds the full dependency closure with real proofs from pinned inputs for independent verification. ProofScaffold owns building, diagnostics and verifier integration. Proof Lab owns task admission, the interpretation of natural-language implications, the scope of finite evidence and archival. Each project supplies its foundation policy under the backend boundary in Project 029.

See [Terminology 000](../references/000-terminology.en.md), [Link Model v4](../references/002_link-model_v4.md), [roadmap and definition of done](../references/003_roadmap-methodology_v2.md), [Proof API 013](../references/013-proof-api-for-verification-construction-search-and-exchange.en.md), [Project 029](029-catalog-compiler-boundaries.en.md) and the [white paper](../WHITEPAPER.zh-CN.md).

## 2. Implementation baseline

Use the v0.0.13 full build as the control and record the exact candidate revision. Authoring Step already carries label, op, args and ref. Proof retains theorem-local active DV pairs. Sessions must scope signature indexes to snapshots and avoid Python object addresses in references across revisions. Linker Stage 2 records floating and essential hypotheses separately, and its proof references may include local hypotheses. Stage 3 supplies mandatory DV. Export across processes needs a richer contract. The emitter assembles the whole text with statement-level origins, and the bundled mmverify expands compressed proofs. These facts determine tests for cache isolation, contract export, step diagnostics and peak memory. [Authoring IR](../src/skfd/proof/ir.py) · [Stage 2](../src/skfd/linker/passes/stage2_contracts.py) · [Stage 3](../src/skfd/linker/passes/stage3_disjoint.py) · [Emitter](../src/skfd/linker/emit/emit_mm.py) · [mmverify](../src/skfd/verifier/mmverify.py)

## 3. Snapshots, attempts and contracts

Provisional terms follow. A Base Snapshot identifies immutable declarations, scopes, dependency indexes and configuration by content. A ProofSession owns a snapshot and disposable caches. An Attempt Overlay holds edits, open goals and a revision for one target. Authoring reuses the ProofState semantics of Reference 013, with step IDs stable within a branch lineage. Finishing normalizes root-reachable steps into a proof. Branch creation and cancellation order must preserve the artifact digest.

The statement_hash anchors the admitted public statement. A separate contract_digest binds versioned stable symbol identities, the typed conclusion, mandatory $f/$e contents in their original combined declaration order, and canonically ordered mandatory $d pairs. A proof_hash identifies the proof, and an environment_hash identifies active scope, imports and rules at the target. Record provenance separately. Specify cross-process vectors for canonical serialization. Process-local SymbolId serves internal computation.

When only a helper proof changes, recheck the helper and update dependency and approval records. Callers with an identical contract may reuse local logical results. Contract, scope or checker-rule changes invalidate dependent results and prefixes. Integration must propagate a newly forbidden dependency even if the contract is unchanged.

## 4. Five levels from edit to release

1. **L0** checks patch structure, step references, scope, labels, types and the statement anchor.
2. **L1** checks rules, substitutions, the RPN stack and holes. Invalidate along author-step dependency edges and resume emitted RPN at the last valid checkpoint before the edit. Key checkpoints on environment, prefix content, checker version and options. Return failing step, rule, expected and actual formulas, origin and error code. A valid prefix with holes remains open.
3. **L2** verifies a complete candidate using its full local environment and imported assertion contracts. Return a provisional result bound to the snapshot and attempt revision.
4. **L3** checks public exports, actual dependencies, reverse impact, coverage and forbidden dependencies. Commit atomically after integration succeeds and both base and attempt revisions match. Rollbacks, cancellations and late results cannot overwrite newer edits.
5. **L4** cold-rebuilds the full monolith, compares repeat-build digests, independently audits approved axiom frames and expected theorem exports, and runs mmverify and metamath-knife against the same bytes. Both must actually run and pass to produce a formal acceptance record. Proof Lab then evaluates task-level admission.

## 5. Local verification and release trust boundary

For a fixed target and input contracts, local and full modes should agree on the target proof. This requires version-matched contracts and reference visibility checks. Emit a stub only for each externally referenced assertion. Isolate its mandatory hypotheses, DV projected to mandatory variables and replacement $a in a scoped block. Preserve the target’s active environment, including proof-only floating hypotheses and DV. Allocate temporary labels via relocation and sort stubs by stable identity. A valid cache hit bypasses whole-library topology. Build or report missing contracts explicitly and account for cold-start costs.

Write development output in an isolated directory (proposed build/dev/*.dev.mm) marked DEV_STUBBED. Release takes output from a cold build. An independent auditor reconstructs each complete $a frame from the delivered bytes using Metamath token and scope semantics, checks an independently maintained approval manifest including syntax axioms, and checks expected $p identities and contracts. First-version acceptance covers self-contained monoliths and rejects includes, incomplete proofs, development markers and unapproved frames. Record policy, inputs and verifier versions with the artifact.

## 6. Optional deterministic compression and diagnostics

Stage 7a consumes one RPN proof at a time, checks stack arity and interns subproofs by label and ordered children. Count child-edge multiplicity only when creating a distinct node. Emit postorder with an explicit stack, saving and referencing repeated non-leaf subproofs with Z. Mandatory hypotheses occupy implicit slots. Order remaining labels by descending emitted frequency and ascending stable symbol key. Stage 7b uses standard one-based variable-length encoding and fixed-width wrapping. The encoding option determines the syntax for short proofs. Keep normal emission as the differential control and measure streaming, compressed size and peak memory of both verifiers.

Preserve the original compressed bytes on failure. For a localized theorem, restore its environment and replay normal RPN with step origins. If both paths fail, report the earliest attributable proof step. A compressed-only failure yields an encoding diagnostic. Without a theorem label, return an artifact-level diagnostic. Release may omit step maps. Measure the cost of localization indexes and replay inputs separately.

## 7. Delivery sequence and acceptance

1. **Baseline and release oracle.** Pin a real long downstream theorem, one helper, a candidate trace, hardware and tool versions. Capture the normal monolith digest, expected exports and dependencies, dual-verifier results, and positive and negative fixtures for independent axiom audit. Time loading, compilation, linking, emission and verification separately.
2. **Minimal Python slice.** Support replace_steps and fill_hole in one session for one target. Compare A, cold full builds, B, a resident environment rechecking the entire target slice, and C, B with prefix caching. Exit when the hot path performs zero full builds, valid prefixes are reused, target verdicts agree with the control, and a clean final rebuild is reproducible.
3. **Scale and measure.** Add deduplication, parallelism, cancellation and budgets. Evaluate normal versus compressed release separately. Report p50/p95 time to first reliable diagnostic, distinct-candidate throughput, rechecked/edited steps, cache hits, peak memory and final dual-verification time. Account for model time separately. The proposed 1–5 ms, 5–10× compression and historical observation of about 40 seconds all require a pinned workload for measurement.
4. **Optional PyO3.** Select a hotspot from a profile of C. Cross the language boundary with a patch batch or theorem slice and reuse resident data. Compare Python and Rust on the same workload. Expand migration only after repeatable end-to-end gains and passing correctness and determinism checks.

### Initial regression cases

| Input or perturbation | Observable result |
|---|---|
| Repair one suffix step and open sessions with different same-name lemmas | Reuse the valid prefix, isolate signatures and match the full script statement |
| N4-style inactive scope and N6-style swapped floating inputs | Identify the inactive reference or first observable formula mismatch, rule and expected/actual inputs |
| Interleaved mandatory hypotheses, cross-module DV violation, proof-only variable | Restore declaration order. Both paths reject the invalid substitution and accept legitimate auxiliary variables |
| Break a helper proof while preserving its contract, then separately introduce a forbidden dependency | Reuse caller-local results. Full verification and dependency audit respectively reject the builds |
| Cancel an attempt, complete checks out of order, retain a hole | Stale results cannot commit and an open goal cannot pass L2 |
| Keep an axiom label and conclusion but delete a premise or mandatory DV, or strip the marker and inject an extra stub | Independent axiom audit rejects both artifacts |
| Depth over 5000, shared subproofs, permuted symbol allocation and indices 20/21 | No recursion overflow, identical bytes for fixed inputs, T/UA for 20/21 |
| Corrupt a backreference while normal replay succeeds | Classify an encoding failure and retain failing bytes |

## 8. Review and compatibility

Review the canonical contract representation, prerequisites for L2 equivalence, authority for approving axiom frames, and a replayable benchmark corpus. Preserve script and project verification entry points. Expose experiments explicitly and version initial formats. Each implementation PR describes inputs and outputs, invariants, sanity and adversarial tests, determinism and diagnostic evidence. Formal releases follow the existing tag and CI process. [Contributing](../CONTRIBUTING.md) · [Engineering standards](../AGENT.md) · [Release policy](../RELEASE.md)
