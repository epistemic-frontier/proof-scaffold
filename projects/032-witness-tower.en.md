# Project 032 · Witness constraints in proof search

[中文](032-witness-tower.zh.md) · [Rule costs](032-proof-cost.en.md) · [Lemma extraction](032-lemma-extraction.en.md)

2026-12-19 · Research prototype

A closed route may preserve a conclusion while exchanging its witnesses. A search request can now specify how much of a witness two uses must share. The analysis also detects explicit conflicts and can route a failed lift to an eligible negative rule. The [input guide](../src/skfd/skills/proofscaffold-prove/references/witness.md) gives the schema and commands.

## Exact finite solver

At each level a connected multigraph supplies permutations, local permitted IDs and, after the first level, a projection to the previous layer. Verify that the projection commutes with every edge. Use a rooted spanning tree to transport a candidate by $U_v$. Pull back each local permission. Intersect those sets with the inverse image of the previously surviving IDs and with the fixed sets of $U_w^{-1}T_eU_v$ for all non-tree edges $e:v\to w$. These conditions characterize all coherent assignments because the root fixes the value at every vertex along the tree. Keep all surviving prefixes until every requested layer has been checked.

An optional affine layer solves ordered rows $m=sp+tq$ with $s+t=1$ and nonnegative weights over exact rationals. A variable row forces $t=(p-m)/(p-q)$. Constant rows allow all weights or none. A common pair exists exactly when all rows permit that pair. Try literal sharing first. Then test whether an entire starting displacement has changed by a positive scalar with the centre and endpoint fixed. One scalar must explain all axes in a frame. Carry the second homogeneous weight by that scalar and normalize. Two different forced interior ratios give a nonunit return multiplier. Boundary cases use direct equalities.

## Research snapshot

Run `skfd proof-cost witness examples/witness/ray.json`. A4 has the same endpoint and admits the inferred factor $1/2$ between the two frames. Its weights change from $(1/2,1/2)$ to $(2/3,1/3)$. The `turn` example retains an unoriented line and swaps the endpoints. In A10, `mid` retains the midpoint and half weights under reflection. In `block` two coordinates force different weights, with multiplier $1/400$ and gap $19/21$. The two positive controls in `repair` use endpoints outside the original disk.

The extraction comparison uses the balanced monolith with SHA-256 `d419060e5b0d8d17d3a5b62aa6dbccea268c0f71d95797ce843d8f43c64613c9`. Set minimum 2, depth 12, limit 1 and budget 200. On `ppmid1` and `ppmid2` the original search saves 119 operations. Ordered root alignment follows the common rule independently down each essential branch and opens differing arguments. This saves 133 operations. Using `--align-roots` alone produces the same bytes as `--witness examples/witness/mid.json`. The 14 extra operations come from alignment. The witness policy limits when the proposed sharing is eligible. The new suffix costs 31,310 operations and grows by 735 bytes. The original profiles, axiom support and ordered proof terms after expansion are preserved. None of the 40 patterns in the A4 pool qualifies for another saving.

## Scope

The caller supplies the mathematical interpretation, finite domain and binding to assertion labels. A sample does not justify a universal assertion. A negative requirement matches only the first failed level with a uniform, explicit cause across surviving parents. Empty permission sets and mixed causes cannot trigger it. Advising rules retains contract, visibility, substitution and distinct-variable checks. The unchanged sketch is a cost baseline and cannot win a guarded comparison if blocked. No witness policy is enabled by default.

Read the [unannotated scope experiment](032-quantifier-scopes.en.md) for automatic inference from the local definitions.
