# Dispatch, integration and final review

Use the same ProofScaffold interpreter for dispatch, workers and integration. Set `TASK` to the manifest and `KNIFE` to the project's trusted metamath-knife executable. The manifest pins a self-contained normal-RPN seed, approved axiom frames, expected public export frames and assigned targets. Use `final_forbidden_dependencies` for a rule that the seed may use but the delivered proof must eliminate. The ordinary forbidden-dependency policy also applies to the seed and intermediate commits.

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
