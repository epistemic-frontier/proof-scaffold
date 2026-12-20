# Compare witness choices before sharing a proof

For a blind search on existing ordinary proofs, start with [Witness search on existing proofs](optimize.md). Record the unchanged project cost first.

## Work through MCP

Use the [tool list and artifact protocol](knowledge.md) on a pinned snapshot. Start with `witness_scopes` without arguments. For a custom tower use `witness` with JSON text in `spec`. Give the same text and the current `snapshot` to `proof_rank`, `proof_advise`, `proof_reuse` or `proof_extract` to keep that constraint in the search. Check all bindings when the input digest changes.

- For A4 and A10 inspect binder identity, the first failing layer, symmetry and reconstruction. Use `witness_study` with `kind` equal to `dual`, `dual_lift` or `lift`. The first two return a database plus a separate study to append **to that candidate**. A verified unchanged database with an empty study contributes no new proof.
- For a Pascal bracket interface inspect `bracket_charts` and the origin of the sign rule. Check a proposed reordering against the actual ordered hypotheses and variable restrictions. For a Riemann mapping endpoint inspect synchrony and conditional rigidity before trying `kind` equal to `sync`, `rigidity` or `observer`. Supply `endpoint` only for rigidity. The command-line rigidity experiment also has adjustable numeric parameters.
- For a finite cover pass its JSON as `spec` to `observer_cover`. This is a model calculation. Check overlap once per original witness and prove each exceptional branch separately. Use `kind` equal to `reverse` or `premises` for verified transport studies.
- For `coherent_lifts` entries try `witness_coherent`. For their `joint_design` hints use `witness_design` with identical `sources`, `also_prove` and `premise_cost` on each run. Begin with `forms=fixed`, `cuts=roots`. Then compare `forms=all`, `supports=all`, `cuts=patterns`. A `pin` is an array of `SOURCE=ORDINAL` strings. Compare `delta` separately from the weighted cost. Verify the complete report before using the suffix. The [40-goal control](https://github.com/epistemic-frontier/proof-scaffold/blob/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e/projects/032-joint-witness-design.en.md) needs all four extra goals.

## Infer sharing from interval quantifiers

```sh
skfd proof-cost scope "$DB"
skfd proof-cost extract "$DB" --infer-scopes --depth 12 --limit 1
```

Use `witness_scopes` with no arguments on the pinned read-only index for the same analysis. The first pass scans verified theorem contracts. Each interval use has a fresh expansion. Group its coordinate tests by their actual normalized real binders. Check `accepted`, `rejected`, `pairs` and `pools`. Slots are local to one formula. Occurrence IDs and axes start at zero.

The solver supports a restricted two-dimensional open disk, explicit interval definitions and the associated squared metric. It checks literal points, guarded extensions and binary endpoint joins. The mesh limit is a sampling budget. Read the actual denominator in each join. `unknown` and sample misses give no refutation. A separator and successful deletion witnesses are mathematical evidence under the interpreted formulas. Exclusion candidates list earlier derived rules and remaining obligations. Check all hypotheses, substitutions and disjointness before any application.

The automatic extraction flag uses only discovered pools. Omit `--only` and `--witness` in this mode. The CLI minimum defaults to two for that flag. Each proposal still goes through ordinary proof reconstruction, cost checks, inlining and mmverify. No output is written unless `--output` names a new file.

## Declare a model explicitly

For a custom interpretation, specify which witnesses must agree across paths. Write the permitted observations and bindings as data, pinned to the exact verified monolith. The data guide search. A digest authenticates neither the geometric interpretation nor a proof of a general statement.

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

## Compile a supported obstruction

Use `skfd proof-cost dual "$DB" --output smaller.mm --study independent.mm` with fresh destinations. For a report only, omit both destinations. Inspect `joins`, `extensions`, `trials` and `impact`. The current backends cover the guarded Tarski extension and the shared-weight two-axis obstruction at (2,2). Scope matching and numeric samples alone do not refute a theorem. The study supplies local checked formulas and stays outside the proof budget. Keep the model hypotheses of the diagonal argument out of the construction of that model. Recheck the entire edited monolith before using it.

## Search the fixed dual

For `proof-cost scope` or the read-only `witness_scopes` tool, inspect `analysis.symmetry` in each supported result. Read `proof-cost dual` for the actual candidate rules, orbits and optional optimal margins on the checked hulls. Verify the target is fixed and all vertex orbits stay inside the bound. Use the lifted action on both input slots and output coordinates for paired extensions. An averaged endpoint may violate its distance constraint. Never add rows across separate weight binders.

Use `skfd proof-cost extract smaller.mm --orbit-lemmas --depth 12 --budget 400 --limit 5 --output extracted.mm`. This implies scope discovery. At minimum 2 a single caller may supply two sites interchanged under the exact coordinate swap. Check the normal, premises, inlining and `controlled_savings`. Compare `--infer-scopes` alone and add `--shrink-bytes` when declaration bytes matter. A missing margin certificate or a failed strict cut is inconclusive about the original nonconvex layer.

## Check a lift before reusing a path

Read `analysis.reconstruction` under `proof-cost scope` or `witness_scopes`. Verify the actual binder order. A `full` reconstruction may still have `prefix: blocked`. Keep the mixed product in that case. A failed additive fit does not disprove the geometric assertion. Inspect the signed samples and ask which class of functions their weighted sum annihilates.

```sh
skfd proof-cost dual "$DB" --lift-rules --output rules.mm --study combined.mm
skfd proof-cost extract rules.mm --lift-lemmas --depth 12 --budget 400 --limit 8 --output pass1.mm
skfd proof-cost lift-study rules.mm --output diagram.mm
```

Use fresh paths. The alternate rule pass looks for checked proof instantiations and can bring an isolated later block forward if its dependencies are visible. Inspect `lift_pools`, `lifted`, `moved`, `impact` and `inlined_equal`. Compare the extraction to `--only` on the same reconstructed pool with `--align-roots --minimum 2`. Check `controlled_savings` and declaration bytes separately. A second pass may expose smaller fragments.

The study re-infers both supported charts. It reports a finite comparison under `dual.tower` and the invariant four-term obstruction. The numeric negative theorem is emitted for the exact 2 and 11/5 nodes only. Each study file can be appended once in a separate run. They share labels. Never append both, and never use the return theorem to justify construction of the Tarski model assumed by that theorem.

## Keep a section and its return map together

Inspect `synchrony.matches`, `rules` and `phase_tests` in the scope report. Keep the simultaneous reindexing condition separate from convergence. Use `skfd proof-cost sync-study "$DB" --output diagrams.mm` for checked examples and rational readout tests. Append that study once to the matching database in a separate run.

Use `--normal-lemmas PREFIX` with `--only` for ordinary proof repositories. Compare `--sync-lemmas focused` and `combined` against `--align-roots --minimum 2` on the same original targets. For a factorization and a left inverse, `--sync-lemmas factor` can also save steps in one long context. Check both bytes and steps, lock handoff proofs and replay the repository verifier. See [the experiment](https://github.com/epistemic-frontier/proof-scaffold/blob/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e/projects/032-synchrony.en.md).

### Finite observations

Read `rigidity.conditional_plans` in `proof-cost scope` or `witness_scopes`. Fix the projection or forward map before using an equality rule. For the Riemann example try `skfd proof-cost rigidity-study "$DB" --output tests.mm`. Verify the conditional proofs separately. Only the explicit disk model has a threshold report. An error bound or an unrecognized rule never justifies a merge.

Compare `--rigidity-lemmas guided` and `--rigidity-lemmas all` with the same endpoint, frozen receipts, editable inputs and proposal budget. The first mode restricts search to the neighborhood of a dependency join. The second searches all editable proofs. Price the new helpers, check exact inlining, and replay both the project and its extracted endpoint. See [the controlled experiment](https://github.com/epistemic-frontier/proof-scaffold/blob/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e/projects/032-rigidity.en.md).

## Select observer covers

Inspect `observer_covers` in `proof-cost scope` or `witness_scopes` for typed bracket and lift interfaces. Check `missing`, `blocked_observations` and `equivariance` separately. Index the potential by the original witness and take the maximum live rank. Keep all histories during proof reconstruction.

```sh
skfd proof-cost observer-cover model.json
skfd proof-cost observer-study "$DB" --sha256 "$DIGEST" --output charts.mm
skfd proof-cost extract "$DB" --observer-lemmas --endpoint "$LABEL" --budget 60 --depth 8 --limit 2 --shrink-bytes
```

Use the study command on a verified database with a unique matching continuous-lift comparison and the required complex-number lemmas. It emits a suffix and verifies the concatenation. The extraction mode uses a candidate cover to focus context mining, then prices complete helpers and checks the edited database separately. A finite mask, evidence name or equality table alone never licenses a rewrite. See [inputs and examples](https://github.com/epistemic-frontier/proof-scaffold/blob/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e/projects/032-observer-cover.en.md).

## Infer reverse transports

Inspect `premise_reversals` and `witness_reversals` from `witness_scopes` or `proof-cost scope`. Try `skfd proof-cost reverse-study "$DB" --premises --output mirrors.mm` for Boolean rules, or omit `--premises` for the supported typed coordinate plans. Each study checks a fresh suffix against the original self-contained database. Read the inverse and obstruction fields independently. Lossy selectors cannot merge proof paths. A failed premise lift concerns only the selected action. See [the rule study](https://github.com/epistemic-frontier/proof-scaffold/blob/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e/projects/032-witness-reversal.en.md).

## Price a whole group action

For `coherent_lifts` hits, run `skfd proof-cost coherent-study "$DB" --source RULE1 RULE2 --certificate --output coherent.mm`. Compare `--mode action` with the default `coordinates` and inspect stabilizer obstructions. Supply independent identities using `--also-prove`. Compare `--sharing local-then-share` to `dag` on the same obligations. Read `delta` separately from any `--premise-cost` surcharge. Check the product proofs and the shared calls before using a candidate. See [joint witness coordinates](https://github.com/epistemic-frontier/proof-scaffold/blob/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e/projects/032-coherent-lifts.en.md).

## Choose a presentation and its shared lemmas

For a `joint_design` hint, compare `skfd proof-cost design-study "$DB" --source RULE1 RULE2 --forms fixed --cuts roots` with `--forms all --cuts patterns --certificate --output joint.mm` on the same goals. Freeze a semantic lift with `--pin RULE1=ORDINAL` and compare `--supports first` with `--supports all`. Keep each product law tied to its chosen term. If old statements must remain public, compare every ordered contract before replacing a proof. See [joint selection](https://github.com/epistemic-frontier/proof-scaffold/blob/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e/projects/032-joint-witness-design.en.md).
