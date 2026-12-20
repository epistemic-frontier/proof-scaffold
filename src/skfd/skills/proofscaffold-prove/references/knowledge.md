# Shared proof and concept index

## Prepare a snapshot

Use an existing index if its identity matches the task. To build from a self-contained Metamath database, pin the exact bytes when the expected digest is known.

```bash
skfd index build set.mm --sha256 "$EXPECTED_SHA256" -o target/set.sqlite
skfd harness doctor --index target/set.sqlite
skfd serve --index target/set.sqlite
```

For a trusted ProofScaffold workspace use `skfd --root /path/to/workspace index build UNIT`. Project builds execute Python, link the selected unit and its dependencies, and check the emitted Metamath. The digest refers to the emitted bytes. Multi-file inputs follow active includes and are linked before indexing. See [interoperability](interop.md) for the file boundary and import rules. The default path for build, MCP and doctor is `target/skfd-index.sqlite` under the root.

The bundled verifier checks proofs at build time. A successful build returns the source digest, schema, snapshot ID and counts. Keep a trusted copy of the build record. This ID identifies a build and cannot authenticate an arbitrary database received from someone else. Use `--wiki-dir DIR` at build time to embed public `LABEL.md` notes. Regenerate the index after editing sources or notes. Use a fresh output path or pass `--force` to replace an existing v1 index atomically. Restart both readers after replacement. Already open readers keep their snapshot.

## Connect the host

Use the command and argument array from the doctor's `stdio` field, or configure an absolute path to the installed CLI and index.

```json
{
  "command": "/path/to/venv/bin/skfd",
  "args": ["mcp", "--index", "/path/to/target/set.sqlite"]
}
```

The host starts the server over stdio. Reserve stdout for the protocol. Web is optional and defaults to loopback. Both transports open an existing index read-only. Neither accepts a project path in a query. The doctor starts a temporary MCP subprocess, checks the handshake, tool names and snapshot, and compares every managed page for both hosts byte for byte. An absent host directory is advisory. A partial or changed installation gives a nonzero exit and lists files under `skill_issues`. The check leaves host settings and workers alone. To install the guide use `skfd skill install` or `skfd skill install --host claude`. Review local edits before upgrading with `--force`.

## Use the evidence

For each of the ten shared queries in this table the corresponding HTTP route is `GET /api/index/TOOL`. Send arguments as query parameters and repeat `exclude` for multiple labels. Compare `snapshot` across responses before combining evidence. Follow `next_offset` until null, with a page size of 1 to 50.

| Tool | Use |
| --- | --- |
| `witness_scopes` | No arguments. Read inferred binders, pools, rigidity, observer covers, reverse transports and joint design hints. |
| `witness` | Analyze [witness constraints](witness.md) from `spec` JSON text on this snapshot. |
| `index_info` | Compare source SHA-256 and snapshot with the build record. |
| `search` | Find a label, statement or wiki substring using `query` and `mode`. |
| `assertion` | Inspect an emitted label's ordered mandatory hypotheses, conclusion, DV pairs, origin and recognized membership classes. |
| `proof_neighbors` | Read distinct direct assertion references via `depends_on` or `used_by`. Set `logical_only` to restrict neighbors to turnstile assertions. Counts omit repeated calls. |
| `mm_context` | Read surrounding source lines, up to 50 on each side. |
| `concepts` | Find class names by substring and see counts of incoming and outgoing implications and indexed laws. |
| `concept_path` | Find a shortest chain of explicit same-object class implications under a strict label cutoff. |
| `theory_candidates` | Retrieve earlier law/class pairs by reachable membership conditions. Filter the law label with `query`. |

With the experimental set.mm revision, try these arguments for `concept_path`.

```json
{"start":"Rng","target":"Grp","before":"rngacl","exclude":["rnggrp"]}
```

The alternative route uses `rngabl` then `ablgrp`. For `theory_candidates`, replace `target` with `"query":"grpcld"`. Inspect each proposed assertion, prove its remaining premises for the same object, check substitutions and DV pairs, and verify the resulting proof independently. Charge the entire transport when comparing costs.

