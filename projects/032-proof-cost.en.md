# Project 032 · Choosing and refactoring proofs by cost

[中文](032-proof-cost.zh.md) · [Project 030](030-incremental-proof-checking.en.md) · [Project 031](031-program-verification-boundary.en.md)

2026-12-19 · Local prototype v0.3

An author needs to know which rule fits the proofs already available. A maintainer needs to know what will happen when other authors reuse a changed lemma. Both questions can use the same summary of how input proofs contribute to the output. The second question also needs a comparison of the actual databases.

[Lemma extraction in v0.2](032-lemma-extraction.en.md) adds a sixth command that can emit a separate verified candidate.

Run `skfd skill show proof-cost` to read the bundled authoring and review guide. `skfd skill install` also makes it available to `proofscaffold-prove`.

## 1. Two workflows

| When | Evidence the tool provides | Decision that remains with the author |
|---|---|---|
| Writing a proof | `rank` orders a family of derived rules before the target exists. `advise` returns checked normal RPN candidates for a declared target and an optional sketch. | Specify the admissible rules and whether height or work matters most. Check substitutions and actual scope. |
| Refactoring | `reuse` searches earlier proofs for a shorter one-call replacement. `diff` reports the changed proofs and every reachable caller in either version. | Protect historical controls, decide whether to take a new dependency and approve the final artifact through the existing verification path. |

The original five commands are read-only and emit JSON with schema `skfd.proof-cost.v1`. Use `--sha256` with an independently established digest to pin the input. The meter runs the bundled mmverify and consumes its ordered assertion frames and decoded steps. Inputs must be self-contained normal or compressed monoliths with `|-` logical assertions, `|-` essential premises and ordinary syntax types. Inclusions, development stubs and mixed essential typecodes are rejected.

## 2. An example small enough to check by hand

Save this temporary fixture under `build/cost.mm`.

```text
$c |- t $.
a $a |- t $.
${ u $e |- t $. bump $a |- t $. $}
${ v $e |- t $. w $e |- t $. pair $a |- t $. $}
${ h $e |- t $.
P $p |- t $= h a bump bump pair $.
Q $p |- t $= h bump a pair $.
T $p |- t $= h P $.
long $p |- t $= h a bump bump pair $.
$}
cold $p |- t $= a T $.
hot $p |- t $= a bump bump bump T $.
```

```sh
skfd proof-cost profile build/cost.mm P
skfd proof-cost rank build/cost.mm --rules P Q --heights 10
skfd proof-cost advise build/cost.mm T --rules P Q --heights 0
skfd proof-cost reuse build/cost.mm long
```

Here $H_P(x)=\max(4,x+1)$ and $H_Q(x)=\max(2,x+2)$. At zero, `advise` selects `h Q`. At ten, `rank` prefers `P`. A request to minimize fully expanded work uses `--objective work`. Use `--work` for the work of input proofs. Missing vectors default to zero. A sketch is a file of whitespace-separated normal RPN labels, with no delimiters. Each occurrence of a member of the family is eligible for replacement.

Make a second local copy called `build/edited.mm` changing just `T` from `h P` to `h Q`. Then run

```sh
skfd proof-cost diff build/cost.mm build/edited.mm --guard
skfd proof-cost diff build/cost.mm build/edited.mm --protect hot
```

The first command returns status 2 and a report. The local height drops from 4 to 2. The height of `cold` drops from 4 to 3, while `hot` grows from 5 to 6. The second command returns status 1 because a protected derivation depends on the edit. By contrast, `reuse` proposes `h P` for `long`, dropping three decoded steps with identical logical cost.

## 3. What the meter proves

Index slots by ordered `$e` occurrences, even when two formulas are identical. For independent nonnegative input heights $x_i$ and work $y_i$, the summary gives

$$
H(x)=\max\bigl(\{b\}\cup\{x_i+d_i\}\bigr),\qquad
W(y)=w+\sum_i m_i y_i .
$$

Omit absent branches (`null`). An ignored premise has $m_i=0$ and no distance. A premise returned unchanged has distance zero. A logical `$a` adds one node above its essential arguments. An axiom without essential arguments contributes a closed branch of height one. Syntax has zero logical cost. Derived rules substitute their summaries. Composition takes the maximum of the path sums and sums the products of multiplicities. Induction over a checked RPN stream gives both formulas. A recall copies the saved summary, so subsequent use counts its logical tree again. Reassociation and exchange cost exactly what their checked derivations require.

For every nonnegative input, $H_{\rm new}\le H_{\rm old}$ holds exactly when the zero-input inequality holds and each reachable new distance is bounded by the corresponding old distance, taking absence as $-\infty$. Necessity follows by setting all coordinates to zero, then raising one to $H_{\rm old}(0)+1$. Sufficiency follows branch by branch. The work test compares $w$ and each $m_i$ with the same witness construction. A reported vector is a formal counterexample in this input domain. An actual caller regression is separate evidence.

