# Project 032 · Searching the invariant dual

[中文](032-reynolds.zh.md) · [Quantifier scopes](032-quantifier-scopes.en.md) · [Dual compilation](032-dual-witnesses.en.md)

## Running the experiment

Use a verified monolith and fresh output paths. Omit the output options for a report alone.

```sh
skfd proof-cost scope db.mm
skfd proof-cost dual db.mm --output smaller.mm --study study.mm
skfd proof-cost extract smaller.mm --orbit-lemmas --depth 12 --limit 5 --budget 400 --output result.mm
```

Both the scope reader and the read-only `witness_scopes` tool expose `analysis.symmetry`. Each group element lists the signed one-based input index for each output coordinate. Endpoint permutations are zero-based. The dual compiler reports `orbits`, `optimal_margins`, `trials` and the impact on downstream callers. Rule generation uses supported formula templates and set.mm labels. Study proofs are checked and priced separately.

## Why the search is complete on a supported hull

A finite group G acts linearly by ρ on coordinates and by the inverse transpose on functionals. This preserves evaluation under simultaneous transport. Let K be an invariant convex outer bound, and let t be fixed. If n·(t−x)≥δ>0 for every x in K, apply this to g⁻¹x and average over g. The resulting invariant functional retains the same lower bound. The primal average P satisfies P(K)=K∩Fix(G). The latter equality can fail for a nonconvex witness set. Failure to separate an outer bound leaves the original question open.

The implementation checks signed permutation closure, a fixed target and vertex stability. Orthogonality makes the dual action identical in coordinates. We average coordinate vectors and retain one nonzero direction per distinct support. Exact Fourier–Motzkin elimination solves the inequalities with gap at least 1 in this basis. A primitive integer normal is checked on every original vertex. Limits are 1–4 coordinates, up to 16 group elements and up to 8 distinct vertices. The join also checks the simultaneous permutation of endpoint constraints.

Let q=t−δn/‖n‖². If this foot of the supporting hyperplane is the orbit average of a vertex, it belongs to K. Every unit vector u then satisfies

    min_{x∈K} u·(t−x) ≤ u·(t−q) ≤ ‖t−q‖ = δ/‖n‖.

Thus this direction is optimal among all normals. The report gives the closest point and the squared distance. A null result means this sufficient test did not certify a nearest point.

## Two tests

For guarded A4 fix Y=0 and X=(−2,−2) in the radius-three disk. The reference value is 9. Starts X and −X force endpoints −X and X respectively. The order-four stabilizer of the unordered pair acts on the input slots and output coordinates together. The average in a single output space is the centre and fails the distance condition. The pair stays fixed in the lifted action. Its four-dimensional dual has fixed line spanned by (1,1,−1,−1), with value 8 on the forced pair and 0 on every constant response (z,z). The distance to the diagonal is 4.

`gapair` uses uniqueness along the reversed ray to separate two distinct starts at the same nonzero radius. Write Q(a,z) for Y between a and z with D(Y,z)=D(X,Y). Under the stated Tarski geometry hypotheses with X≠Y, `gapick` chooses v with Q(X,v) before seeing z and excludes all z with Q(X,z) and Q(v,z). These checks rely on the model theorem. They are kept outside the proof establishing A4 for that model.

For A10 the two coordinates share nonnegative s,t with s+t=1. Swap the coordinates, endpoint roles, B and C, and the weights together. The order-two group fixes (2,2). Closed outer bounds for the ends (B,−2) and (−2,C) allow 2≤B,C≤3. The projected hull runs from (0,0) to (1/2,1/2). The invariant normal (1,1) gives 4=s(B−2)+t(C−2)≤1. The largest unit gap on this hull is 3/√2. The actual disk may give a tighter bound. Splitting the weight binders invalidates the certificate.

`gaavg` adds the two exchanged inequalities. `gaavgstrict` scales the strict gap at a fixed target by the same factor. `dtsep` proves the concrete shared-weight exclusion. These are checked Metamath derivations. The arbitrary finite-group argument and the optimality test are mathematical reasoning and exact computation.

## Proof selection

Orbit extraction implies scope inference. It inspects dependencies up to three steps away from detected roots and the dependency cone of matched exclusions. Formula tests select shared weights, exchanged estimates and coordinate projections. With a minimum of two the extractor also accepts two sites in a single caller related by the exact 1st/2nd DAG involution. Candidates still require ordered inlining, cost checks and verification of the entire result.

The prior compact study has 31,224 operations. Choosing a fixed-domain rule and proving the type needed for the swapped summand directly in the complex numbers gives 31,217. Two new lemmas cost 7 and 27 operations and save 10 and 28 at their calls. This gives 31,213 operations and adds 230 bytes overall. Use `--shrink-bytes` to keep the rule-only result in this case. Scope inference alone on the intermediate file saves zero. Anonymizing the project labels preserves the operation counts. A separate study derived from a pinned main input saves 710 operations, including 665 from re-encoding the original graphs. Controlled savings are 45. These counts exclude the seed and the independent study. A broader search could also find these rewrites.
