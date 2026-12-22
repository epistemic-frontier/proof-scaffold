# Project 033 · R25 proof operations for review and local checking

[中文](033-proof-operations.zh.md) · [Semantic contract 019](../references/019-semantic-kernel.en.md) · [Roadmap](033-semantic-kernel.en.md) · [R24](033-link-planning.en.md) · [Reproduction](../benchmarks/project033/README.md#r25-proof-operations-and-local-replay)

2026-12-23 · v0.3.x stage five · base `0e4dfa3a11efaa083565f5ebad30cec9a8e0d5a2`.

**Decision.** Share the proof walker and the integer formula evaluator in Rust.
Review projects calls. Checking needs ordered operations, a formula stack and
saved values. Equal review bytes do not authorize reuse of a proof verdict.
For local edits, the amount of data sent before the first possible checkpoint
match can determine whether suffix reuse saves any time.

## 1. Two pairs of proofs with identical reports

Take the first 476 and 733 lines of the pinned `set.mm`. Both prefixes close
their scopes. Change only the compressed code of the last theorem in each
copy. Use the same path and target within a pair. Python with configured
decoding and the Rust single-file reviewer agree on every report. The full
target report stays byte-identical within each pair. Local replay, mmverify
and metamath-knife accept both originals and reject both mutations.

| Target | Original → mutation | Direct calls in both | First failure in the mutation |
| --- | --- | --- | --- |
| `idi` | `B` → `A` | Empty | Line 474, expected `\|- ph` and got `wff ph` at the end |
| `mp2` | `BCEABCGDFHH` → `CBEABCGDFHH` | `wi` once, `ax-mp` twice | Line 732, last `H`, essential of `ax-mp` expected `\|- ch` and got `\|- ps` |

In the second example the operation starts at byte 32,601 in the source,
offset 10 in the code, both zero-based. The first two letters change.
The last operation exposes the contradiction. Visibility still depends
on the written references. A check cache must bind both environment and
proof content. The [controls](../benchmarks/project033/operation_controls.py)
exercise all four inputs.

## 2. What the consumers share

- The [walker](../benchmarks/project033/native/src/operations.rs) puts mandatory hypotheses in order before the table, retaining duplicates and unused slots. It streams `Named`, `Save` and `Recall`. Locations count ordinary tokens or bytes in joined compressed code. A multi-letter index can span tokens and keeps its starting byte. Check overflow, bounds, truncation and save placement. MM006 still checks grammar separately. A syntactically valid unknown slot makes the entire call relation unavailable.
- [Review](../benchmarks/project033/native/src/parse.rs) counts assertion calls in first-use order. Hypotheses, saves and recalls contribute no calls. R24 browser edges deduplicate assertions from the same walk. All written table entries still affect link order. Queries cannot use a partial closure after a decode failure.
- The existing PackedKernel, editable windows and native file checks share [integer execution](../benchmarks/project033/native/src/evaluate.rs). Collect all floating substitutions in frame order, then check essentials and every required cross-pair of variables against active disjointness. Leave operands intact on failure. Require the goal alone at the end. Native input uses the frozen R22 closure and the live R23 scope. Each proof has a private stack and saved values. No full proof expansion is needed. Operation sites map back to input files, lines and byte ranges.
- Python retains package configuration, providers, visibility, rule selection and reports. The research context `selected()` batches resolved slots and compressed code for uncached collection. Flush after reaching 128 proofs or 32,768 combined slots and code characters. Keep a proof whole. Preserve first-error order, including invalid characters and unfinished indices. Disk-cache paths remain separate.
- The private wheel exposes the new entries through `operations,python`. Project 030 now depends on the same-tree `rpn` feature of Project 033 even for plain builds. Public extension signatures, dispatch conditions, CLI defaults and release versions stay unchanged. The legacy string checker and independent verifiers remain separate.

## 3. Complete inputs

Linux x86-64, CPython 3.12.16, rustc 1.93.1, release builds,
`PYTHONHASHSEED=7`, glibc mmap threshold 131,072 bytes. Each row is a
single serial observation. Time covers capture and local replay inside
a fresh process. Interpreter startup, audit projection and independent
acceptance are outside this interval. Linux `VmHWM` includes the Python
host. A separate process exports the audit rows.

| Input | Proofs | Operations | Assertion calls | Capture and check, s | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| set.mm | 48,618 | 11,019,622 | 3,754,853 | 3.460 | 211.0 |
| Before #5436 | 47,673 | 10,768,893 | 3,663,633 | 3.369 | 208.6 |
| After #5436 | 47,673 | 10,769,069 | 3,663,676 | 3.059 | 208.6 |
| Same set.mm across nine files | 48,618 | 11,019,622 | 3,754,853 | 3.323 | 209.6 |

The full input has 6,225,825 named operations, 1,064,310 saves and
3,729,487 recalls. Maximum stack depth is 382 and the largest saved table
has 947 values. Capture took 0.297 s. Parsing, scope construction and replay
took 3.163 s. The before and after times alone establish no performance trend.

Two passes used the R24 and current executables respectively. Every `P` row
matched in target, encoding, original references, call order and counts.
Complete fact hashes matched R18. The proof-row SHA-256 for set.mm is
`4d883d00a38de2871f4e5cfd5edd2e16bd3b803226d8210b42d7ce1b2cb0d968`.
The split case checks the include closure and uses the original monolith
for review and external verification. Both independent verifiers accepted
each of the three distinct monoliths with the same digest before and after.

The first offline repeat ran external verification after large reports.
The third mmverify process received SIGKILL. That exit establishes neither
proof rejection nor the cause of termination. The harness now finishes
both checks on each monolith before allocating reports and traces. The
verifiers and inputs are unchanged. An interruption yields no partial success.

### Complete review commands

Each path starts a fresh process and collects all JSON from the same input
path. Single observations indicate scale only. The standalone program has
a narrower single-file domain. Exit status and raw bytes agreed within a task.
Path-normalized reports matched R3.

| Task | Findings | Python CLI, s | CLI with batch decoding, s | Rust standalone, s |
| --- | ---: | ---: | ---: | ---: |
| Default review | 975 | 17.94 | 14.76 | 1.15 |
| Add targets `f1resrcmplf1d` and `idi` | 51,429 | 19.44 | 17.56 | 2.03 |

The configured path processed 48,618 proofs in 681 batches in each task.
Installed fixture packages exercise RV001–RV008 individually, qualified
and unqualified calls, unused slots, conflicts and ignores with full output
and exit comparison. Before and after #5436 there were 934 and 933 findings.
The 103 small cases, 11 full versus resident controls and 33 revisions
covering 16 edit and undo cycles passed. The latter match R23 in report,
fact digests and reuse counts. The first edit and undo reused analysis of
47,183 and 47,184 proofs respectively. Only lint facts were measured across
33 revisions. Native proof replay checked each complete input separately.

## 4. Editing and sessions

The [adapter](../benchmarks/project033/mm_frontend/operations.py) uses
`ProofSession`, `Attempt` and the existing integer frame construction. One
attempt binds an immutable environment and releases it on commit or rollback.
Rust executes ordinary RPN steps, typed and untyped holes, budgets and
checkpoint comparisons. A match requires an unchanged tail, full stack
equality and the same open flag. Encode only to the first eligible checkpoint.
On a miss, batch the remainder within the caller's budget and combine the
step counts. Cross-snapshot cache hits still bind environment and proof
fingerprints. Coordination retains graph and policy checks.

The synthetic inputs switch between two equivalent unary rules at step 3.
Both seeds passed independent verification. After a warmup, rotate the
implementation order across 15 rounds. Each round checks the seed, first
edit, undo and 16 alternating edits. These are medians of the 240 later
edits in microseconds, including modification and checking. Compare all
19 outcomes including diagnostics, counts and proof fingerprints.

| Input and suffix reuse | Python | Existing dispatch | Eager Rust | Checkpoint first |
| --- | ---: | ---: | ---: | ---: |
| 33 steps, on | 50.73 | 52.02 | 17.71 | 17.98 |
| 4,097 steps, off | 5,921.79 | 5,799.56 | Same path | 820.87 |
| 4,097 steps, on | 124.55 | 126.44 | 570.45 | 63.03 |

With suffix reuse the long case rechecks only 64 steps. Eager encoding
was slower than Python. Limiting transmission was about 9 times faster
than eager encoding and twice as fast as Python. First edit and undo took
70.50 and 68.86 µs. With reuse off, the existing first edit took 827.35 µs
versus 999.79 µs on the new path. Existing dispatch took the native route
only on the first edit. The new path ran all 19 checks in Rust. The short
case offers no early exit. Real large-proof edit times remain open.

- Each prefix policy has 160 seeded edits. Compare zero, small and unlimited budgets, points, suffixes and proof hashes. A one-step insertion sends 65 steps and reuses 194. A typed hole with the same formula blocks convergence. A 70-step budget crosses the comparison point and resumption still yields open. Changing active disjointness alone invalidates a cache hit.
- Three processes read sealed, contiguous R23 unit and R24 link images. Frame conversion, mutable stacks and attempts stay private. Old readers retain their pages after replacement. The coordinator refused three stale replies and one stale commit, then committed in order `syl → mpd → diamond`. A fresh build, export and axiom policies and both verifiers agreed. The final digest matches R24 at `9bb56605b450e447d42cd02b1a5d9e1c16079030e29dd3545bc1db7a2db63754`.

## 5. Gates and next decision

23 new tests. With the extensions 1,350 Python tests passed. Seven ran
from a temporary copy with the available GNU time path. The other 1,343
reached 91.43% coverage with two existing generic-hypothesis warnings.
170 related tests passed both without extensions and under explicit
selection. Subprocesses need their own selection. Rust passed 40 tests
with operations and 14 default library tests. Ruff, mypy, both rustfmt
checks and Project 033 all-feature Clippy passed. Three existing Project 030
interfaces still trigger Clippy argument-count warnings. These suites overlap.

R26 should test version and capability negotiation, independent installation,
fallback, rollback and real platform builds. Prioritize whole requests for
self-contained inputs before transfer of package configuration and shared
frames. Retain dispatch defaults pending real edits, peaks and compatibility.
The window budget limits ordinary steps only. File replay has no bound on
formula expansion and no across-edit checkpoint for compressed saved values.
Local success cannot authorize a release.
