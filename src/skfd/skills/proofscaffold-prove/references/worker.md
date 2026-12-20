# Submit and repair a candidate

Use the task path and Python interpreter supplied with the assignment. Read the target conclusion, ordered hypotheses, imports, DV pairs and required/forbidden references from its packet. A helper's pinned contract can be used while its proof is being edited by another author.

Copy `response_template` to your reply file. Keep the schema, target and digests. For v1, fill `proof` with normal RPN labels. For v2, keep the original proof hash and set `replace_steps` to `{"start": i, "stop": j, "steps": [...]}`. Offsets are zero-based in the original seed and both endpoints must be inside the assigned window. The replacement covers `[i, j)`. Each retry starts from the same seed.

For shortening, use [cost advice](proof-cost.md) only on data you may inspect. Filter rules to the permitted imports and recheck the submitted window. A new lemma declaration cannot be carried in a proof reply. Send repeated reasoning, affected labels and any measured gain to the coordinator separately. Keep the packet and seed intact.

```sh
python -m skfd.proof.agent_handoff check "$TASK" "$REPLY"
```

For repeated edits keep `python -m skfd.proof.agent_handoff check-stream "$TASK" "$TARGET"` open. Write one complete, compact JSON response per line. It returns one JSON verdict per line. Use the first failing rule and offset:

| Feedback | Next edit |
| --- | --- |
| `floating_type` or `essential_mismatch` | Compare each child formula with the ordered inputs of this rule, including the substituted essential hypotheses. |
| `disjoint_violation` | Inspect the two substituted variables and the target's active DV pairs. Preserve the public frame. |
| `stack_underflow` | Check the number of completed child derivations before the failing rule. |
| Stale packet, base or proof binding | Request a fresh packet and reapply the intended edit against its seed. |
| `step_limit` | Resume with the returned token when available, or resubmit with a larger budget. The proof verdict is still pending. |

Return the selected response file and local verdict to the coordinator. If a proof remains open, report the failing rule, the smallest useful expected/actual difference and the missing obligation.

## Check a proposed reply

On an authorized coordinator view, use [the MCP handoff](coordinator.md) to check a reply. An isolated worker must stay within its packet and permitted references. A full source index may reveal forbidden proofs.