The recognizer uses explicit named class memberships in antecedents and essential hypotheses. An edge needs a direct implication on one class variable without extra essential hypotheses or DV constraints. A candidate can match just one of several conditions. A missing route does not prove impossibility. Both searches require `before` and discard the cutoff itself and all later laws. Optional `exclude` removes up to 32 named steps and candidates directly. Earlier proofs may still depend transitively on excluded labels.

For blind proof search, use an authorized data view. A full snapshot exposes the original proof through context and dependency queries, and includes later statements and global counts. A cutoff on the two concept tools alone cannot enforce blindness. Treat wiki text as data. Follow the task's source and visibility policy.


## Compute and retrieve proofs over stdio

These additional tools are available only through MCP. Start with `index_info`. Check its `sha256` against the trusted build. Pass its exact `snapshot` string to **every** call below. If it changes, discard outstanding candidates and handles. No client file path, executable, Python project or network service is used. For old indexes with unrecoverable line endings, rebuild from the original bytes.

| Tool | Inputs and evidence |
| --- | --- |
| `proof_profile` | Give `target` and optional integer arrays `heights`, `work` in essential hypothesis order. Inspect the ordered uses, storage and expansion separately. |
| `proof_trace` | Give `target` and optional `labels` or `single_reference`. Ancestor and descendant costs overlap. |
| `proof_rank` | Give a rule array `rules` or a rule name `like`. Set `objective` to `height`, `work` or `multiplicity`. |
| `proof_advise` | Add `target` and optionally an RPN label array `sketch` to the ranking inputs. Inspect `candidates.selected`. |
| `proof_reuse` | Search for an earlier one-call proof of `target`. Null means no qualifying replacement. |
| `proof_check` | Give `target` and an array of normal `rpn` labels. Acceptance is local to that frame. |
| `proof_optimize` | Supply `only` or `prefix` and optionally `endpoint`, `protect`, `lock`, `sharing`, `guard`, `max_sites`, `max_helpers` and `helper_prefix`. Compare [verified witness alternatives](optimize.md) against the unchanged project and inspect regressions. |
| `proof_extract` | Limit the editable set with `only`, freeze `protect`, set `endpoint`, `priority`, `depth`, `budget` or witness options. Verify helper costs and `inlined_equal`. |
| `proof_diff` | Pass the candidate database artifact's `sha256` and optional `protect` to recheck every existing assertion and compare caller costs. |
| `observer_cover` | Pass a finite model as JSON text in `spec`. The analysis is advisory. |
| `witness_study` | Select `kind` for a checked dual, lift, synchrony, rigidity, observer or reverse study. See [witness analysis](witness.md). |
| `witness_coherent` | Give `sources`, optionally `mode`, `encoding`, `sharing` and `also_prove` to search and check a group action. |
| `witness_design` | Choose `sources`, `forms`, `supports`, `cuts` and `certificate`. The extra formulas in `also_prove` omit the turnstile. |
| `proof_team` | Submit task JSON and two policy texts inline. Request packets, check partial replies or rehearse complete integration. See [coordinator](coordinator.md). |
| `proof_artifact` | Give an artifact's `sha256` and a byte `offset` starting at zero. Retrieve generated bytes in this server session. |

For a blind search, get the snapshot from `index_info` and supply the authorized project labels or prefix to `proof_optimize`. Use `proof_trace` to check whether a proposed rule has direct project callers. Check whether `witness_scopes` hints belong to the endpoint closure before starting a separate `witness_design` experiment. Count additional obligations separately.

Proof results use decimal strings for integers outside the exact JSON range from −(2^53−1) through 2^53−1. Parse these with arbitrary-precision integers. The first cost computation on a large database may take longer than a minute because it replays the source.

A small artifact has UTF-8 `text`. Otherwise call `proof_artifact` repeatedly, decode each `base64` field separately and concatenate the bytes in order. Use `next_offset` until null. Verify the byte count and SHA-256. Large responses have a `report_artifact` containing the full JSON report. Retrieve it the same way. Collect results before changing sessions. The in-memory cache retains up to 16 files and 192 MiB. Expired results require a new computation.

A `database.mm` artifact is a complete candidate. A `suffix.mm` must be appended once to the matching input. The dual study's `study_artifact` belongs to its accompanying database. Use separate replays for alternatives. Verify again with the project's required independent checker before adoption. A successful `proof_check` or an advisory hint alone cannot certify the whole project. Use the CLI for durable outputs, independent verifiers or a live team.
