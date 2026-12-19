# Compare witness choices before sharing a proof

Use a tower only when you know which witness must agree across paths. Write the permitted observations and bindings as data, pinned to the exact verified monolith. The data guide search. A digest authenticates neither the geometric interpretation nor a proof of a general statement.

## Run a probe

```sh
skfd proof-cost witness tower.json
skfd proof-cost extract "$DB" --witness tower.json --minimum 2 --depth 12 --limit 1
skfd proof-cost rank "$DB" --like "$RULE" --witness tower.json --objective multiplicity
skfd proof-cost advise "$DB" "$TARGET" --like "$RULE" --witness tower.json --nonincrease
skfd proof-cost reuse "$DB" "$TARGET" --witness tower.json
```

The first command only solves the supplied diagram. Check `snapshot_checked`. The other commands verify the database, require its exact SHA-256 and check label membership. The read-only `witness` query on a pinned index accepts JSON text in `spec`, limited to 16,384 characters. It checks the digest and names. It never opens client paths or modifies proofs.

## Specify a model

Here is a complete A4 probe. The digest names one research snapshot. Replace its digest, assertion names and model together when changing inputs.

```json
{
  "schema": "skfd.witness.v1",
  "sha256": "d419060e5b0d8d17d3a5b62aa6dbccea268c0f71d95797ce843d8f43c64613c9",
  "vertices": ["X", "X/2"],
  "edges": [[0,1]],
  "layers": [
    {"name":"point","values":["V"],"allowed":[[0],[0]],"maps":[[0]]},
    {"name":"carried","literal":"weights",
     "frames":[[[[-2,0,2],[-2,0,2]],[[-1,0,2],[-1,0,2]]]]}
  ],
  "extract":{"callers":["pprsegment","ppma4safe"],"through":"carried"},
  "rules":{"pprsegment":"point","ppma4safe":"carried"}
}
```

- Number vertices and local values from zero. Specify a connected graph. Parallel edges and loops are allowed. A finite layer gives all local values in a common numbering, a list of allowed IDs for each vertex and one permutation per edge, mapping source IDs to destination IDs. A later finite layer adds `parent`, a vector mapping every local ID to the preceding level. Projections must commute with every transport.
- The optional final layer has `frames[root ID][vertex][coordinate] = [p,m,q]`, after choosing local coordinates for that root section. Supply a nonempty frame per vertex with the same number of coordinates. Use integers or exact strings such as `"11/5"`. Each row tests `s*p + t*q = m` with `s+t=1` and nonnegative weights. Keep all coordinates of an observation in one frame. `literal` requires identical weights. `name` also permits an inferred positive rescaling of the whole starting displacement at fixed centre and endpoint. Both tests are exact. No per-axis fitting.
- Bind `extract` to a group of eligible callers and a required common prefix or use null for rule selection alone. A model covers this entire pool. Separate unrelated requests. The caller pool cannot exceed `--only`. Protection, visibility, cost, byte constraints, premise bounds and ordered inlining continue to apply.
- Map a rule to a required feasible level. To request a negative rule, use a binding such as `{"whdeny":{"blocked":"carried","reason":"nonunit_cycle"}}` in `rules` **only in a database that contains that assertion**. Other supported reasons are `no_common_fixed_point`, `boundary_conflict` and `local_infeasible`. The first failed level must match, with a uniform cause for every surviving parent. Missing annotations exclude a rule. Use `{}` for extraction alone. A negative hint still requires a target with the appropriate ordered logical contract.
- Limits are 256 KiB of input, 1–32 declared layers and 65,536 IDs times vertex-plus-edge count per finite layer. Each JSON key must be unique.

## Interpret results

The example gives `deepest=carried` and `first_failure=weights`. Read `sections`, the loop permutations and successive intersections of fixed sets. In the affine layer inspect the inferred factors and both local weights. A conflict gives one or two row indices in vertex-major order. A nonunit multiplier describes two incompatible positive ratios. A zero weight uses a boundary test without division. `conflicts` lists a representative of each cause on the first failing affine level. An empty mask cannot trigger a negative rule.

The witness flag enables ordered root alignment in extraction. To separate compression from search eligibility, repeat with the same explicit callers and `--align-roots` alone, then with neither switch. Check `inlined_equal` and the cost of the emitted helper. A null selection or no gain is a valid result. Only the proposed rule sites of a sketch are editable. A rejected baseline may still be shown under `sketch` for comparison. Inspect `selected` for the decision. Use the [cost guard](proof-cost.md) and [extraction checks](extract.md) before adoption.
