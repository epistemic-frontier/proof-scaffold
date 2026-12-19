# Project 032 · Compiling dual witnesses

[中文](032-dual-witnesses.zh.md) · [Scope inference](032-quantifier-scopes.en.md)

The command below accepts a self-contained Metamath database. Both destinations must be new. Omitting them gives the verified report only.

```sh
skfd proof-cost dual db.mm --output smaller.mm --study independent.mm
```

The optional `--sha256` pins the input. The output is the whole database, with edits confined to proof bodies. The study is a separate appendix. Check it by appending it to the output. The supported set.mm snapshot is `4117c0ced28d4395f52d6f28021dbd4e7ee37e20`. The two families below have explicit backends. The compiler needs the corresponding syntax, variable declarations, inference rules and fresh study labels. It leaves other geometries alone.

## Choosing an adversary

For a guarded interval extension, the input order allows a new endpoint after the start is known. Fix a nondegenerate reference segment XY. Let Q(x,z) mean that Y belongs to the interval xz and that Yz is congruent to XY. In a Tarski geometry the ordinary order gives an extension for each legal start (`dtextend`). For a proposed uniform z, try X. If Q(X,z) holds, congruence forces z distinct from Y. Then z is itself legal and Q(z,z) would give Y in the singleton interval zz. The explicit disjunction is `dtreply`. Its two branches cover the entire domain. The forbidden prefix has a separate proof `dtdiag`. The diagnostic assumes the Tarski structure, so it cannot establish that structure's extension axiom.

For a joint affine call, scope analysis recovers the shared weights, checks both outer boxes and finds a strict support gap. The current arithmetic backend handles (B,−2), (−2,C), target (2,2), with real B,C below 3. The unit sum of the two coordinate equations gives 4. Regrouping by endpoint gives an upper bound of 1 (`dtsep`). The proof includes zero weights. No finite sample discharges a premise. Splitting the binders disables the argument. The backend also synthesizes a cheaper bound of 3 where suitable earlier estimates exist.

A nonempty family of local choices may have empty intersection. Calling this a fixed-point obstruction requires a separately identified action on the admissible fiber. Neither the command nor the returned proof asserts that arbitrary inference edges are invertible.

## Costs and scope of certification

The compiler reconstructs substitutions from ordered hypotheses. It matches existing parallel-postulate lemmas by their contracts. This version has fixed variable spellings for some interfaces and uses set.mm rule names. It can recognize the projection and exclusion after the project labels are changed. It also searches for reflexive equality steps in the extension proof and fixed-domain changes of bound variables. A syntactically identical DAG node justifies removing the redundant equality. Any edited proof must check with the original distinct-variable requirements.

The selector compares with the stored proof and a control made by applying the same encoder to the original DAG. It rejects any increase in uniform height or expanded work and any added axiom dependency. It verifies the edited database and the appended study with mmverify, then checks all callers. Only selected edits and the separate study are verified. Rejected alternatives in `trials` are estimates. Trial rows for direct calls can reflect an earlier selected edit. Final counts and transitive effects are in `impact`.

On the prior independently compressed benchmark, three bodies drop from 1,132 to 1,046 instructions. The fixed-domain simplification saves 80 and the two affine edits save 6. The 533-instruction tight proof is kept in the study. These savings do not include that study. No step of the independence proof calls a study theorem. Use a separate Metamath implementation to audit any release candidate.
