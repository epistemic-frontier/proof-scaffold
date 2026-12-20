# Authorship and provenance

[Citation](CITATION.cff) · [Item-level contributions](docs/AI_ATTRIBUTION.md) · [Evidence ledger](docs/provenance.json)

本版对应 0.2.1。重放旧证明时，分别引用当时的验证器、交接工具和打包工具。

## Citable snapshot

**ProofScaffold** · 0.2.1 · [source tree](https://github.com/epistemic-frontier/proof-scaffold/tree/500a99a3d22c95fbcf52997927c2fa9071c32ff8) · 20 December 2026

`500a99a3d22c95fbcf52997927c2fa9071c32ff8`

Cite ProofScaffold 0.2.1 for this release. A project built with earlier tools should cite the actual revisions in its own source manifest. The commits for the packaging tools, coordinator and verifier can differ.

The package descriptor lists Mingli Yuan as author and maintainer. GPL-2.0-only applies to this software under the project metadata.

The CFF commit identifies the source being cited, before the addition of this record. Version numbers come from `pyproject.toml`. Only a recorded release warrants a release date. Mingli Yuan is the proposed bibliographic credit. The contribution ledger preserves additional credits at their documented scope.

## Evidence and limits

The tag `v0.2.1` identifies the core and matching native package versions. The public [release](https://github.com/epistemic-frontier/proof-scaffold/releases/tag/v0.2.1) and the [distribution metadata](https://pypi.org/pypi/proof-scaffold/0.2.1/json) are separate evidence. The ledger lists both main distribution files and the native wheel.

Retain the original seed, ordered premises, accepted responses, protected callers and verifier result. For helper extraction, inline the helpers and compare every changed proof term. If restoration fails, record a new derivation and its parent. A new base requires new packets for any new assignment. Keep the original failed blind transfer outcome even when a later exploratory control succeeds.

## Maintaining the record

1. Keep the original task, raw replies, source commit, statement, mandatory hypotheses and distinct-variable restrictions. Preserve prior credits alongside any new role.
2. For each edit, retain the parent and child hashes, labels, dependency changes and transformation. Check byte equality for a copy, ordered expansion for compression, and inlining for a claimed reversible helper. A matching interface alone supports only a statement comparison.
3. For a package move, record the origin path and commit as well as the receiving unit, version, entry and payload digest. Test consumers separately and keep their installation paths distinct.
4. Record failures as well as successes. Distinguish automated verification, source review and human assessment. Git names, trailers, worker IDs and hashes alone cannot authenticate an author or establish independent review.
5. At release, update the CFF and append a new ledger snapshot after reviewing the previous one. Do not replace historic packets or silently move an earlier claim to the latest commit.

The companion JSON uses SHA-256 on raw files unless a field names tokens. Token digests join whitespace-delimited tokens with a single ASCII space and no trailing newline. Null means unestablished. No part of this ledger is a digital signature.
