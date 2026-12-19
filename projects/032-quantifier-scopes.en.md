# Project 032 · Inferring witness sharing from quantifier scopes

[中文](032-quantifier-scopes.zh.md) · [Declared towers](032-witness-tower.en.md)

19 December 2026. Research question and direction by Mingli Yuan. Implementation, derivation and verification assistance by OpenAI Codex.

```sh
skfd proof-cost scope "$DB"
skfd proof-cost extract "$DB" --infer-scopes --depth 12 --limit 1
```

The first command checks a self-contained database with mmverify. The read-only index tool `witness_scopes` takes no arguments. The extraction command chooses separate caller pools before mining fragments. Its CLI minimum defaults to two. Supplying `--only` or `--witness` in this mode is an error. Add `--output new.mm` for a new artifact. A zero gain is a valid result.

## What the reader assumes

The interpreter recognizes complete local definitions of an open disk, an interval using normalized nonnegative real coefficients, and, where required, the squared metric. It checks all essential hypotheses against the supported grammar. It has no assertion-name table. Point variables are addressed by prefix slot. Weight slots are local to a particular definition expansion and real binder block. A split definition may repeat the same two spellings in different conjuncts. Actual arguments are resolved before the fresh real slots are allocated.

Only three kinds of closed queries are evaluated. They are ground membership, guarded segment extension and an existential pair with unary filters and one binary link. A leading negation marks the polarity of an existential search. Removing it leaves the search for a witness unchanged. Unsupported cases have no authority to prune unrelated proofs. The interpreter does not assign a group to arbitrary inference arrows.

The source of points is the set of literal pairs in the interpreted queries, pooled within one radius. Extension probes also take one round of pairwise midpoints. Endpoint joins sample an exact rational grid with denominator `--mesh` (1 to 100, default 100). If the product of the bounding grid sizes exceeds 50,000, the join uses its integer subgrid. The recorded join denominator is the actual one. Failure on a sample alone gives `unknown`. A uniform negative result requires an exact separating linear functional on outer bounds.

## Findings

* For segment extension, a positive length requires the endpoint to lie on the opposite open ray. Two starts on the same ray admit the same endpoint. Replacing the start displacement by a positive multiple λ sends (s,t) to (s,λt)/(s+λt). Four nontrivial pairs in the 13-point probe required this change. Eight pairs of opposite starts and sixteen transverse pairs rule out a uniform endpoint. The remaining 330 pairs in the comparison have zero length. The grid covered 68 out of 240 input triples. The 172 misses have no negative meaning.
* Two closed membership goals admit the same midpoint and weights (1/2,1/2). Comparing this option across different expansions is a search decision. The actual quantifiers only force sharing within each expansion. Both the midpoint callers and the pair of extension theorems were considered. Only the midpoint merge yielded savings.
* In the negative existential, three interval uses induce three distinct pairs of real slots. The two unary filters force A=(a,−2) and B=(−2,b) with a,b at least 2 and less than 3. The binary link requires (2,2) as a convex combination. The solver finds the normal (1,1). The endpoint upper bounds are both 1, and the target value is 4. Any single deletion restores a witness. All 576 sampled endpoint pairs satisfy both coordinates separately, with 529 nonunit returns and 47 boundary conflicts when enforced jointly. The earlier lemma `ppsepno` is matched to the two remaining coordinates. Its four premises and disjoint-variable checks remain obligations.

On the parallel-postulate snapshot `ce0b6a6`, the two 487-operation proofs became two 32-operation calls to a 231-operation helper. This saves 679 operations and 2,219 bytes. On the separate balanced baseline the saving is 133 operations with a 735-byte increase. Anonymous labels give the same operation saving. A supervised structural alignment control recovers the same output. The new benefit is finding the targets automatically.

Scope changes in the controls are analytical queries only. The mechanisms above suggest search and reuse. Every proof edit must still pass the original verifier and exact inlining checks. No change to the trusted axioms is made.
