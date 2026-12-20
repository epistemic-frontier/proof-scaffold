# Extract a lemma from repeated proof steps

For a blind search on existing ordinary proofs, start with [Witness search on existing proofs](optimize.md). Record the unchanged project cost first.

Use this workflow when several existing proofs share reasoning and the task allows new proved declarations. For a single target, try [reuse](proof-cost.md) first. A worker assigned one proof or window can report a pattern to its coordinator. A new `$p` declaration belongs in a separate database proposal.

## Preview the change

Set `DB` to a verified, self-contained Metamath file with logical type `|-` and `SHA256` to the verification record's digest. Normal and compressed proofs are supported. Preserve the original file. Specify the editable proof labels with `--only` and any fixed controls with `--protect`. Protection includes every prerequisite of a control. The example below uses four permitted targets and one control.

```sh
skfd proof-cost extract "$DB" --sha256 "$SHA256" --only t1 t2 t3 t4 \
  --protect control --shrink-bytes
```

Read the `skfd.extract.v1` report before writing anything.

- If `helpers` is empty, report no qualifying gain. Inspect `eligible_proofs`, `repeated_patterns`, `considered` and `skipped`. Count distinct benefiting proofs, even if one contains many matches. Defaults are `--minimum 3 --depth 4 --budget 200 --limit 3`. Keep the task's constraints when changing the search budget.
- For each helper, inspect `declaration`, typed parameters, ordered premises, disjoint pairs, `normal_proof` and the callers in `changes`. Explain the common inference in one sentence. Check that each caller is in scope and that the new dependency is allowed.
- Require positive `net_operations_floor` per helper. Each caller pays for all arguments and the call. Savings use the smaller of its original and re-encoded costs, then pay for the helper proof once. Compare `operations_saved` with `controlled_savings` for the whole file. Keep `--shrink-bytes` when the file must also shrink.

## Search by premise multiplicity

```sh
skfd proof-cost extract "$DB" --sha256 "$SHA256" --only t1 t2 t3 t4 \
  --endpoint "$END" --priority multiplicity
```

Choose an endpoint that uses the permitted proofs. Without an endpoint each edited proof body has weight one. Under the default `--priority operations`, choose by net storage gain. To find where copies enter the unfolded proof, use `--priority multiplicity`. It orders the search budget by weighted visits, then orders profitable plans by `repeated_inputs`. Inspect the surviving `expanded_calls` and each ordered `premise_uses` vector. Add `--max-premise-uses 1` to exclude any lemma that copies an input. This filter may leave no candidate.

Extraction by itself preserves multiplicities of every old proof. To reduce them, look for another proof of the same interface with [rule selection](proof-cost.md) and run a separate guarded comparison.

## Write and audit a candidate

After reviewing a positive plan, repeat its exact inputs and constraints. Set `METAMATH_KNIFE` to the trusted executable. Use a fresh output path. If a command fails, stop before consuming its output.

```sh
RUN="$(mktemp -d)"
skfd proof-cost extract "$DB" --sha256 "$SHA256" --only t1 t2 t3 t4 \
  --protect control --shrink-bytes --knife "$METAMATH_KNIFE" \
  --output "$RUN/candidate.mm" > "$RUN/extraction.json"
skfd proof-cost diff "$DB" "$RUN/candidate.mm" --sha256 "$SHA256" \
  --guard --protect control > "$RUN/impact.json"
```

Check that both reports bind the same before and after digests. Require `mmverify` and `knife` true for this run, `inlined_equal == callers > 0`, the expected `edits` and an empty `uniform_risks`. A successful exit alone can include a byte-identical copy when the search finds nothing.

Unfolding the new lemmas must recover every edited ordered proof term, including premise labels and every reassociation or exchange. This preserves expanded logical work and height. Report stored operations and bytes separately. Keep both JSON files and the candidate. Port approved edits to the maintained source and repeat the project's dependency audit, cold rebuild and independent verification. Recheck any renaming or formatting change against the byte budget.

## Check the break-even point

For a small rehearsal, save the following as a fresh file with LF line endings and a final newline. Set `DB` to that file. Only this example has the pinned SHA-256 `a604c29c74889682d836e47ad2f2dfdc6d7017f4a35477f729767f7655c4ff10`.

```metamath
$c |- a b c d e f g z $.
${ ha $e |- a $. derive-b-from-a $a |- b $. $}
${ hb $e |- b $. derive-c-from-b $a |- c $. $}
${ hc $e |- c $. D $a |- d $. E $a |- e $. F $a |- f $. G $a |- g $. Z $a |- z $. $}
${ h $e |- a $.
t1 $p |- d $= h derive-b-from-a derive-c-from-b D $.
t2 $p |- e $= h derive-b-from-a derive-c-from-b E $.
t3 $p |- f $= h derive-b-from-a derive-c-from-b F $.
t4 $p |- g $= h derive-b-from-a derive-c-from-b G $.
control $p |- z $= h derive-b-from-a derive-c-from-b Z $.
$}
```

The four targets finish differently but all derive `|- c` from `|- a`. Sharing those two inferences saves one operation per caller and costs three to define. Expect one helper, four exact restorations and **20 → 19** operations including the control. Repeat the preview with `--protect control t4`. The remaining three savings just pay for the definition, so `helpers` must be empty.

## Extract through MCP

Read [the MCP workflow](knowledge.md). Give `proof_extract` the same snapshot, protections and budget as the control. Use underscores for options such as `infer_scopes`, `max_premise_uses`, `shrink_bytes` and `rigidity_lemmas`. Supply a custom tower as JSON text in `spec`. Read the returned candidate and compare it with `proof_diff` before any source edit.
