---
name: proofscaffold-prove
description: Coordinate worker proofs or replay existing replies for pinned Metamath theorem edits using the Project 030 file handoff.
---

Use the Project 030 interpreter throughout. The coordinator owns the seed,
task, approval policies and release directory. Each assigned worker owns a
single reply. For the two-target exercise and shell commands, read
`examples/agent_handoff/README.md` in the ProofScaffold checkout.

1. Dispatch the task to a new directory. Both independent verifiers must
   accept the seed before the coordinator issues packets.
2. For a requested live collaboration, use the host's authorized worker
   facility. Give each worker its target's packet, the task and interpreter
   paths, and a distinct reply path. A caller may use a helper's pinned
   contract while another worker edits that helper. Record actual thread or
   job identifiers separately. For a replay, use the supplied replies and
   report the run as a replay.
3. Ask each worker to fill the packet's response template with normal RPN
   labels and run `check`. On rejection, return the diagnostic to that worker.
   A successful local check is provisional. If a binding changes, redispatch.
4. Integrate one response per target. The manifest's commit order governs
   integration. Report a failed obligation to its owner. On success, retain
   the final directory, the task and its inputs. Use the assignment hashes
   to match replies to host logs. Proof Lab owns task admission and semantic
   evidence.

For a windowed packet, preserve the original proof hash and put the edit
inside the template's half-open range. Send successive candidates to one
`check-stream TASK TARGET` process to reuse the pinned proof's checkpoints.
Submit each edit against the original seed. Return the selected reply file
for integration.
