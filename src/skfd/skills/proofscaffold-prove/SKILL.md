---
name: proofscaffold-prove
description: Author or shorten a Metamath proof in a pinned database, repair a Project 030 worker reply, or coordinate and audit a batch of theorem edits with ProofScaffold.
---

# Prove a pinned theorem

For an existing Python ProofBuilder project, edit its proof constructor and verify from the project root with `skfd verify path/to/proof.py` for a standalone script, or `skfd verify PROJECT_NAME` for a package build. Reuse the project’s configured logic dependencies and record which verifiers actually ran.

For an existing Metamath database, start with the target label, its public statement and the task's acceptance criteria. For a shortening task, record the original size using the requested metric and count any new helpers by the same rule. The seed and its independently verified digest identify the environment.

Choose the entry point that matches what you received.

- **A database and a target.** Read [Authoring a proof](references/authoring.md) to load visible contracts, derive a formula one rule at a time and check a complete candidate. This path also reads contracts from compressed databases.
- **A worker packet.** Read [Submitting and repairing a candidate](references/worker.md). The response template determines whether you own the whole proof or a window. Keep its bindings and edit only your assigned target.
- **A task manifest or existing replies.** Read [Dispatch, integration and final review](references/coordinator.md). A single author can fill a packet directly. For requested live collaboration, use the host's authorized workers and capture their actual identifiers. Label a run over saved replies as a replay.

Preserve the ordered hypotheses, conclusion and disjoint-variable constraints. When extracting a helper, identify the repeated reasoning it captures and its callers. Keep the proof diff, dependency changes, size measurements and independent verifier records together for the final reviewer. Failed attempts are useful to the author during repair. Surface them in the handoff when they explain an outstanding obligation or affect the result.
