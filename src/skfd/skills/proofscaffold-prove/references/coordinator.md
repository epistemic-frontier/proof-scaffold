# Dispatch, integration and final review

Use the same ProofScaffold interpreter for dispatch, workers and integration. Set `TASK` to the manifest and `KNIFE` to the project's trusted metamath-knife executable. The manifest pins a self-contained normal-RPN seed, approved axiom frames, expected public export frames and assigned targets. Use `final_forbidden_dependencies` for a rule that the seed may use but the delivered proof must eliminate. The ordinary forbidden-dependency policy also applies to the seed and intermediate commits.

## Request live authors

When the user requests collaboration and the host provides workers, run the coordinator in the background. Choose a fresh output path and leave it absent before starting.

```sh
RUN="$(mktemp -d)/team"
python -m skfd.proof.agent_team "$TASK" --knife "$KNIFE" --out "$RUN" --host --jobs 3 --attempts 2 --timeout 600
```

1. Watch stdout or `$RUN/events.jsonl`. For each `assigned` event, use its `target` and `request`. Launch a distinct author for each target. Give it the interpreter, the task, `$RUN/packets/$target.json`, the [worker instructions](worker.md) and the sole output path `$RUN/attempts/$request/response.json`. Keep other replies and replay fixtures out of the assignment.
2. After the worker closes its reply, match the returned bytes to the worker's report. The **host** records the real worker identifier from its own tools. In a separate shell with the run path, request and worker ID set, acknowledge the file atomically.

```sh
job="$RUN/attempts/$request"
printf '%s\n' "$worker_id" > "$job/worker.tmp" && mv "$job/worker.tmp" "$job/worker.id"
```

3. On a new request for the same target, return its diagnostic and previous candidate to the author. Use the new reply path. Accepted targets keep their selected bytes. The coordinator handles integration. Check for `verified` and review `final/team.json` alongside the handoff. The host controls the shared filesystem and attribution. Identifiers and hashes alone cannot prove independent authorship.

With an authorized, configured Codex CLI, `--codex` launches a fresh read-only session per attempt and extracts its thread ID directly. This sends the packet and any retry context to the configured provider. Use the host mode when the parent already controls the worker pool. If either route fails, report the failure and keep any replay explicitly separate.

## Dispatch files or replay saved responses

```sh
RUN="$(mktemp -d)"
mkdir "$RUN/responses"
python -m skfd.proof.agent_handoff dispatch "$TASK" --knife "$KNIFE" --out "$RUN/packets"
```

Dispatch verifies the seed before issuing packets. Give each worker its packet, task and interpreter paths, and a unique reply path. A single-author task uses the same protocol. For a replay, collect the saved replies. Integrate exactly one selected reply per assigned target. For the two-target example:

```sh
python -m skfd.proof.agent_handoff integrate "$TASK" \
  "$RUN/responses/mp2.json" "$RUN/responses/mp3.json" --knife "$KNIFE" --out "$RUN/final"
```

The manifest's commit order governs integration. If a local success fails here, inspect the combined dependency graph and the failing policy or verifier. Route the obligation to the owner, preserve the diagnostic, and integrate the revised replies into a fresh destination. If the seed or policies change, dispatch again.

## Review a shortening or extraction request

Compare the verified seed and integrated artifact with [the cost guide](proof-cost.md). Check transitive callers and protected controls. If new declarations are allowed, run [automatic extraction](extract.md) as a separate proposal. Keep the accepted artifact and its records intact. A helper changes the database digest and may change exports. Rebuild and verify under the project's policy, and issue fresh packets for any work on the new base. An existing handoff authenticates only its original bytes.

## Handoff for a human reviewer

- Show the original and final public statement, including mandatory hypotheses and DV conditions. Identify each added helper, its callers and the dependency change the task requested.
- For a shortening claim, report the metric and before/after values, including added helper proofs. Link the readable final proof or diff.
- Point to `final/artifact.mm`, `final/verification.json` and `final/handoff.json`. Check the artifact and cold-rebuild digests, the axiom/export/dependency audit and the mmverify and knife outcomes. The handoff binds the ordered assignments and selected reply hashes to these exact bytes.
- Retain the manifest, seed, policies and selected responses for replay. Include actual worker attribution for live collaboration. Proof Lab records task admission and any independent natural-language assessment.

## Check a handoff through MCP

Supply the current `snapshot`, the original manifest as JSON text in `task`, and the complete policy texts in `approved_axioms` and `expected_exports` to `proof_team`. The seed is the indexed source. Manifest names are only bindings. Omit `responses` for packets or supply an array of JSON strings, one per target. Partial replies receive local checks. A full batch runs in manifest order, audits dependencies and frames and checks the integrated database with mmverify. Treat `integrated_preview` as a rehearsal. Use the host for attribution, real dispatch, knife verification and publication. Keep blind tasks on their authorized views.
