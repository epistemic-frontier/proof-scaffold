# Coordinating pinned theorem edits

The seed proves two implication chains with the legacy rule `old-mp`. The
replacement for `mp2` applies `mp` twice. The replacement for `mp3` uses
the fixed contract of `mp2` followed by `mp`. The public statements,
hypothesis order and disjoint-variable constraints are fixed by the task.

## Replay

From the checkout, set `KNIFE` to an absolute path to a trusted
metamath-knife binary. CI builds revision
`5268bcfccbbea251e9b24568938c184ee17fb604`. Use a fresh directory for each run.

```sh
uv sync --locked
. .venv/bin/activate
TASK="$PWD/examples/agent_handoff/task.json"
REPLAY="$PWD/examples/agent_handoff/replay"
mkdir -p build
RUN="$(mktemp -d "$PWD/build/handoff.XXXXXX")"
python -m skfd.proof.agent_handoff dispatch "$TASK" --knife "$KNIFE" --out "$RUN/packets"
python -m skfd.proof.agent_handoff check "$TASK" "$REPLAY/mp2.json"
python -m skfd.proof.agent_handoff check "$TASK" "$REPLAY/mp3.json"
python -m skfd.proof.agent_handoff integrate "$TASK" "$REPLAY/mp3.json" "$REPLAY/mp2.json" \
  --knife "$KNIFE" --out "$RUN/final"
```

The fixtures reproduce the two supplied RPN solutions. The 544-byte artifact
and its cold rebuild have SHA-256
`c6d093d20f107a307ed791cc8e0ef0cf7a2dd704f943e6fc8913f2ff457e847c`.
Tool digests and the verification-record digest can vary across hosts.

## Live assignments

For concurrent dispatch, retries and host attribution, use the
[proof team runner](../agent_team/README.md) with this directory's
`task.json`. A fresh proof can use `mp` followed by `mp2` for `mp3`.
The recorded replay uses `mp2` followed by `mp`. Both orders can satisfy
the same public contract and yield different artifact hashes.

Give each worker the task path, the interpreter, its packet and a separate
response path. The packet supplies the active environment, ordered contracts
and original normal RPN proof. Copy its `response_template`, fill the
`proof` array with the replacement, and run `check`. The coordinator may
integrate replies in any delivery order. `commit_order` defaults to sorted
target labels. Choose helper-first order in the task when an intermediate
graph requires it. Keep the host's actual worker attribution with the run.
Install the bundled instructions into a consumer project with `skfd skill install` (or `--host claude`). The [repository skill](../../src/skfd/skills/proofscaffold-prove/SKILL.md) contains the same references.

## Policy and evidence

Use a self-contained normal monolith and independently maintained frame
policies. Every assigned target must appear in the expected export policy.
Each target's helper list extends its original imports. Direct required and
forbidden references govern worker replacements. `forbidden_dependencies`
applies to the seed, intermediate commits and final artifact.
`final_forbidden_dependencies` adds transitive constraints at final audit:
the seed may use a rule being migrated away. Both sets are combined for L4.

Dispatch and integration each verify the seed independently. Integration
stages the verified outputs privately and publishes the new directory after
all checks succeed. The directory contains the seed record, exact response
files, the final artifact, its L4 verification record and `handoff.json`.
The latter lists targets in actual commit order, with their packet and response
hashes, and binds the task, final bytes and L4 record. Response hashes cover
the original file bytes. Packet hashes cover the sorted, compact JSON payload
before adding the response template. Archive the manifest, seed, policy files
and exact tool revision alongside the directory for redispatch.

### Windowed edits and resident workers

For a long proof, add an optional entry such as
`"proof_windows": {"mp2": [2, 9]}` to the task. Offsets are zero-based and
half-open in the pinned seed's normal RPN stream. Dispatch then includes the
full conclusion, hypotheses, imports, proof length and only that range of
proof labels. Other targets continue to receive their original v1 packets.

Keep the v2 template's target, base digest, packet digest and original
`proof_hash`. Fill `replace_steps` with `start`, `stop` and an array of
normal RPN `steps`. Both endpoints must lie in the assigned window.
Equal endpoints insert; an empty replacement deletes. Reference constraints
apply to the entire edited proof. An unchanged submission is rejected.

For repeated checks, run `python -m skfd.proof.agent_handoff check-stream TASK TARGET`.
Write one complete response as compact JSON per line to stdin. The process
seeds the target's checkpoints once, forks the same seed revision for each
candidate and flushes one JSON result per line. Invalid bindings or malformed
responses return `invalid_response`; checked proofs report their status,
first diagnostic and checked/reused counts. EOF closes the process. Each
candidate independently replaces a range in the original proof. To accumulate
several edits, submit their combined contiguous replacement. Integrate the
selected response file through the ordinary L4 path.

For long middle edits, add `--reuse-suffix` to `check-stream`. When the
full proof stack and hole state match a seed checkpoint in the unchanged
tail, `reused_steps` includes both the prefix and the skipped suffix.
The default stream reuses only the prefix.

Use `check-stream TASK TARGET --max-checked-steps N` to cap executed RPN
steps per submission. N is a nonnegative integer. Seed verification,
packet checks and checkpoint reuse are outside this budget. A completed
check returns its ordinary verdict, including when it finishes on step N.
An unfinished check returns `status: "step_limit"`, the executed
`checked_steps` and the zero-based `next_offset` in the edited proof.
By default the stream rolls back the child after every reply. To obtain a verdict,
resubmit the same response to a stream with a larger budget or no cap.

For continuation within one process, set `--max-suspended N` with a
positive `--max-checked-steps` budget. When a slot is available,
`step_limit` includes a single-use `token`. Send one JSON line to give the
candidate another slice:

```json
{"schema":"skfd.stream-control.v1","action":"resume","token":"<returned token>"}
```

Use `"action":"cancel"` to release the slot. A further suspension returns
a fresh token. Each reply counts steps executed in that slice. Without a
free slot the limit reply has no token and the candidate can be submitted
again. Completion, cancellation and stream exit discard the retained state.
Tokens belong to the worker process that issued them.

Set `--resume-steps N` to choose a positive allowance for every continuation.
For example, `--max-checked-steps 64 --max-suspended 1 --resume-steps 1024`
checks at most 64 RPN steps on submission and 1,024 per resume. Omitting
`--resume-steps` uses the initial limit for every slice.

With retained candidates, `--compact-suspended` keeps a partial edit as
its immutable parent proof and splice while it waits. Each resume rebuilds
the edited tuple and continues from its saved checkpoint. Cancellation
discards the splice directly. The default keeps the edited tuple ready.
