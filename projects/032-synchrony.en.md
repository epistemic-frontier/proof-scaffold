# Project 032 · Keeping a map and its left inverse together

[中文](032-synchrony.zh.md) · [Equivariant reconstruction](032-equivariant.en.md)

We tested the [Riemann mapping proof](https://github.com/epistemic-frontier/riemann-mapping-theorem/tree/c3660362848399f1b4fc29416e9463430260ca0a). In its bounded-domain argument a witness consists of holomorphic maps $F:\Omega\to D$ and $G:D\to D$ with $F(0)=0$ and $G\circ F=I_\Omega$. The objective $|F(x)|$ forgets a relative phase.

## Checks specific to this example

1. If $G_nF_n=I$, simultaneous reindexing by any $N:\mathbb N\to\mathbb N$ preserves this equation. Taking two subsequences uses one selector $M\circ N$. Increasing indices and compact-uniform convergence still have to be proved for the analytic step.
2. On the unit disk take $F_n=G_n=(-1)^n I$. Independent even and odd limits compose to $-I$ although both have the correct modulus. Common selectors suffice. Different selectors can also work when the maps agree.
3. For the four rotations of the identity, the normalized crossed response is $u_i\bar u_j$. Modulo row and column functions the real part has separated rank two. Subtract the first row and first column and restore the corner. The residual matrix rank is a lower bound since each product contributes at most one. A rank factorization attains it. The alternating antipodal minor has value four. It tests additivity alone.
4. The repository also studies four disk observations $q_j(w)=|i^j-w|^2/(1-|w|^2)$. In coordinates $(s,u,v)=(1+|w|^2,2\Re w,2\Im w)/(1-|w|^2)$ they are $(s-u,s-v,s+u,s+v)$. The inverse is $(u+iv)/(s+1)$. The probe returns rational matrices or explicit pairs of different nonzero points for all 32 choices of observations and availability of the modulus. A point determines a normalized extremal map up to its phase convention by disk rigidity. Finite point values cannot identify general intermediate pairs. No such rigidity is assumed by the checker.

## Reproduce

Use the original repository replay to obtain `build/riemann.mm`. From that repository, with this checkout on the Python path, run

```sh
DB=build/riemann.mm
skfd proof-cost scope "$DB"
skfd proof-cost sync-study "$DB" --output diagrams.mm
mapfile -t pool < <(python -c 'import json; print(*sorted(json.load(open("evidence/core.json"))["order"]),sep="\n")')
skfd proof-cost extract "$DB" --endpoint rmfinal --only "${pool[@]}" --normal-lemmas rmwt --depth 12 --budget 400 --limit 8 --sync-lemmas focused --output local.mm
skfd proof-cost extract "$DB" --endpoint rmfinal --only "${pool[@]}" --normal-lemmas rmsquare --sync-lemmas factor --output factored.mm
```

Use fresh paths for each run. Restrict the editable set to normal proofs. Freeze the six handoff proofs by removing them from the editable set before repeated rounds. Compare to `--align-roots --minimum 2` with no synchrony switch. The first global pass saves 22,609 ordinary RPN steps. The focused pass saves 5,687, including 1,881 for two shared derivations in the joint subsequence argument. Reserving a quarter of the budget for focused patterns gives 22,589. These are alternatives on the same source.

## Search and acceptance

- The `synchrony` field in `proof-cost scope` and the read-only `witness_scopes` query uses a restricted token grammar. It requires a single selector in the same existential body with two different kinds of convergence. It also matches a two-premise rule by its entire typed frame. On the 966 reachable project statements there are 53 matching statements, eight joint selectors and one simultaneous transport rule, `rmbllmsub`. With two dependency steps we obtain 140 candidates. Labels and typed variable names may be changed consistently.
- `focused` limits search to this neighborhood. `combined` keeps a global search and admits up to a quarter of targeted patterns. `factor` searches the editable DAG for `eqtrid`, `coass`, `eqtrd` and `coeq2d` with coincident composition arguments and a restricted identity. Cut the six syntax inputs and the two logical inputs $TQ=F$ and $GF=I$. This pattern is specific to a set.mm derivation. Other proofs of the same equation may be missed.
- The factor CLI allows one caller because the context formula can be repeated within it. At the fifth-round candidate `rmpairup` costs 805 steps. The new caller costs 716 plus 41 for the lemma, saving 48 while adding 29 bytes to the CLI artifact. With `--shrink-bytes` that edit alone is rejected. Without the endpoint restriction `rmanstepl` shares the rule and saves 40 more steps outside the endpoint. All new lemmas must inline to the old DAG. The verifier checks frames, disjointness, premise multiplicity and axiom support.
- `sync-study` checks five separate ordinary proofs. Only the repeated reindexing theorem uses a discovered project rule. The other four use fixed set.mm schemas for composition, cancellation with an injectivity assumption, scalar comparison and the sign obstruction. These proofs are outside the compression totals. The analytic rigidity argument and the rank search are external to Metamath.

## A budget-matched control

After three general rounds and a fourth excluding the archived handoff proofs, we had saved 60,158 steps. On this common input, pricing 400 then 274 general proposals and allowing 8 then 9 new lemmas saved another 15,540. Pricing 273 focused proposals, one factor cut and 400 general proposals with the same total allowance of 17 saved 13,438. The focused route lost 2,102 steps. Its practical value is in finding additional local cuts after broad search. This comparison holds the number of priced candidates fixed. The number of full verifier passes, CPU time and the types of proposals can differ.
