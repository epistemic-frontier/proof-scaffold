# Witness search on existing proofs

Use a verified, self-contained database. Supply an authorized project prefix or an explicit list of project proofs. A prefix selects every matching proof in the database, including any matching foundation labels. Prefer an explicit list when namespaces overlap. Include the endpoint in that scope. Use `--protect` for derivations whose dependency closures must stay frozen. Use `--lock` for signed project proof bodies whose prerequisites may change.

## One search through both interfaces

The CLI reads a file and can check its digest with `--sha256`. MCP reads the indexed bytes. Check `index_info.sha256` against that digest and pass `index_info.snapshot` to `proof_optimize`. Choose exactly one of the first two rows. On MCP each label list accepts up to 4096 entries.

| CLI option | MCP argument | Meaning and default |
| --- | --- | --- |
| `--only` | `only` | Nonempty list of project proofs |
| `--prefix` | `prefix` | Nonempty project proof prefix |
| `--endpoint` | `endpoint` | Project proof for live cost, otherwise the whole scope |
| `--protect` | `protect` | Freeze listed derivations and their dependencies, initially empty |
| `--lock` | `lock` | Freeze listed project proof bodies only, initially empty |
| `--sharing` | `sharing` | `none`, `logic` (default) or `all` |
| `--guard` | `guard` | `uniform` (default) or `storage` |
| `--max-sites` | `max_sites` | 0 to 8 callers, default 4 |
| `--max-helpers` | `max_helpers` | 0 to 4096 helpers, default 50 |
| `--helper-prefix` | `helper_prefix` | Fresh label prefix, default `skopt` |

Save this example as `witness.mm`. Both callers use a hidden argument of `finish`. Neither a candidate rule nor a shared helper is supplied.

```metamath
$c |- term A B P G $.
$v x $. fx $f term x $.
ca $a term A $. cb $a term B $.
a $a |- P A A $.
${ h $e |- P x x $. widen $a |- P B B $. $}
${ e $e |- P x x $. finish $a |- G $. $}
t1 $p |- G $= cb ca a widen finish $.
t2 $p |- G $= cb ca a widen finish $.
```

```sh
skfd proof-cost optimize witness.mm --prefix t --endpoint t2 --max-sites 2 --max-helpers 1 --helper-prefix join --output optimized.mm
```

For the same run over stdio, build the index with `skfd index build witness.mm -o witness.sqlite`, start `skfd mcp --index witness.sqlite`, and replace `SNAPSHOT` with the value returned by `index_info`. Pass these arguments to `proof_optimize`.

```json
{"snapshot":"SNAPSHOT","prefix":"t","endpoint":"t2","max_sites":2,"max_helpers":1,"helper_prefix":"join"}
```

Both runs select `t1` and `t2`. The term changes from `B` to `A`, supported by `a`. The two proofs cost 10 operations before the change. After sharing they cost 5, including 3 for the helper and 1 per call. Try `max_sites=1` to see why changing just one caller loses to sharing the original proof. The MCP `artifact` contains the bytes written by CLI `--output`. Check its SHA-256 against `after_sha256`.

## Run controls on the same input

```sh
skfd proof-cost optimize "$DB" --sha256 "$SHA256" --prefix "$PROJECT" --endpoint "$END" --max-sites 0
skfd proof-cost optimize "$DB" --sha256 "$SHA256" --prefix "$PROJECT" --endpoint "$END" --sharing none
skfd proof-cost optimize "$DB" --sha256 "$SHA256" --prefix "$PROJECT" --endpoint "$END" --output candidate.mm
skfd proof-cost diff "$DB" candidate.mm
```

On stdio MCP call `proof_optimize` with the current `snapshot` and the same fields in snake case. Pass `only` as an array in place of `prefix` when appropriate. Inspect `proof_diff` using the returned artifact digest. Retrieve large files via [the artifact protocol](knowledge.md). The CLI only creates a new output file. Use the project's independent verifier before adopting any change.

1. Check `scanned` and `skipped`. Search edits ordinary logical proofs. Use [extraction](extract.md) for compressed inputs. Commented bodies, local floating hypotheses, unsupported scopes and large bodies can stay unchanged.
2. Each `observations` entry names an applied rule with a typed argument absent from its conclusion. The first relevant hypothesis determines candidate expressions. All occurrences must agree, every ordered premise needs an existing local proof, and disjointness must hold. Inspect the expressions and supporting RPN proofs. A repeated occurrence of the same application is replaced consistently within its caller.
3. Compare the unchanged input, sharing alone, coordinate changes alone and joint plans. Each caller contributes its shortest eligible single replacement. At most `max_sites` callers enter subset search (default 4, maximum 8). Check `omitted_callers`. Shared fragments are matched up to typed variable renaming. `sharing=logic` allows logical helpers, `all` allows syntax too. Definitions and calls are recharged for each subset. Iterative cut selection is heuristic. A local saving can disappear when it breaks sharing.
4. Default `guard=uniform` rejects increases in expanded work or height for any nonnegative premise costs, including extra copies of an input. It also rejects new axiom support. Final replay checks every original assertion, ordered frame, disjoint restriction and affected caller. Use `guard=storage` only for exploratory comparisons. Review `regressions` and `uniform_risks` before considering an artifact.
5. Compare project operations, live operations, bytes and distinct logical nodes per editable body (including new helpers). The distinct-node count is a diagnostic. `inlined_to_selected` checks that expanding all new helpers exactly recovers the selected proof trees. A changed witness can still differ from the original tree. Measure published display counts independently with Metamath `SHOW PROOF ... /LEMMON /RENUMBER /NO_REPEATED_STEPS`. A shorter project may have a larger compressed file. Report live and total changes separately. Do not add the savings of separate runs or of extra study goals.

There is no general search for semantically equivalent formulas. The finite pool comes from typed subproofs already present in the caller. A no-op says only that the current search found no eligible saving.
