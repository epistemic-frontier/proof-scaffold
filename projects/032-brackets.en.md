# Project 032 · Switching bracket charts

[中文](032-brackets.zh.md)

The test case is [Jiamin Zhao’s Pascal bracket identity](https://github.com/metamath/set.mm/pull/5535) at `3f05d244305e87f93e87341e52b96d51a757f5d7`. The endpoint is a bracket equality. Deriving the collinearity of the intersections is a separate problem.

## Discovery

Run `skfd proof-cost scope DB` or use `witness_scopes` on the verified index. The optional `bracket_charts` field contains candidates. A candidate requires a target and two complementary guards with matching mandatory hypotheses. The fragment has one function on six slots and two left-associated products of four scalar triple products. It compares the entire multiset of point-dependent premises after each permutation. It rejects additional uninterpreted uses of the point map and mandatory distinct-variable conditions. It makes no claim about other bracket syntax.

In this example the system finds `pascalbrlem36`, `pascalbrlem30` and `pascalbr` without those names as inputs. The 720 permutations give 48 product symmetries, 24 side exchanges, 12 exchanges using only cyclic rewrites and four with the new pivot literally on the right. The search orders these by cyclic rewrites, moved indices and permutation. The first choice exchanges 3 and 4. For the original products
`[135][245][461][623] = [246][145][361][523]`
this gives `[145][235][361][624] = [236][135][461][524]`. A nonzero `[145]` opens the second chart. If both pivots vanish, each side contains a zero factor. Scalar closure is still needed. The tests distinguish proof branches and do not determine the six input vectors.

## Pricing transport

`skfd.proof.equalities.reverse_chain` takes the checked entries, a frame, a condition, the nodes of a forward path, its actual RPN edges and optional expanded premise weights. It tries cuts before reversing a suffix by `eqcomd` or by `sylib` with `eqcom`. It ranks candidates by expanded logical work, height and RPN length. Full verification remains mandatory.

A direct reuse of the second chart amplified recursive work by roughly 65 times. A single-use implication transfer and a different cut at `m3invactd` add two displayed steps while reducing that work to about 1/512 of the original PR. This is a model of fully expanded proofs, independent of storage or verification time.

The separate replay experiment supplied the problem-specific RPN compiler, the cofactor decomposition and the graph boundaries. The generic discovery command emits proposals only. Both candidate databases passed full native and Python verification. With all original contracts retained, the 85 original new proofs and their replacements including helpers went from 17,735 to 12,688 displayed steps. The reachable subset has 9,589 steps. Counts use `SHOW PROOF /LEMMON /RENUMBER /NO_REPEATED_STEPS`, excluding the relocated `psgnid`.
