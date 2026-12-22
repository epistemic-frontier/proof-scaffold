# AI attribution and contribution evidence

[Citation](../CITATION.cff) · [Provenance](../AUTHORSHIP_AND_PROVENANCE.md) · [Machine-readable ledger](provenance.json)

逐项区分研究构思、证明、工具、审查和机检。宿主标识只用于回查任务。作者身份、模型版本和独立审稿须另有证据。

Each question below is an editorial summary of the documented objective. The sources do not establish first utterance dates. “Codex” is a disclosed tool or Git credit. No underlying model version is inferred. Each result is limited to its cited artifact.

## Contribution records

### PS01 · How can Python and Metamath units be installed together?

The 0.1.0 release adds installation, lint and format. The store hashes file paths and contents.

Mingli Yuan is the declared software author and maintainer. No item-specific AI attribution was located for this implementation. Installation identifies a payload. Its interpretation requires a separate check.

[5f9c943f](https://github.com/epistemic-frontier/proof-scaffold/commit/5f9c943fc86c7a346346187b9acb51f4680476cc) · [e8b4ba7e](https://github.com/epistemic-frontier/proof-scaffold/commit/e8b4ba7ebd5907c1752fb1318c33c3eb37cb7ab9) · [e1a59c2d](https://github.com/epistemic-frontier/proof-scaffold/commit/e1a59c2d5e677a918efcdc25993114df4a018fbd) · [PR #105](https://github.com/epistemic-frontier/proof-scaffold/pull/105) · [pyproject.toml](../pyproject.toml) · [store.py](../src/skfd/interop/store.py) · [test_interop.py](../tests/feature/test_interop.py)

### PS02 · How does the host accept a proof?

The coordinator records assignments, host labels and selected response bytes. The theorem projects pin the transport at c107bef.

The 9c28841 trailer credits Codex. Host labels record the assignment. Live dispatch, replay and an MCP preview differ. None of them authenticates a worker solely by its name.

[9c288410](https://github.com/epistemic-frontier/proof-scaffold/commit/9c28841018d3eee4ba957065ba70034137726ca7) · [c107bef3](https://github.com/epistemic-frontier/proof-scaffold/commit/c107bef31f371da78866008bbfc2db3f52bf8ce7) · [1f4a730b](https://github.com/epistemic-frontier/proof-scaffold/commit/1f4a730b076bf77e7dde6e74e6ff41d83f0a7d1e) · [PR #108](https://github.com/epistemic-frontier/proof-scaffold/pull/108) · [agent_team.py](../src/skfd/proof/agent_team.py) · [coordinator.md](../src/skfd/skills/proofscaffold-prove/references/coordinator.md) · [test_agent_team.py](../tests/feature/test_agent_team.py)

### PS03 · Can bounded search recover missing contracts?

The budget-two catalog retained 98 contracts and found one plan for diamond.

Commit caab7e0 credits Codex. The pilot example was known to its designer. Evidence covers the restricted rule menu. The blind transfer test is a separate experiment.

[caab7e0a](https://github.com/epistemic-frontier/proof-scaffold/commit/caab7e0aa2574e5cf956a3b28bdc590679b2da31) · [PR #108](https://github.com/epistemic-frontier/proof-scaffold/pull/108) · [README.md](../benchmarks/project030/discovery/README.md) · [lemma_discovery.py](../benchmarks/project030/lemma_discovery.py) · [test_lemma_discovery.py](../tests/feature/test_lemma_discovery.py)

### PS04 · Does the frozen lemma transfer to B?

The primary prediction had zero plans. Adding both pilot rules yielded one exploratory plan after the freeze.

The four commits credit Codex. The host reported the roles blind_setter, blind_planner and blind_prover. Retain the primary failure. Disclosure order relies on host coordination and shared filesystem access.

[af804f77](https://github.com/epistemic-frontier/proof-scaffold/commit/af804f774a4b5436ba59aa164a2b70793e6069c0) · [18469e89](https://github.com/epistemic-frontier/proof-scaffold/commit/18469e89fe4bee6e90f43af96817f79bbd86a5d9) · [017c4ba6](https://github.com/epistemic-frontier/proof-scaffold/commit/017c4ba6c5bc301c6b31aae79ada8031e4ac0b1c) · [c107bef3](https://github.com/epistemic-frontier/proof-scaffold/commit/c107bef31f371da78866008bbfc2db3f52bf8ce7) · [PR #108](https://github.com/epistemic-frontier/proof-scaffold/pull/108) · [README.md](../benchmarks/project030/blind/README.md) · [prediction.json](../benchmarks/project030/blind/prediction.json) · [diagnosis.json](../benchmarks/project030/blind/diagnosis.json) · [reveal.json](../benchmarks/project030/blind/reveal.json) · [test_blind_trial.py](../tests/feature/test_blind_trial.py)

### PS05 · Which repeated derivations can be shared?

The extractor charges helper declarations and calls, then restores edited terms by inlining. Multiplicity counts stored and unfolded uses separately.

The revisions identify the changes. No per-helper author or model is established here. Smaller storage does not imply less logical work. Restoration must be checked per edit.

[46b1f4ca](https://github.com/epistemic-frontier/proof-scaffold/commit/46b1f4ca7951e2db95d2df5f903c3c98f66e23e5) · [8e730222](https://github.com/epistemic-frontier/proof-scaffold/commit/8e73022227f3b4e6d51dbda433b4b7d752c18a99) · [73f1d1ae](https://github.com/epistemic-frontier/proof-scaffold/commit/73f1d1ae989c838f69b9fb32e884c0d501a9edf7) · [PR #106](https://github.com/epistemic-frontier/proof-scaffold/pull/106) · [032-lemma-extraction.en.md](../projects/032-lemma-extraction.en.md) · [multiplicity.py](../src/skfd/proof/multiplicity.py) · [test_lemma_extraction.py](../tests/feature/test_lemma_extraction.py) · [test_multiplicity.py](../tests/feature/test_multiplicity.py)

### PS06 · Which witnesses may be shared under the original quantifiers?

Finite lifts track compatibility. Scope inference distinguishes changing segment weights from a common midpoint. Joint design varies witnesses, rules and lemmas.

The quantifier study credits Mingli Yuan with the question and direction and OpenAI Codex with derivation, implementation and checks. Two later commits credit Codex. The finite domains and grammar restrict the result. A missed sample can remain unknown.

[af11bac2](https://github.com/epistemic-frontier/proof-scaffold/commit/af11bac2d7f7a24725d44951b499862d4f859240) · [76f88d54](https://github.com/epistemic-frontier/proof-scaffold/commit/76f88d54142796d6da43b75612f326593234923a) · [c75c7b08](https://github.com/epistemic-frontier/proof-scaffold/commit/c75c7b0893d6dc14b766d9f33787b2f14cc9ee7b) · [b8f23874](https://github.com/epistemic-frontier/proof-scaffold/commit/b8f23874a44b2e86853a5393e897366f22309730) · [ca4164df](https://github.com/epistemic-frontier/proof-scaffold/commit/ca4164df68f3158027d2fa08ea53f6ab1cda993c) · [PR #107](https://github.com/epistemic-frontier/proof-scaffold/pull/107) · [032-quantifier-scopes.en.md](../projects/032-quantifier-scopes.en.md) · [032-witness-tower.en.md](../projects/032-witness-tower.en.md) · [032-joint-witness-design.en.md](../projects/032-joint-witness-design.en.md) · [test_witness_tower.py](../tests/feature/test_witness_tower.py) · [test_scope_discovery.py](../tests/feature/test_scope_discovery.py)

### PS07 · Can MCP expose the same checked transformations?

Release 0.2.0 added proof tools and guides. Follow-up changes preserved exact large costs.

Both the implementation and follow-up commit credit Codex. A preview cannot replace the host release checks.

[e0925b90](https://github.com/epistemic-frontier/proof-scaffold/commit/e0925b90bb0e4c0ca51ed419915736e77fe222a4) · [34637e11](https://github.com/epistemic-frontier/proof-scaffold/commit/34637e114308b961d75b9c41de9e9084ef786126) · [dd029959](https://github.com/epistemic-frontier/proof-scaffold/commit/dd0299592bb0d18fcdb4cd55c601eacf2b3076ec) · [PR #109](https://github.com/epistemic-frontier/proof-scaffold/pull/109) · [coordinator.md](../src/skfd/skills/proofscaffold-prove/references/coordinator.md) · [test_proof_mcp.py](../tests/feature/test_proof_mcp.py) · [test_skill_install.py](../tests/feature/test_skill_install.py)

### PS08 · Can the optimizer propose candidates under fixed proof constraints?

Version 0.2.1 added bounded search with ten controls, replay and CLI/MCP parity tests on ordinary RPN.

The release and PR record the implementation. The products named in installation guides do not establish authorship. No global optimality guarantee. Compressed proofs use the extraction path.

[e4f28ef3](https://github.com/epistemic-frontier/proof-scaffold/commit/e4f28ef3171cd376fa078b9365cae02f0733af4b) · [500a99a3](https://github.com/epistemic-frontier/proof-scaffold/commit/500a99a3d22c95fbcf52997927c2fa9071c32ff8) · [PR #110](https://github.com/epistemic-frontier/proof-scaffold/pull/110) · [optimize.py](../src/skfd/proof/optimize.py) · [test_proof_optimize.py](../tests/feature/test_proof_optimize.py) · [optimize.md](../src/skfd/skills/proofscaffold-prove/references/optimize.md)

### PS09 · Which checks are separate from proof generation?

PR 110 reports independent verification of both examples. The repository supplies a pinned external verifier workflow and regression tests.

These sources identify tools and reported tests. They do not identify an independent human reviewer. The PR report and the local audit run are separate observations.

[e4f28ef3](https://github.com/epistemic-frontier/proof-scaffold/commit/e4f28ef3171cd376fa078b9365cae02f0733af4b) · [500a99a3](https://github.com/epistemic-frontier/proof-scaffold/commit/500a99a3d22c95fbcf52997927c2fa9071c32ff8) · [PR #110](https://github.com/epistemic-frontier/proof-scaffold/pull/110) · [ci.yml](../.github/workflows/ci.yml) · [action.yml](../.github/actions/install-knife/action.yml) · [test_proof_optimize.py](../tests/feature/test_proof_optimize.py)

### PS10 · Which artifacts belong to 0.2.1?

The tag, GitHub release, PyPI wheel, sdist and optional native wheel are pinned separately. All 194 files under skfd/ in the Python wheel match tagged src/skfd/ files.

The distribution metadata names Mingli Yuan. No individual AI attribution follows from a release job. The native digest identifies downloaded bytes. Reproducible native compilation was outside this check.

[500a99a3](https://github.com/epistemic-frontier/proof-scaffold/commit/500a99a3d22c95fbcf52997927c2fa9071c32ff8) · [PR #110](https://github.com/epistemic-frontier/proof-scaffold/pull/110) · [External source](https://pypi.org/project/proof-scaffold/0.2.1/) · [release.yml](../.github/workflows/release.yml) · [RELEASE.md](../RELEASE.md) · [pyproject.toml](../pyproject.toml) · [pyproject.toml](../benchmarks/project030/native/pyproject.toml)

### PS11 · Which pre-submission checks can share the same Metamath facts?

Project 033 adds eight deterministic review rules, package advice and incremental analysis. The optional Rust session reuses statement blocks for one UTF-8 file across edits and undo.

Mingli Yuan directed the review, cache and Rust studies. OpenAI Codex implemented and tested the changes. Findings do not certify a proof. Project configuration, package rules and active includes use the Python review path.

[PR #115](https://github.com/epistemic-frontier/proof-scaffold/pull/115) · [018-deterministic-review.en.md](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/references/018-deterministic-review.en.md) · [033-memory-layout.en.md](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/projects/033-memory-layout.en.md) · [analysis.md](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/docs/analysis.md) · [resident.rs](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/benchmarks/project033/native/src/parse/resident.rs)

### PS12 · What was shipped in 0.3.0?

The release contains a Python wheel, sdist and three cp311-abi3 companion wheels. All 213 skfd files in both core archives match the tag. All five PyPI file digests were checked after download.

Mingli Yuan selected the release and platform strategy. OpenAI Codex implemented the workflow, acceptance checks and artifact comparison. Linux x86-64 uses cargo-zigbuild. Apple Silicon and Windows x64 use native builders. File comparisons do not establish reproducible native compilation.

[PR #116](https://github.com/epistemic-frontier/proof-scaffold/pull/116) · [PR #117](https://github.com/epistemic-frontier/proof-scaffold/pull/117) · [release.yml](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/.github/workflows/release.yml) · [action.yml](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/.github/actions/build-native/action.yml) · [release_check.py](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/tests/distribution/release_check.py) · [check-native.sh](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/tests/distribution/check-native.sh) · [Publishing run](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51093534268)

The [first main build](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51092151236/job/157765181533) failed during argument expansion in Bash 3.2 before tagging. PR #117 corrected it. Hosted runner capacity delayed the release. The [successful Apple Silicon job](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51093534268/job/157795075148) exercised the installed wheel on CPython 3.11 and 3.15.

### PS13 · Which semantics does the 0.3.1 kernel share?

A single extension provides ordered source analysis, unit and link operations, review, replay and editable checks. The bundled kernel handles eligible single-file JSON reviews. Three workers reproduced the R25 accepted bytes and rejected stale replies and a competing commit.

Mingli Yuan set the six-stage scope and required support for multi-agent sessions with shared memory. OpenAI Codex implemented the Rust and Python changes, differential controls and measurements. The MM front-end and link adapters remain experimental. Python retains project and include resolution and coordinates the sessions. Review output alone cannot establish proof validity.

[PR #119](https://github.com/epistemic-frontier/proof-scaffold/pull/119) · [019-semantic-kernel.en.md](https://github.com/epistemic-frontier/proof-scaffold/blob/d4f76570eedcb0c8b1025de8888b74eb54f2bb68/references/019-semantic-kernel.en.md) · [033-kernel-integration.en.md](https://github.com/epistemic-frontier/proof-scaffold/blob/d4f76570eedcb0c8b1025de8888b74eb54f2bb68/projects/033-kernel-integration.en.md) · [kernel.py](https://github.com/epistemic-frontier/proof-scaffold/blob/d4f76570eedcb0c8b1025de8888b74eb54f2bb68/src/skfd/kernel.py)

### PS14 · Which installations were checked for 0.3.1?

Three platform wheels, one portable wheel, one source archive and three companion wheels were published. All eight downloads matched the PyPI SHA-256 digests. The 217 package files in the universal wheel and source archive matched the tag. Each platform wheel matched the portable payload and the corresponding native build.

Mingli Yuan selected default native installation with a portable fallback. OpenAI Codex implemented the release gates and checked hosted builds, upgrades, rollback and published artifacts. Linux x86-64, Apple Silicon and Windows x64 builders tested installation and rollback on standard CPython 3.11 and 3.15. Other target checks cover wheel selection only. The comparisons do not establish reproducible native compilation.

[PR #119](https://github.com/epistemic-frontier/proof-scaffold/pull/119) · [Rehearsal](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51154527061) · [Publishing run](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51156093101) · [ubuntu-24.04](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51156093101/job/157989333813) · [macos-26](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51156093101/job/158046553848) · [windows-2025](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51156093101/job/157989333712) · [release_check.py](https://github.com/epistemic-frontier/proof-scaffold/blob/d4f76570eedcb0c8b1025de8888b74eb54f2bb68/tests/distribution/release_check.py)

Earlier attempts waited for macOS runner capacity. The [first unassigned job](https://github.com/epistemic-frontier/proof-scaffold/actions/runs/51156093101/job/157989333671) ended before any build steps. Retrying the macOS job preserved the same commit and the successful Windows and Linux builds.

The first pip lookup saw versions through 0.3.0. A fresh lookup found all four 0.3.1 core wheels. Fresh Linux CPython 3.11 and 3.15 installs selected the bundled kernel without the extra. Both reproduced the 975 findings and normalized R3 output digest on the pinned `set.mm`.

## This record

OpenAI Codex prepared this candidate metadata, compared the source artifacts and ran local checks on 20 December 2026. The request came from Mingli Yuan. This later work is separate from the historical contributions. No approval of this draft by the named contributor is assumed.

On 22 December 2026, OpenAI Codex appended the 0.3.0 snapshot after checking the published files and tagged sources. The previous ledger is [preserved at the release commit](https://github.com/epistemic-frontier/proof-scaffold/blob/342739c51f8aa4b603fb14473857f78f84ef3318/docs/provenance.json).

On 23 December 2026 (Asia/Shanghai), OpenAI Codex appended the 0.3.1 record after verifying the published files. The [0.3.0 ledger](https://github.com/epistemic-frontier/proof-scaffold/blob/d4f76570eedcb0c8b1025de8888b74eb54f2bb68/docs/provenance.json) remains available at the 0.3.1 tag.