Decoded operations count labels, saves and recalls. A new helper is charged once in total database operations. File bytes include formatting. Expanded work, decoded operations, bytes, wall time and the number of alternative proofs needed to cover a workload answer different questions. This prototype makes no runtime or minimum-cover claim.

## 4. Using the results

- `RuleFamily(index, rules).rank(...)` in `skfd.proof.cost_advice` needs only the verified prefix. Use the proposed label within an existing builder. Check visibility, formulas and distinct-variable conditions through the builder or `apply_rule`. The family compares ordered contracts up to renaming.
- `advise` restricts calls to earlier derived rules and checks every complete candidate with `ProofSession`. For the unconstrained height and work objectives on a fixed normal tree, independent choices at each marked occurrence minimize the primary metric for the supplied input by induction, since both recurrences are monotone. Ties use the other metric locally, then retain the original rule if possible. Global secondary optimality, shared choices, new tree shapes and helper discovery are outside this claim.
- For arbitrary complete normal candidates use `assess(index, env, rpn)` on an empty `TheoremSlice.for_authoring`. The index reads every source proof for measurement. A blind benchmark must provide an isolated prefix and an explicit rule pool.
- By default `reuse` requires equal reachable axiom sets, equal multiplicities and both universal inequalities. It compares one call, including all mandatory labels, with the old decoded operation count. Among eligible earlier proofs it prefers smaller intrinsic work, then zero-input height. Restrict the search with `--rules`. Check actual encoded size after integration.
- `diff` freezes each old declaration kind, conclusion, ordered mandatory labels and formulas, and mandatory distinct-variable pairs. New `$p` helpers are allowed. New axioms and deletions fail. The report includes dependency changes and the union of the reverse dependency closures. `--guard` returns 2 for a height or work witness, a changed axiom set or premise multiplicity, or increased total operations. File size is reported separately. `--protect` rejects any touched protected derivation, including indirect effects. Use independently pinned inputs to freeze exact bytes.
- A change in the role of a theorem can invalidate an experimental control despite identical logical contracts. Downstream tasks own admissibility, benchmarks and protected labels. Keep forbidden-dependency checks in the integration policy. Stage accepted edits with `ProofWorkspace` on normal RPN. Require the existing release audit, cold rebuild and both independent verifiers. The compressed input path supports measurement and advice. Emitting edits into a compressed source remains the responsibility of its project.

## 5. Multiplicity from a chosen endpoint

```sh
skfd proof-cost trace build/cost.mm hot --labels P Q T
skfd proof-cost rank build/cost.mm --like P --objective multiplicity
skfd proof-cost advise build/cost.mm T --like P --objective multiplicity --nonincrease
skfd proof-cost diff build/cost.mm build/edited.mm --guard --nonincrease
```

A rule's `uses` counts each ordered essential input per invocation. To count uses of a proof body, seed the endpoint with one visit. Walk the local DAG backwards. Send the weight of a node times its rule's $m_i$ along each essential edge. Sum contributions for shared arguments, including saved references. Apply the resulting local counts in reverse declaration order. Trace checks that total primitive logical visits equal $W(0)$. A row's `via` lists immediate contributors. Parent and child work overlap.

`trace --single-reference` restricts the shortlist to repeated bodies with exactly one stored assertion call. `stored_calls` counts each logically reachable caller body once and counts each named step before DAG deduplication. A saved-result recall adds no named step. Use `--labels` separately to inspect any proof, including one with zero visits.

`--like` searches the available snapshot for matching ordered contracts, up to variable renaming and respecting distinct-variable pairs. For `advise` the pool ends before the target. Use `--rules` for an explicit allowlist. The multiplicity objective orders candidates by $E=\sum_i\max(0,m_i-1)$, peak coefficient, work and height. For each choice in the sketch, first substitute the actual premise vectors. The search is heuristic. A closed target has no external slots, so select the open rule identified by `trace` when optimizing duplication.

Use `--nonincrease` when a pointwise reduction in uses or a smaller axiom set is acceptable. The adviser tests the mixed sketch and every uniform choice against the original sketch, with that sketch as fallback. `reuse` applies the same comparisons and still requires a shorter proof. `diff --guard --nonincrease` checks all old assertions, requires no new axiom support or increase in total operations, and checks both universal inequalities. The strict list `uniform_risks` remains visible alongside `regressions`. The last example above still exits 2 because the height of `hot` rises. A decrease in $E$ alone also fails if any coefficient grows.

## 6. Next experiments

Test the adviser on unseen tasks under a fixed rule budget. Count accepted proofs, authoring time and total integrated operations including helpers. Compare local ranking with reuse and with a baseline without advice. Then investigate extraction of repeated subproofs with explicit cost for the first definition, every call and any logical transport. A useful first test is a pair of equally long critical branches where shortening either alone leaves the final height unchanged.
