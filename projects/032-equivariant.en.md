# Project 032 · Equivariant reconstruction across witness levels

[中文](032-equivariant.zh.md) · [Previous experiment](032-reynolds.en.md)

## Two checks

Let $F$ measure a witness and $P$ project its observation to the fixed space. Seek an equivariant retraction $R$ onto fixed witnesses. Check $FR=PF$, $R(gw)=gR(w)$, and the identity on fixed witnesses. These imply $R^2=R$. For the maps $\pi_i$ that forget the last choice, also check $\pi_i R_i=R_{i-1}\pi_i$. Every continuation of one prefix must induce the same reconstructed prefix.

`skfd.proof.tower_lift.reconstruct` takes parent indices, projected observations and permutation generators. Parents precede children. It checks at most 512 vertices and 32 generators. On the orbit forest let $C(q)$ contain the fixed vertices at the same level with the same observation. A singleton orbit must retain itself. Compute upwards

$$
L(q)=C(q)\cap\bigcap_{r\text{ child of }q}\pi(L(r)).
$$

Nonempty sets at every root are necessary and sufficient. The commuting squares give necessity. After choosing a surviving root image, choose a compatible image independently at each child. This works because each child orbit has just one parent. The rejection record identifies the child that removed each candidate. Multiple parents would require consistency across the choices. A test compares the solver with exhaustive assignments on 1,024 small two-level forests.

## Local cases

- A4 uses equal-length extensions past the origin from opposite nonzero starts. The solver recovers $f(x)=-x$, an involution. Moving both the start slots and the output coordinates fixes its response table. A constant output fails. `eliftturn` derives return to the initial point given a Tarski geometry and two valid extensions. Keep this use of the model out of its construction.
- A10 has $F=(sB+ta,sa+tC)$ on two perpendicular rays, with $s+t=1$ and nonnegative weights. Exchange the endpoints and weights together. Trying both product matchings on eight rational corners yields $D=sB+tC$ and $R=(D,D,1/2,1/2)$. Both sides are separately affine in $B,C,s$, so the identities extend throughout the chart. Convexity keeps the new endpoints inside the open disk. The correction $D-(B+C)/2=(s-t)(B-C)/2$ is invariant.
- Distinct endpoints give distinct values at the two extreme weights. Allowing an unequal reconstructed pair cannot fix the prefix. In shifted coordinates, $sA=tB=M$ and $uA=vB=N$ imply $M=uM+vM=sN+tN=N$ when the two weight pairs sum to one. `eliftunique` proves this without division.
- Elimination tracks the row operations. Inconsistency gives $yA=0,yb>0$. Summing the two-point difference over the swap gives the four signs $+,-,-,+$, with zero row and column sums. This kills every sum of an endpoint function and a weight function. For nodes 2 and 11/5 the orbit sum is 2/5 and the mean is 1/5. `eliftgrid` rules out that concrete additive table over the complex numbers. `eliftcomm`, `eliftprefix`, `eliftmixed` and `eliftpair` supply conditional algebraic identities.
- A blocked reconstruction alone does not refute a target. The origin is attainable on the same chart. For the actual target (2,2), the two rows use one pair of weights and would force $4=s(B-2)+t(C-2)\le 1$.

## Commands

```sh
skfd proof-cost scope input.mm
skfd proof-cost dual input.mm --lift-rules --output rules.mm --study combined.mm
skfd proof-cost extract rules.mm --lift-lemmas --depth 12 --limit 8 --budget 400 --output pass1.mm
skfd proof-cost extract pass1.mm --lift-lemmas --depth 12 --limit 8 --budget 400 --output pass2.mm
skfd proof-cost lift-study rules.mm --output diagram.mm
```

The read-only `witness_scopes` query also returns `analysis.reconstruction`. The alternate `dual --lift-rules` pass matches verified derivations, moving an isolated single-theorem block only if its prerequisites are visible. It checks same-encoder savings, exact inlining, unchanged profiles and axiom sets, and runs mmverify. `--lift-lemmas` extends scope and orbit mining with root alignment and a pool of up to 192 local proofs within three dependency steps of the recovered cases and exclusion rules.

The two study outputs share three labels. Verify each in a separate run. The finite algorithm, chart recognition, interpolation and domain arguments are external to the seven Metamath results. The numeric specialization requires exactly the corresponding two nodes. An unsupported case is inconclusive.

On the preceding compact local output, the stored operation counts were 31,213, 31,181, 31,067 and 31,062. A third extraction saved nothing. The final suffix grew by 1,726 bytes. Use the rule pass alone if both metrics matter. Giving the old extractor the same 65 local proofs and `--align-roots --minimum 2` also saved 114 operations in the first extraction. The experiment demonstrates automatic selection of this search region. It gives no evidence of better extraction on the same pool.
