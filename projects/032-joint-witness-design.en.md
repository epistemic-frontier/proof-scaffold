# Project 032 · Joint selection of witness coordinates and proof expressions

[中文](032-joint-witness-design.zh.md) · [Coordinate search](032-coherent-lifts.en.md)

A formula is chosen once per group element in a source rule. Use that exact representative in the transported hypotheses and in every product proof. The optimization searches across source rules together.

```sh
skfd proof-cost design-study "$DB" --source sylan9bb sylan9bbr 3bian12i \
    --cuts patterns --certificate --output joint.mm > joint.json
```

The output file is a fresh suffix. The database must contain the source proofs, the standard propositional syntax and the inference library needed by the compiler. The returned `delta` counts ordinary reverse Polish proof instructions in the suffix. The optional `--premise-cost N` adds an artificial cost per incidence of an original premise in a reconstructed support. The weighted result is `cost`. Every emitted proof is checked again against the input database. Use `--sha256` to fix the input. Each `--also-prove` takes a space-delimited unconditional tautology without the turnstile.

## What is actually optimized

1. Enumerate compatible Boolean lifts of the external action. Require an invariant coordinate on the ambient space by default. `--action` relaxes that restriction. Use `--pin SOURCE=ORDINAL` to hold a particular lift fixed in the ordered list. A pin is meaningful only with the same source contract and enumeration.
2. Enumerate the compact representative, its polynomial expansion and supported equivalent orders of two affine arguments or the two tests inside a guarded disjunction. Verify truth tables on all valuations. `--forms fixed` retains the prior representative.
3. For each substituted premise, test every subset of the at most four ordered inputs. Retain inclusion-minimal sufficient sets. `--supports first` retains the first in size and index order. Logical equivalence on all valuations preserves the set of sufficient supports. The proofs and prices for those supports can still change.
4. Fix the compiler body for each resulting obligation. `--cuts roots` can share complete obligations. The default `nested` can also name internal logical derivations with exactly matching instructions up to parameter and input-slot renaming. Pay the arguments and the essential hypotheses at every call. Use an already required identity as a donor where possible.
5. `--cuts patterns` additionally enumerates subsets of at most eight maximal unconditional patterns found in the surviving forest. Candidates have at least nine instructions. Each match must replay the longer body exactly under wff substitution. Within a policy, every matched site uses its cheapest available specialization, breaking ties in discovery order. The pattern definition is paid once. Specializations can themselves be extracted. Shorter bodies precede callers.

For a fragment demanded \(n\) times, with literal private cost \(D\), call price \(C\), and an indicator \(r\) for a required root, inlining pays \(nD\) and sends \(n\) copies to every child occurrence. Naming it pays \(D+(n-r)C\) and sends one. Repeated child occurrences retain their multiplicity. The solver forces a decision using lower and upper marginal costs where possible, otherwise it tries both. After each pattern policy is fixed, disjoint components can be minimized independently. Harmless leaves shared across components cost at most one call to inline. The final selection is also priced without component splitting.

Case proofs are indivisible. A candidate requiring a case body above `--case-limit` is skipped only with an incumbent at or below the bound. If the search cannot establish this condition or exceeds its budgets it raises an error. The finite optimum is conditional on the expression family, minimal supports, one compiler proof per obligation and the pattern policies. It does not cover arbitrary derivations, unused extra premises or arbitrary generalization. The certificate lists the menus after filtering. Ties count design and policy rows, not all possible proof texts.

## A reproducible distinction

For the three sources above, adding the following four roots from the earlier study gives the 40-goal control. With 36 goals and no extra roots the costs differ.

```sh
skfd proof-cost design-study "$DB" --source sylan9bb sylan9bbr 3bian12i \
    --also-prove '( ( ta <-> ( ps <-> ( ps <-> ( ta <-> ch ) ) ) ) <-> ch )' \
    --also-prove '( ( ps <-> ( ta <-> ( ps <-> ( ta <-> ch ) ) ) ) <-> ch )' \
    --also-prove '( ( ch <-> ( ta <-> ( ph <-> ( ch <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )' \
    --also-prove '( ( th <-> ( ta <-> ( ph <-> ( th <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )' \
    --cuts patterns --certificate --output study.mm > study.json
```

On the pinned slice of the set.mm PR 5535 study, the results were as follows.

| Admissible sharing | Fixed syntax | Alternative syntax |
| --- | ---: | ---: |
| Complete obligations | 2,267 | 2,241 |
| Nested derivations | 1,663 | 1,624 |
| With parameterized calls | 1,510 | 1,457 |

The charge covers nine transported rules, 27 ordered products and the four fixed identities, including the price of every new helper. Changing a lift or a term changes its product statements. Compare actual contracts before replacing an old proof. A separate control preserving all 403 prior statements reached 1,510 by unfolding and refactoring the old proofs. No base theorem was edited.

The `coherent_lifts` entries of `proof-cost scope` and MCP `witness_scopes` include `joint_design`. These are preflight counts per distinct move and semantic shift. The design report counts support ambiguity separately at each candidate syntax. Only `design-study` constructs and verifies the resulting graph.
