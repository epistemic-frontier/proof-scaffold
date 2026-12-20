# Three authors, one implication proof

Given `p → q`, `p → r`, and `q → (r → s)`, prove `p → s`.
The [task](task.json) fixes three inference rules in a [verified seed](diamond.source).
Two authors replace legacy reasoning with Hilbert axioms and modus ponens.
A third author can work at the same time using only the public contracts of
their lemmas. The final proof must call **both** lemmas.

| Target | Ordered essential hypotheses | Conclusion | Required calls |
| --- | --- | --- | --- |
| `syl` | `p → q`, `q → r` | `p → r` | `ax-1`, `ax-2`, `mp` |
| `mpd` | `p → q`, `p → (q → r)` | `p → r` | `ax-2`, `mp` |
| `diamond` | `p → q`, `p → r`, `q → (r → s)` | `p → s` | `syl`, `mpd` |

The [export policy](exports.policy) fixes the ordered frames, with no DV
conditions. The [axiom policy](axioms.policy) permits six declarations.
The final dependency audit excludes `old-lift` and `old-dist` from the
transitive closure of every target, even though the declarations remain
available for seed verification.

## Run a team

Use this checkout, Python 3.11 or later and the [pinned verifier](../../.github/actions/install-knife/action.yml).
Activate the environment first. Choose a new path for every run.

```sh
uv sync --locked
. .venv/bin/activate
TASK="$PWD/examples/agent_team/task.json"
KNIFE="$(command -v metamath-knife)"
RUN="$PWD/build/diamond-team"
```

To launch fresh Codex CLI sessions with a configured account, run the
following command. Each attempt sends a theorem packet to the configured
provider and may incur usage charges. A retry includes the previous reply
and the diagnostic. Use only tasks approved for that provider.

```sh
python -m skfd.proof.agent_team "$TASK" --knife "$KNIFE" --out "$RUN" \
  --codex --jobs 3 --attempts 2 --timeout 600
```

Each session receives a prompt in a fresh working directory, with read-only
sandbox settings. The coordinator reads the session ID from the CLI's
`thread.started` event and the candidate from its final message. Auth,
CLI and process errors stop the run. There is no fallback to a saved proof.

For a host with its own subagent tools, use `--host` in place of `--codex`.
Keep the process running and watch its JSON lines. The [coordinator guide](../../src/skfd/skills/proofscaffold-prove/references/coordinator.md)
explains how to dispatch each job and acknowledge a completed file.
A Python harness can instead pass an async `author(assignment)` callback to
[`run_team`](../../src/skfd/proof/agent_team.py). Return a `Reply` with the
host's worker ID and the exact response bytes. The callback should release
its worker on cancellation.

## What a run establishes

`--jobs` bounds concurrent authors. `--timeout` applies to one assignment in
seconds. `--attempts` includes the first submission. An invalid proof gets
a fresh request for that target with its diagnostic. Every candidate starts
from the same pinned seed. The coordinator checks the target, packet binding
and local proof, and refuses a worker ID shared across different targets.
It retains the exact accepted bytes in memory. Host files can be changed
after receipt without substituting a different proof at integration.

The coordinator reloads the manifest and policies, checks the task digest
and uses the ordinary Project 030 integration path. The final directory
appears only after all commits, the release audit, both verifiers and a
byte-identical cold rebuild pass. A combined cycle or a forbidden transitive
dependency ends the run. Inspect `events.jsonl` and `attempts/` before
rerunning with revised assignments.

`final/team.json` binds host attribution and the event log to
`final/handoff.json`. The latter binds the selected packet and reply hashes,
commit order, artifact and verification record. Attribution depends on a
trusted host. These hashes cannot authenticate an author or prove that a
worker made no use of prior examples. Keep the run directory private and
grant workers only the inputs and output path they need.

## Recorded host run and deterministic replay

Three fresh host workers submitted the [three replies](replay/responses)
without being supplied saved solutions. Each passed on its first submission.
The recorded transport was `--host`. The [events](replay/events.jsonl),
[attribution](replay/team.json), [handoff](replay/handoff.json) and
[verification](replay/verification.json) describe that run.

The `syl` author used `ax-1` to lift `q → r` under `p`, then `ax-2` and
detachment. The `mpd` author used `ax-2` and detachment twice. In the
13-label consumer proof, `syl` yields `p → (r → s)` and `mpd` combines that
formula with `p → r`. The three replacements use 40, 26 and 13 RPN labels
respectively, against 13, 13 and 29 in the seed. Eliminating the old
dependencies costs 24 additional labels overall. No speedup is inferred.

To reproduce the delivered bytes without model calls, feed the archived
replies in reverse order. This is a replay of the recorded run.

```sh
REPLIES="$PWD/examples/agent_team/replay/responses"
python -m skfd.proof.agent_handoff integrate "$TASK" \
  "$REPLIES/diamond.json" "$REPLIES/mpd.json" "$REPLIES/syl.json" \
  --knife "$KNIFE" --out "$PWD/build/diamond-replay"
sha256sum build/diamond-replay/artifact.mm
```

The archived replies produce 1,045 bytes with SHA-256
`abd6e550a4c14d24d7c8ee2c61b5cb71c95509748c86282ef04e2a66b62d3e13`.
A fresh team may find a different proof. Compare each new artifact with its
own cold rebuild. Tool hashes and Python versions can vary across hosts.
