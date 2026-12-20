# Choose a rule and check the effect on callers

For a blind search on existing ordinary proofs, start with [Witness search on existing proofs](optimize.md). Record the unchanged project cost first.

Agree on the metric first. A smaller stored proof may have the same expanded tree. A shallower proof at one input may be deeper for a different caller.

| Question | Measure |
| --- | --- |
| How long is the longest logical branch? | `height` with the actual input heights |
| How many logical applications occur after unfolding derived rules? | `expanded_work` with the actual input work |
| Does the database store fewer proof steps? | Decoded `operations`, including labels, saves, recalls and all helper proofs |
| Did the artifact shrink? | Bytes of both complete files, including declarations and formatting |

Use a verified, self-contained Metamath file with logical type `|-` and ordinary syntax types. Normal and compressed proofs are supported. Set `DB` to the file and `SHA256` to its independently verified digest. Every command reads the entire input. For a blind task use only an authorized prefix and rule pool. Keep explicit steps for associativity, commutativity and any other transport.

## Choose before editing

Replace the illustrative labels below with labels from your task. Here `P` and `Q` are allowed earlier derived rules with one essential premise and the same ordered contract up to renaming. `T` and `long` are declared proof targets.

```sh
skfd proof-cost profile "$DB" P --sha256 "$SHA256"
skfd proof-cost rank "$DB" --sha256 "$SHA256" --rules P Q --heights 10
skfd proof-cost advise "$DB" T --sha256 "$SHA256" --rules P Q --heights 10
skfd proof-cost reuse "$DB" long --sha256 "$SHA256" --rules P Q
```

1. Read `slots` in essential hypothesis order. Keep equal formulas in distinct positions. Supply one nonnegative integer per slot in each of `--heights` and `--work` when known. Omitted inputs default to zero. Record this assumption.
2. Before a target exists, use `rank` on the verified prefix. The default objective is height. Use `--objective work` for expanded work. Check the winner's scope, substitution and disjoint variables with [the authoring workflow](authoring.md).
3. For a declared target with a matching contract, inspect `candidates.selected.rpn` from `advise`. For a longer proof, pass `--sketch PATH` with a complete normal RPN proof of the target, whitespace-separated labels only. It must contain a proposed rule. The input vectors now describe the target's premises.
4. For a shorter stored proof, try `reuse`. Inspect `helper` and `rpn`. A null helper means the search found no qualifying single call. If several proofs share an internal derivation and new declarations are permitted, try [extraction](extract.md).

## Track duplicated premises

Set `END` to the final theorem whose unfolding matters. Use `--labels P Q` to track specific rules, including unreachable ones. Omit that option for a shortlist by repeated body work. Use `--single-reference` to find bodies invoked by a single stored step yet repeated after unfolding. `stored_calls` counts named steps in each logically reachable body once, before DAG sharing. A recall of a saved result adds no named step.

```sh
skfd proof-cost trace "$DB" "$END" --sha256 "$SHA256" --single-reference
skfd proof-cost trace "$DB" "$END" --sha256 "$SHA256" --labels P Q
skfd proof-cost advise "$DB" T --sha256 "$SHA256" --like P \
  --objective multiplicity --sketch steps.txt --nonincrease
```

- `expanded_calls` counts logical uses from the endpoint. Inspect `via` to see which callers multiply a body. A parent includes its descendants. Never sum `repeated_body_work` as a savings estimate.
- Use `--like P` in place of `--rules P Q` when the entire prefix is authorized. `rank` searches the supplied snapshot. `advise` stops before T. These commands find proved rules with the same ordered contract up to renaming, including distinct-variable conditions. Give an explicit pool for restricted tasks.
- `--objective multiplicity` prefers the smallest sum of additional copies per slot, then peak multiplicity, expanded work and height. In a sketch the adviser composes actual argument profiles into the target slots first. It searches greedily. A closed target has no external premise slots. Use `trace` to locate an intermediate rule with inputs.
- `advise --nonincrease` compares the whole mixed proposal, each uniform replacement and the original sketch. Check `candidates.selected.vs_sketch` and `profile.uses`. A drop from (4,1) to (2,2) raises the second coefficient. This mode rejects it. `reuse --nonincrease` can also admit a shorter one-call solution with fewer uses.

## Compare complete artifacts

Stage the chosen edit through the project's builder or proof session. Set `AFTER` to the rebuilt file. Replace `control` with the protected labels or omit the option if none apply.

```sh
skfd proof-cost diff "$DB" "$AFTER" --sha256 "$SHA256" --guard --protect control
```

- **Exit 0.** Review `edits`, `added_proofs`, `affected`, `operations_delta` and `bytes_delta`. The guard permits unchanged operations and does not enforce a byte budget.
- **Exit 2 with a JSON report.** Stop and inspect increased total operations or `uniform_risks`. A height or work witness gives input costs where a proof regresses. Check the rows of concrete callers separately. Also inspect changed premise multiplicities and reachable axioms.
- **Error or missing report.** Check the input digest, contracts, protected dependencies, CLI arguments and verifier diagnostics. Resolve the cause before claiming a gain.

When reductions in premise uses or axiom support are intended, add `--nonincrease` to `diff --guard`. Review `uniform_risks` even on success. The additional `regressions` list flags increases of any coefficient, height, work or axiom support. Total operations still cannot increase. Protection and declaration checks always apply.

Retain both digests and the report. Recheck permitted dependencies, the public interface and the requested metric. Run the project's cold rebuild and independent verifiers before acceptance.

## Compare through MCP

Follow [the MCP workflow](knowledge.md). Start with `proof_profile` and `proof_trace`. Use `proof_reuse` or `proof_rank` and `proof_advise` on the same premise vectors and optional witness `spec`. Recheck the selected labels with `proof_check`. Use `proof_diff` on a complete database candidate.
