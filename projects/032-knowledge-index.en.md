# Project 032 · A shared proof and mathematical concept index

[中文](032-knowledge-index.zh.md) · [Query guide](../src/skfd/skills/proofscaffold-prove/references/knowledge.md) · [Proof costs](032-proof-cost.en.md)

A reviewer and a proof author should be able to ask about the same label and compare evidence from exactly the same build. Phase 1 gives the Web browser and an MCP host a shared read-only view. One process opens one snapshot. Use separate indexes for separate databases. Labels refer to emitted Metamath names. Numeric IDs are local to a snapshot.

## Proof tools in 0.2.1

Web and MCP share ten queries. Fifteen additional stdio tools use the source identified by `index_info.snapshot`. An index retains line endings for exact reconstruction. An older index can be used when the reconstructed SHA-256 matches. Otherwise build a new index. No call can supply a local path, a verifier command or a Python project.

For ordinary proofs use [the same search controls](../src/skfd/skills/proofscaffold-prove/references/optimize.md) with `skfd proof-cost optimize` and `proof_optimize`. Set exactly one of `only` and `prefix`. Use `lock` to preserve a proof body or `protect` to freeze its entire dependency closure. The default `uniform` guard rejects increased premise uses and new axiom support. Compare the candidate with `proof_diff` and verify the database independently.

For the 40-goal [joint search](032-joint-witness-design.en.md), obtain candidates through `witness_scopes`, then pass the three ordered labels and the same four additional goals to `witness_design`. Check the returned digest and the report before appending the suffix to a separate copy of the seed. For a refactor use `proof_extract` followed by `proof_diff` on the resulting database. For a team, `proof_team` prepares packets and checks supplied responses. The host still handles dispatch and the independent release check.

Run `python -m pytest --no-cov tests/feature/test_proof_mcp.py tests/feature/test_proof_optimize.py` for protocol, snapshot, integration and packaging regressions. A missing installation is advisory. A missing or changed page in an existing installation makes the doctor fail and identifies the path in `skill_issues`.

## Build and inspect

```bash
skfd index build set.mm -o target/set.sqlite
skfd harness doctor --index target/set.sqlite
skfd serve --index target/set.sqlite
```

The MCP host runs `skfd mcp --index /absolute/path/to/target/set.sqlite`. The doctor also returns a ready-to-use command and argument array for this interpreter. It checks a real subprocess and bundled instructions. It reports project-local Codex and Claude guide status separately. Installation, permissions, worker assignment and acceptance stay with the host and existing Project 030 workflow.

For a trusted project use `skfd --root /path/to/project index build UNIT`. The driver executes workspace build modules, then links the chosen unit and its dependency closure. Statement origins come from the unit IR. The legacy `skfd serve UNIT` shortcut builds a temporary snapshot. Prebuilt readers never need the project or its Python dependencies. Keep the local Web server on loopback. This phase has no remote MCP endpoint or authentication layer.

The builder checks proof steps with the bundled verifier, stores the ordered mandatory frame, DV restrictions, source lines and optional notes, then publishes SQLite atomically. The CLI resolves active `$[ file.mm $]` directives through the linker before indexing. See `skfd skill show interop` for path boundaries and proof dependencies. The source SHA-256 covers the input or emitted monolith. The snapshot identifier also takes the schema, source name, origins, documentation and embedded wiki text into account. Keep trust in the input separate from database integrity. Use a file digest when exchanging a built database. Reopen readers after rebuilding.

## Three kinds of evidence

| Relation | Construction | Valid interpretation |
| --- | --- | --- |
| Direct dependencies | Distinct assertion labels consumed by a theorem proof, including syntax rules by default | The selected proof used a label at least once. An unused compressed header entry creates no edge. |
| Class implication | A direct statement of the form `|- ( X e. C -> X e. D )` with a class variable, named class constants and no essential or DV requirements | A path records the shortest number of these implication steps. |
| Candidate law | Explicit class memberships from a logical antecedent or essential hypothesis, including conjunctions and the consequent of a conditional hypothesis | A reachable class matches a condition. Other premises, selectors, substitutions and object identity still need checking. |

The recognizer uses set.mm token conventions and earlier nullary class syntax declarations. Other monoliths can have a useful dependency graph and no recognized classes. Query order is deterministic. Both concept searches require a strict `before` label. Exclusions apply only to direct choices. A full snapshot contains proofs, later statements and global counts. A blind benchmark requires a restricted data view.

On the pinned set.mm experiment, select `rngacl` and enable the logical filter. Its actual references are `syl3an1`, `grpcl` and `rnggrp`. Select the recognized `Rng` condition, enter `Grp`, keep `rngacl` as the cutoff and exclude `rnggrp`. The returned steps are `rngabl` and `ablgrp`. Search candidate laws for `grpcld` and inspect its frame. This demonstrates retrieval. To claim a cost reduction one must construct and verify the alternative and charge all connecting steps.

## Reproduction checks

Run `python -m pytest tests/feature/test_knowledge_index.py tests/feature/test_skill_install.py --no-cov` for the focused tests. They cover compressed saved steps, scope, multiple modules, strict cutoffs, replacements with an active reader, Web/MCP equality, malformed input, guide installation and the diagnostic subprocess. No network service or SDK dependency is required to use the CLI.
