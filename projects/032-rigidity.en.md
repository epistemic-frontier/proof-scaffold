# Project 032 · When do finite observations separate witnesses?

[中文](032-rigidity.zh.md) · [Joint subsequences](032-synchrony.en.md)

Fix a witness space and the permitted observations. We seek joint injectivity of the readings. On finite tables `rigidity_tower.separate` solves the minimum hitting set problem on columns where each pair disagrees. A collision rules out the supplied columns only. The budget is 16 columns and 256 rows. Empty, unknown and unique have different meanings.

## Checked rule selection

`proof-cost scope` and `witness_scopes` match five typed frames including ordered hypotheses and exact distinct variable pairs up to uniform renaming. The following labels are results on the Riemann database at `c25bd0f`. These templates were developed on this example.

| Rule found | Given | Additional observation or inference |
| --- | --- | --- |
| `cvmliftmoi` | Cover, common projection, continuous lifts, connectedness and other premises | One common value suffices |
| `rmexsqeu` | Square covering, nonvanishing map, admissible marked root and domain assumptions | Unique lift |
| `rmext` | A specified maximizer with strict improvement at omissions | Surjectivity |
| `rmlineq` | Bijection and left inverse equation | Recover the inverse |
| `rmmax` | Normalized disk family, objective and other premises | Existence of an onto member with positive objective. Uniqueness of the pair remains unknown from this statement alone |

`rigidity-study` selects its equality diagrams by these roles. It separately verifies `rmriglifts` and `rmrigreturns`. The latter compares returns for the **same** maximizer. These sufficient rules are independent of the analytic experiment. After anonymizing all 49,890 proof frames the same neighborhood is found. Dropping any one of the 36 logical premises, 40 type hypotheses or 32 distinctness pairs blocks the corresponding match.

## Analytic model

Let $D$ be the unit disk. For holomorphic $F:\Omega\to D$, $G:D\to D$ with $F(0)=0$ and $GF=I$, let $H:\Omega\to D$ be a biholomorphism with $H(0)=0$ and $H(x)=M>0$. Schwarz's lemma applied to $G$ and $FH^{-1}$ gives $|x|\le m=|F(x)|\le M$. Equality at either end forces one disk map to be a rotation and determines its mate. One exact phase separates pairs, or zero further tests if pinned. Two adjacent Cayley readings suffice when the modulus is known.

For a real-centered disk $|z-a|<R$ compactly contained in $D$ and positive real $x$, take $H(z)=Rz/(R^2-a^2+az)$. At interior $m$, interpolate to $D$ with center $(1-t)a$ and radius $(1-t)R+t$. For the resulting chart $J$ find $q=\sup_\Omega |J|<c=J(x)/m<1$. Put zeros of multiplicity $d+1$ at $0,m$, the forward inputs mapped through $J/c$ and the return inputs. For the monic product $P$ of degree $N$, put $B=\prod_\alpha(1+|\Re\alpha|+|\Im\alpha|)$ counting multiplicities. Choose $\epsilon B=\min(1-c,c-q,c/N)/2$. Both $\psi(w)=cw$ and $\psi(w)=cw+\epsilon P(w)$ yield pairs $(\psi^{-1}J,J^{-1}\psi)$. Solving $cw=J(z)-\epsilon P(w)$ is a contraction on the closed disk. The pairs agree through order $d$ at all probes and differ elsewhere. Any positive tolerance at the maximum contains an interior fiber for a proper disk. Over $D$ the two endpoints coincide.

For equal exact phases and tolerance $\delta$, compare the pair on $H^{-1}(\overline D_r)$ and $\overline D_r$. Put $s=\max(0,1-\delta/M)$ and $t=(r+M)/(1+rM)$. Apply Schwarz–Pick to the phase-corrected quotient $FH^{-1}(z)/z$ at $M$. Forward diameter is at most $2r(1-s)(1+t)/(1-st)$. Divide by $1-r^2$ for the returns using the derivative bound along the segment. Cap both at $2r$. A failed bound gives `unknown`. These analytic arguments are external to Metamath. Approximate agreement never licenses an edit.

## Reproduce from the original monolith

```sh
DB=build/riemann.mm
skfd proof-cost rigidity-study "$DB" --output tests.mm
skfd proof-cost rigidity-study "$DB" --center 1/4 --radius 1/2 --point 1/4 --jets 2
mapfile -t edit < <(python -c 'import json; print(*sorted(set(json.load(open("evidence/core.json"))["order"])-{r["target"] for r in json.load(open("evidence/handoff/receipts.json"))}), sep="\n")')
for mode in guided all; do
    skfd proof-cost extract "$DB" --only "${edit[@]}" --endpoint rmfinal --rigidity-lemmas "$mode" --normal-lemmas rmgd --shrink-bytes --depth 12 --budget 400 --limit 8 --output "$mode.mm"
done
```

The first common consumer of four roles is `rmmaxbh`. Paths to the five roles plus immediate prerequisites leave 52 editable proofs. This join only locates search work. Test repeated syntax arguments for matching offsets on both sides of each internal edge. Price the abstractions even for a single caller. Require exact inlining to the old proof DAG, check premises, distinctness and axiom support, then reverify the whole database.

At 400 proposals and eight helpers, guided search saves 5,197 ordinary RPN steps including 2,208 at `rmstep`. Unrestricted search across 1,028 proofs saves 39,128 elsewhere. One ordinary multi-caller pass plus two unrestricted context passes saves 73,083. Inserting the guided pass second saves 78,280 in total with one extra pass. These are storage measurements on one proof.

### Equal four-pass budgets and the final union

Replacing the guided pass with one more unrestricted pass raises the total to 89,364. Both routes price 1,600 candidates and add 32 helpers. The unrestricted route independently finds the same 2,208-step saving at `rmstep`. Its declaration and rewritten caller match after renaming the helper. Keeping the other seven complete guided rewrites saves a further 2,989 unique steps. This union uses proposals from both runs. It saves 92,353 steps and leaves 603,744 reachable project steps. Only the two four-pass runs are budget matched.
