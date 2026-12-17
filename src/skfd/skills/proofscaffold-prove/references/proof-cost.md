# Choose a rule and check the effect on callers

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

## Compare complete artifacts

Stage the chosen edit through the project's builder or proof session. Set `AFTER` to the rebuilt file. Replace `control` with the protected labels or omit the option if none apply.

```sh
skfd proof-cost diff "$DB" "$AFTER" --sha256 "$SHA256" --guard --protect control
```

- **Exit 0.** Review `edits`, `added_proofs`, `affected`, `operations_delta` and `bytes_delta`. The guard permits unchanged operations and does not enforce a byte budget.
- **Exit 2 with a JSON report.** Stop and inspect increased total operations or `uniform_risks`. A height or work witness gives input costs where a proof regresses. Check the rows of concrete callers separately. Also inspect changed premise multiplicities and reachable axioms.
- **Error or missing report.** Check the input digest, contracts, protected dependencies, CLI arguments and verifier diagnostics. Resolve the cause before claiming a gain.

Retain both digests and the report. Recheck permitted dependencies, the public interface and the requested metric. Run the project's cold rebuild and independent verifiers before acceptance.
