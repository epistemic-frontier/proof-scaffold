# Blind trial 1 · Does a discovered lemma transfer?

**The preregistered transfer test failed.** The planner and proof author
solved A. Their one lemma plus modus ponens gave zero plans on B. A separate
analysis found one plan when both earlier pilot rules were also available.
The distinction matters for deciding what to keep in a proof library.

## Disclosure record

| Published before | Commit | Evidence |
| --- | --- | --- |
| Opening A | [af804f7](https://github.com/epistemic-frontier/proof-scaffold/commit/af804f774a4b5436ba59aa164a2b70793e6069c0) | [Protocol](PROTOCOL.md) and [three salted commitments](commitment.json) |
| Opening B | [18469e8](https://github.com/epistemic-frontier/proof-scaffold/commit/18469e89fe4bee6e90f43af96817f79bbd86a5d9) | [A](A.json), [plan](planner.json), [author's term](proofs.json), [freeze](freeze.json) and [prediction code](../blind_trial.py) |
| Opening the answer key | [017c4ba](https://github.com/epistemic-frontier/proof-scaffold/commit/017c4ba6c5bc301c6b31aae79ada8031e4ac0b1c) | [B](B.json), [primary prediction](prediction.json) and [exploratory controls](diagnosis.json) |
| Final audit | This directory | [Setter's key](key.json), [result](reveal.json) and [audit code](../blind_audit.py) |

Three live agents ran in fresh contexts. The host assigned these roles.

| Role | Input | First submission |
| --- | --- | --- |
| `blind_setter` | Calculus and challenge constraints, including avoiding the previous chain and diamond | Three salted digests, with the openings held separately |
| `blind_planner` | A without its nonce, rule budget and tree format | One principal contract and a numbered tree |
| `blind_prover` | The ordered contract, calculus and term budget | One postfix word, stored under the planner's label |

Neither solver used tools or received feedback. B was evaluated by
deterministic search. The host could
access the shared filesystem, so the disclosure order relies on trusted
coordination. The commits record publication order. Replaying this directory
checks the submissions and evidence without launching agents.

## What the planner found

Write `P = p → q`. Problem A asks for `s → t` given
`(P → r) → (s → t)`, `P → p` and `p → (q → r)` in that order.
The planner proposed a single lemma `h1` on premises 2 and 3, then applied
premise 1. The author submitted `xyS@S@@`.

$$
\frac{(p\to q)\to p \qquad p\to(q\to r)}
     {(p\to q)\to r}\quad(h_1)
$$

From the second input, one application of the distribution axiom gives
`P → (p → r)`. A second gives `(P → p) → (P → r)`, to which the first
input applies. The full 98-rule search independently recovered this unique
plan. There is no claim of mathematical novelty.

| Available rules, always including modus ponens | A plans | B plans |
| --- | ---: | ---: |
| No helpers | 0 | 0 |
| Earlier pilot rules `syl` and `mpd` | 0 | 0 |
| Frozen `h1`, also the automatic choice | 1 | 0 |
| Full bounded catalog | 1 | 2 |

The two questions respectively have three and four indispensable premises.
The freeze and prediction files record a classical countermodel for every
deletion. Atoms absent from each list are false. These witnesses certify
necessity of premises. Counts of plans only apply to the protocol's bounded
search and single-use premise discipline.

## Exploratory finding · two cuts of one proof

Write `D = v → w`. B gives `D → x`, `v → (y → (w → z))`, `x → v` and
`v → y`. Its goal is `D → z`. Across all eight subsets of the three
available helpers, only the full set admits a plan.

1. Apply `syl` to premises 1 and 3 to get `D → v`.
2. Apply `mpd` to premises 4 and 2 to get `v → (w → z)`.
3. Apply `h1` to those two results to get `D → z`.

The other catalog plan moves one application of the distribution axiom
inside a different helper. Premises 4 and 2 now give `D → (v → z)`, and
`mpd` finishes the proof. This alternative survives deletion of `h1` from
the full catalog. Deleting either `syl` or `mpd` leaves zero plans there.

| Same two expanded derivations | Helper bodies | A | B | Total RPN labels |
| --- | ---: | ---: | ---: | ---: |
| Fully expanded | 0 | 65 | 143 | 208 |
| Share `h1` across A and B | 121 | 16 | 20 | 157 |
| Keep `h1` for A and add the alternative helper for B | 172 | 16 | 21 | 209 |

Both expanded databases match the independently elaborated reference
database byte for byte. Their two decompositions differ by 52 proof labels
across the pair, of which 51 come from the additional helper body. The
counts exclude declarations and pay for every used helper exactly once.
For A alone, introducing `h1` costs 71 labels versus 65 expanded. These
data measure reuse on one chosen pair. They establish no global optimum,
speedup or expected improvement on new problems.

## Replay

Use the [pinned verifier](../../../.github/actions/install-knife/action.yml)
and fresh output directories. Run from the repository root.

```sh
uv sync --locked --extra dev
. .venv/bin/activate
KNIFE="$(command -v metamath-knife)"
python -m benchmarks.project030.blind_audit --reveal \
  --knife "$KNIFE" --out build/blind-replay
diff -u benchmarks/project030/blind/reveal.json build/blind-replay/reveal.json
```

The audit regenerates and compares the freeze, prediction and diagnostic
files in that order before reading the key. It compiles the reference terms
separately. Both mmverify and metamath-knife check the inline and modular
proofs against the [axiom policy](../discovery/axioms.policy) and the caller
contracts derived from the opened questions. Inspect `primary/A`,
`alternative-1`, `alternative-2` and `reference-verification.json` for the
handoffs, artifact hashes and cold rebuild evidence.

For a partial replay, run `python -m benchmarks.project030.blind_trial` with
`freeze` or `predict` and the same two path flags. The [tests](../../../tests/feature/test_blind_trial.py)
also replay A without B or the key and the prediction without the key.
