# Project 032 · Extracting lemmas from repeated derivations

[中文](032-lemma-extraction.zh.md) · [Cost profiles](032-proof-cost.en.md)

2026-12-19 · Prototype v0.3

Given a checked Metamath monolith, find repeated derivations, infer interfaces, synthesize ordinary `$p` declarations and evaluate the complete cost of replacing each occurrence with a call. The original proof terms are the specification. Unfolding only the newly introduced helpers must restore every edited term exactly.

## Try it

Run `skfd skill show extract` for a pinned example with four editable targets and one control. Install the same guide with `skfd skill install` for Codex or `skfd skill install --host claude` for Claude Code.

```sh
skfd proof-cost extract build/source.mm --depth 4 --budget 200 --minimum 3 --limit 5 \
  --shrink-bytes --knife "$METAMATH_KNIFE" --output build/proposal.mm > build/extraction.json
skfd proof-cost diff build/source.mm build/proposal.mm --guard
```

Omit `--output` to inspect a plan. Output is exclusively created and an existing path is never overwritten. A search with no eligible gain returns the original bytes and an empty `helpers` array. Supply `--sha256` to check the input against a known digest. `--only t1 t2 ...` restricts the editable proofs. `--protect z ...` excludes the listed proofs and their transitive prerequisites from editing. A protected control may depend on an edited proof even if the control text itself would remain untouched.

The Python entry point `skfd.proof.extract.extract(data, ...)` returns `Extraction(data, report)`. The JSON schema is `skfd.extract.v1`. The bundled mmverify checks the entire source and any changed output. With `--knife` the external verifier must also accept the candidate before the output file is opened. Use the project's ordinary audit, dependency policy, cold rebuild and verification records before release.

## How the interface is inferred

1. Decode a verified proof into a DAG of label applications with ordered children. Saved references share nodes. Restrict the search to logical `|-` applications. A fragment cuts one or more logical edges and leaves those children as potential essential premises.
2. Group equal logical shapes across different proof labels. A horizontal cut keeps up to a chosen number of levels. A second search retains two successive rules on a single edge while leaving siblings open. The ranking heuristic is occurrence count times the number of internal logical applications beyond the first.
3. Align the syntax arguments at each position across the entire group. Keep a common syntax constructor and recurse. When constructors differ or a floating hypothesis is reached, introduce a typed parameter. Reuse a parameter precisely when its entire column of argument proofs agrees. Derive the formula at every cut by substitution. Reject inconsistent internal matches. Propagate distinct-variable requirements through the actual substitutions.
4. Form a new local scope before the first enclosing top-level block of use. Use available global floating hypotheses in declaration order or supply fresh scoped variables. Every required assertion must already be visible. Reject identities, proof-only parameters and existing statement families. Duplicate filtering ignores premise order and variable names, coarsens variables missing from the conclusion to their type and ignores distinct-variable differences. This conservative rule can discard legitimate opportunities. Newness is relative to this syntactic filter on the supplied database.
5. Rebuild each caller once for a proposed helper. A selected ancestor can absorb inner matches. The encoder only sees the resulting term. A caller contributes only when it shrinks in decoded operations against **both** the source and an unchanged term encoded by the same writer. Reserve whole callers greedily, remove overlaps and reprice the remaining proposals. A helper must still benefit at least `--minimum` distinct proofs and pay for its own definition.

## Cost and proof identity

For a candidate with original caller costs $o_i$, re-encoding controls $r_i$, rewritten costs $c_i$ and definition cost $D$, the conservative gain is

$$
G=\sum_i(\min(o_i,r_i)-c_i)-D .
$$

The helper proof and all new arguments and calls are counted. The default requires $G>0$. With `--shrink-bytes` every edited body must also shrink relative to its actual source and their total savings must exceed the entire inserted declaration, including its scope, premises and variable conditions. The report gives the re-encoding control for bytes separately. Whitespace and label-table layout can affect byte counts. No new permutation, reassociation or other transport is introduced. A transport in the original proof must be restored by unfolding.

The checker re-reads the emitted candidate. It rejects new axioms, removed assertions, changed old contracts, unplanned edits and changes to old logical profiles or reachable axiom sets. At each new call, it substitutes the actual arguments into the helper proof and interns the resulting ordered labelled terms in the same table as the original proof. Equality of roots in this table is exact, including hypothesis labels. Save positions, sharing and formatting may differ. Every old caller therefore retains the same fully expanded logical height and work for every input. Extraction targets stored proof size. Runtime is measured separately.

## Bounds of this search

This first implementation processes self-contained, single-turnstile databases supported by the cost meter. It skips proof bodies containing comments, contexts after a global essential premise, missing insertion points and nonuniform interfaces. The search uses depths 2–12, fragments of up to 32 logical occurrences, syntax recursion up to 64 levels, and a 2,048-visit template budget. The encoder skips a caller if rendering its own RPN would exceed 32,768 label visits. These limits apply locally, including to compressed inputs. The pattern budget limits pricing after grouping. Large inputs still require memory for the index and DAGs.

Only one new helper family may rewrite a given caller in this pass. Helpers are independent of one another and can be used many times in the same proof. A newly found proof term is a candidate library abstraction. Its conceptual value, name, exposition and usefulness on future problems remain separate review questions. No global optimum, equivalence modulo algebraic laws, new mathematical result or wall-time improvement is inferred.

## Prioritizing copied inputs

`--endpoint END` restricts the editable pool to proofs used in the logical unfolding of END. Each has weight equal to its expanded call count. Without this option each permitted caller has weight one. The equivalent Python options are `root`, `priority` and `max_premise_uses`.

The default `--priority operations` retains the storage ranking. With `--priority multiplicity`, use weighted visits to order groups before the budget cutoff. Compute each proposed helper's ordered profile. Recount live calls after the rewrite, including enclosing matches that consume inner ones. Among profitable plans prefer the largest `repeated_inputs` value, then net operations and bytes saved. Recompute scores after removing overlapping callers.

$$
R=\text{expanded_calls}\cdot\sum_i\max(0,m_i-1).
$$

This identifies repeated inputs worth investigating. Exact inlining preserves every old multiplicity. Use `--max-premise-uses 1` to admit only helpers that use each essential input at most once. This bound is independent of ranking. A separate change of proof, followed by [rule selection and comparison](032-proof-cost.en.md), is needed to reduce logical work.
