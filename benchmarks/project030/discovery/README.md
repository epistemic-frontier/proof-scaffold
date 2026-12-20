# Can a proof search recover the missing lemmas?

The [runner](../lemma_discovery.py) receives the premises and conclusion of
`diamond` together with the implicational calculus. It builds a rule catalog
without consulting the goal. The original [team exercise](../../../examples/agent_team/)
is read only by the [regression test](../../../tests/feature/test_lemma_discovery.py)
after verification, to compare the recovered contracts. The exercise was known
to the designer. Both tasks are small, deliberately chosen examples.

## Reproduce

Install [the same metamath-knife revision as CI](../../../.github/actions/install-knife/action.yml)
and run from the repository root with a fresh output directory.

```sh
uv sync --locked --extra dev
. .venv/bin/activate
python -m benchmarks.project030.lemma_discovery \
  --knife "$(command -v metamath-knife)" --out build/lemma-discovery
diff -u benchmarks/project030/discovery/reference.json build/lemma-discovery/report.json
```

## Search space

Enumerate full binary application trees in postfix order. Each tree has one
input `x`, one input `y`, and at most *b* additional leaves in total from
`K` (`ax-1`) and `S` (`ax-2`). In `uv@`, `u` proves the argument and `v` the
implication required by `mp`. The catalog puts `x` before `y`. The planner tries
both input orders.

Infer the most general input and output types by unification with fresh
axiom variables and an occurs check. Drop clashes, projections and witnesses
with variables absent from the inputs. Rename variables by first occurrence
in the ordered inputs and keep the first witness for each distinct contract.
The planner enumerates ordered binary splits of one to four premises. Goal
atoms are rigid and each premise occurrence must be used exactly once. Rank
solutions by caller proof length, then expanded proof length, then caller
labels in lexicographic order.

| *b* | Trees examined | Distinct retained contracts | Plans for `diamond` |
| ---: | ---: | ---: | ---: |
| 0 | 1 | 1 | 0 |
| 1 | 13 | 11 | 0 |
| 2 | 133 | 98 | 1 |

## Recovery and reuse

For `diamond`, prove `p → s` from `p → q`, `p → r` and `q → (r → s)`.
The unique plan in this search first derives `p → (r → s)`, then `p → s`.
Its two contracts match the earlier exercise after relabeling.

| Witness | Inputs | Conclusion | Matched rule | Proof labels |
| --- | --- | --- | --- | ---: |
| `xyK@S@@` | `p → q`, `q → r` | `p → r` | `syl` | 40 |
| `xyS@@` | `p → q`, `p → (q → r)` | `p → r` | `mpd` | 26 |

Freeze only these two contracts and their proofs. For `relay`, prove `p → t`
from `p → q`, `q → r`, `p → s` and `r → (s → t)`. The two plans start with
`p → r` or `q → (s → t)`, converge on `p → (s → t)` and finish with the
second rule. Their caller proofs use 18 and 20 labels respectively. As a
control, removing either selected contract from the **full 98** leaves zero
plans for either goal. This dependence is confined to the specified grammar,
budget and premise discipline. It implies no general necessity or novelty.

For `diamond` alone the two helper bodies and the caller cost 66 + 13 = 79
labels, equal to the expansion. Across both tasks the selected proofs cost
66 + 13 + 18 = 97 labels versus 79 + 118 = 197 when expanded. This counts
uncompressed RPN proof labels for the same derivations. Declarations are
excluded. The comparison establishes neither a global minimum nor a speedup.

## Evidence

The [reference report](reference.json) records plan counts, intermediate
formulas, ablations, costs and digests. The runner checks the following
artifacts with both mmverify and metamath-knife and records cold rebuild hashes.

- `catalog.mm` proves all 98 retained rules as `$p` under the four declarations
  in [axioms.policy](axioms.policy).
- `inline.mm` proves both goals without helpers in scope.
- `seed.mm` contains the two proved helpers and expanded callers. The runner
  dispatches the pinned task through the existing handoff, supplies deterministic
  search results in reverse caller order, and verifies both `final/artifact.mm`
  and `alternative-1/artifact.mm` against [exports.policy](exports.policy).
  Only the two caller interfaces are frozen as exports.

This run measures bounded symbolic search. It launches no model workers.
The [live team example](../../../examples/agent_team/) exercises independent authors.
