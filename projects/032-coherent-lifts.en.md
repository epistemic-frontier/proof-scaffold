# Joint witness coordinates and proof cost

The search starts from a verified rule with one hidden Boolean variable. It infers public involutions as in [the reversal study](032-witness-reversal.en.md). The supported public permutations must form a group with the identity. One job selects an entire family of witness maps. The optimizer prices the union of the requested proof graphs.

```sh
skfd proof-cost scope basis.mm
skfd proof-cost coherent-study basis.mm --source sylan9bb sylan9bbr 3bian12i --certificate --output coordinates.mm
skfd proof-cost coherent-study basis.mm --source sylan9bb sylan9bbr 3bian12i --mode action --output action.mm
skfd proof-cost coherent-study basis.mm --source sylan9bb sylan9bbr 3bian12i --also-prove '( ( ch <-> ( ta <-> ( ph <-> ( ch <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )' --output shared.mm
```

Each output is a fresh suffix for the original database. Use `--sha256` to pin the input. Scope discovery and the MCP tool `witness_scopes` expose `coherent_lifts` counts in the supported multi-generator fragment. Only the CLI does pricing, synthesis and proof checking.

## What is being solved

A public bit string is indexed in little-endian order. Each fiber is a two-bit membership mask for false and true. Write the witness map as $u\mapsto u\oplus c_g(x)$. Check fiber transport and every ordered identity $c_{gh}(x)=c_g(hx)\oplus c_h(x)$ on **all** assignments, including the empty-fiber region. The identity element is fixed. Every product between two nonidentity elements receives an unconditional Metamath theorem.

- `action` permits stabilizers that interchange the two witnesses.
- `admissible` additionally requires trivial action of stabilizers over nonempty fibers.
- `coordinates`, the default, requires this over every public point.

For a fixed orbit representative r, the value of $b(gr)=c_g(r)$ is well defined exactly when all stabilizer shifts vanish. The group law then gives $c_g(x)=b(gx)\oplus b(x)$. The output field `coordinates` fixes the zero at every orbit representative. The displayed `frame.invariant_bit` can use a different constant on each orbit to shorten the Boolean formula for $u\oplus b(x)$. The displayed formula is diagnostic. Its presentation length is outside the graph objective.

## Prices

Every job emits one application of the source rule per nonidentity action and one identity per nonidentity ordered pair. Add independent unconditional roots with repeated `--also-prove` arguments. The source uses two to four public variables and one private variable among `ph ps ch th ta`, two to four essential hypotheses and no distinct-variable conditions. The proof grammar assumes the corresponding set.mm propositional rules. It chooses a deterministic representative for each truth table and the first minimum-cardinality premise support in source order. It uses direct proofs, typed equivalence and guard templates, existing checked contracts, and a classical proof by cases. The polynomial and factored encodings provide controls.

For a normalized obligation used n times, an inline body costs B and a call costs C including all arguments. Its price for positive n is

\[
\min(nB,\ B+(n-r)C),
\]

where r is one for a required identity and zero for an auxiliary lemma. Costs for distinct normalized obligations add to the private cost of applying each source rule. Only bijective renamings preserving the ordered support, goal and role are merged. `--premise-cost N` adds N per incidence between an original premise and one reconstructed premise. `delta` always reports raw decoded RPN operations. `weighted.objective` includes the surcharge.

`--sharing inline` forbids helpers. `separate` optimizes one job at a time. `local-then-share` freezes those choices before merging. `dag` jointly minimizes all jobs. A branch bound uses the smaller of body and call prices for each outstanding occurrence. This lower bound holds when crossing a sharing threshold as well. Ties use lexicographic plan indices. A budget overrun raises an error. `--certificate` includes the finite tables. The verified baseline is constant, including any previously proved lemma. The command checks the concatenated database and remeasures every appended proof before writing.

## Regression experiment

With the set.mm snapshot `c05f5acd17e5d41a699627a4cd081f9df4c3e3a09f0647b52a29e0ed410b86ff` the additional identity in the example changes the best coordinate of `3bian12i` from `ps XOR ta` to `ps XOR ph`. The previous anchor needs 2,245 operations when frozen. The joint minimum is 2,055. An independent product sweep over 4,096 coordinate tuples reproduces both values. Without that additional target the global minimum is 1,961 in coordinates mode and 1,416 in action mode on the propositional slice. The latter exchanges witnesses over a legal fixed public point. These minima concern the specified graph, objective and finite proof grammar. There is no absolute shortest-proof claim. The command never edits a source proof or authorizes moving an assertion earlier in the database.
