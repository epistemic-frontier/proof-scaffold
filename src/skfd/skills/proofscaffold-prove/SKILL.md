---
name: proofscaffold-prove
description: Use ProofScaffold and skfd to write or shorten Metamath proofs, install and link .mm and Python units, query proof indexes, check RPN, compare premise costs, design witness lifts and retrieve verified Metamath candidates via MCP, check the agent harness, compare proof costs, reuse or automatically extract lemmas, audit refactoring across callers, or coordinate and repair Project 030 worker replies.
---

# Write and refactor checked Metamath proofs

For an existing Python ProofBuilder project, edit its proof constructor and verify from the project root with `skfd verify path/to/proof.py` for a standalone script, or `skfd verify PROJECT_NAME` for a package build. Reuse the project’s configured logic dependencies and record which verifiers actually ran.

For an existing Metamath database, start with the target label, its public statement and the task's acceptance criteria. For a shortening task, record the original size using the requested metric and count any new helpers by the same rule. The seed and its independently verified digest identify the environment.

When a ProofScaffold MCP server is available, call `index_info` and inspect the advertised tools. Follow [the MCP workflow](references/knowledge.md) to obtain evidence, candidate proofs and their verification reports without editing the project. Use [witness analysis](references/witness.md) to choose between scope inference, coherent lifts and joint expression search. Keep old proof statements fixed when judging a shortening claim. Return the exact proof bytes or a verified diff when the assignment asks for a proof.

Choose the entry point that matches the task. For a worker packet or manifest, read the assigned protocol first. A cost suggestion cannot expand the assignment.

- **A database and a target.** Read [Authoring a proof](references/authoring.md) to load visible contracts, derive a formula one rule at a time and check a complete candidate. This path also reads contracts from compressed databases.
- **Check or format source files.** Read [Lint and formatting](references/style.md) for static checks, safe previews, formatting and the final verification step.
- **Use Python and Metamath together.** Read [Installation and interoperability](references/interop.md) for `SKFD_PATH`, multi-file imports, explicit exports, scope and verification.
- **Inspect dependencies or find relevant mathematics.** Read [Shared index, MCP and harness](references/knowledge.md). Use `skfd harness doctor` to check the local setup. Keep direct proof references separate from class implications and suggested laws. In a blind task use only the information permitted by the benchmark.
- **Optimize a project with no candidate list.** Follow [Witness search on existing proofs](references/optimize.md). Use `proof_optimize` with the project scope and endpoint. Compare the no-sharing run with the joint run, including the cost of each new definition. Report extra study goals separately.
- **Choose a rule, shorten a proof or audit a change.** Read [Proof costs and reuse](references/proof-cost.md). Use `skfd proof-cost trace` to find repeated calls from the endpoint. Compare allowed rules at the actual premise costs, including the multiplicity of each input. Try an earlier lemma before introducing a new one. Check effects on callers, including those whose text did not change.
- **Compare witness paths.** Read [Witness constraints](references/witness.md) for reversible transports, exact two-weight tests, failed lifts, scope and negative rule selection. Keep the underlying Metamath checks in place.
- **Extract lemmas from repeated reasoning.** Read [Automatic lemma extraction](references/extract.md). Preview with `skfd proof-cost extract` before writing a new file. Use `--priority multiplicity` to expose duplicated premises or `--max-premise-uses 1` for single-use interfaces. Require a net gain after charging definitions and calls, and exact restoration by inlining. Report an empty result when no candidate qualifies.
- **A worker packet.** Read [Submitting and repairing a candidate](references/worker.md). The response template determines whether you own the whole proof or a window. Keep its bindings and edit only your assigned target.
- **A task manifest or existing replies.** Read [Dispatch, integration and final review](references/coordinator.md). A single author can fill a packet directly. For requested live collaboration, use the host's authorized workers and capture their actual identifiers. Label a run over saved replies as a replay.

Keep the starting formulas, ordered hypotheses, conclusion and disjoint-variable conditions fixed. Count every logical step needed for reassociation and exchange. Distinguish stored size from expanded work and height. Deliver the proof diff, helper interfaces and callers, dependency changes, measurements and independent verifier records. Report any unresolved obligation.

If a reference is missing, use `skfd skill list` and `skfd skill show TOPIC` from the same Python environment. Check that the bundled version matches the task before using it.
