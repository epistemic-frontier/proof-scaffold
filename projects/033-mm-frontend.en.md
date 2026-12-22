# Project 033 · R22 MM front end and shared session inputs

[中文](033-mm-frontend.zh.md) · [Contract 019](../references/019-semantic-kernel.en.md) · [Six phases](033-semantic-kernel.en.md) · [Reproduction](../benchmarks/project033/README.md#r22-mm-front-end-and-shared-input)

23 December 2026 · v0.3.x phase two · base `0d6f52308d28c1451ba1886c3cb648843e11fa49`. The research crate adds an opt-in `frontend` feature. Published packages, CLI, DSL, Builder, linker and independent acceptance programs are unchanged.

**Decision.** Share raw bytes and sites across readers of one input revision. Candidates with the same target, environment and initial proof can also share checked proof checkpoints. Edits, stacks, rollback state and commit eligibility belong to individual sessions. One coordinator owns the workspace and processes commits.

## 1. File plan and events

The [Python adapter](../benchmarks/project033/mm_frontend/__init__.py) uses `IncludeGraph.resolve`. It tries the parent's directory and then the package root. Absolute paths, escapes, symlinks and missing files fail. Each first read freezes a file. Plan identity covers relative paths, raw content digests and ordered include edges with parent, line, written name, child and reuse flag. Replay consumes the recorded requests and checks order, file IDs and completeness without reading paths. The digest identifies the input closure only. Providers, semantic options and proof environments need their own bindings. Capturing several files does not create an atomic filesystem snapshot.

The [Rust front end](../benchmarks/project033/native/src/frontend.rs) takes bytes, a resolver callback and a provisional event sink. An iterative active stack checks for cycles before deduplication and resumes the parent on the same line. The depth control reaches 4,096. Each physical file must be shorter than `u32::MAX` bytes. Offsets are half-open ranges in the original file. Lines start at one. Tests cover CRLF, CR, LF, Unicode whitespace and the extra four C0 separators recognized by Python.

- `Word` includes delimiters, comments and directives. `Comment` distinguishes leading notes from inline comments.
- `Statement` carries the label, opcode, ordered body and location. Only `$a` and `$p` take the last leading description. `Include` preserves repeated edges. A pending description cannot cross a file boundary.
- A sink may publish only after success. Failures have a category, file, raw site and include chain. The binding withholds counts, audit digests and indexes on failure. The standalone Rust entry validates each complete physical file on entry.
- The [PyO3 compatibility path](../benchmarks/project033/native/src/frontend/bridge.rs) calls Python during a valid traversal only for includes and optional audit batches. Two mixed faults exposed first-error differences. With a bad byte 100,000 spaces after an invalid statement or a child request, the Python reader can already have returned the first line. Only on a decode failure, a memory-backed `TextIOWrapper` identifies the visible complete lines. The lexer then raises the original byte error on reaching that boundary. Five near, distant and truncated cases pass. The standalone and hosted profiles intentionally use different read policies here.

## 2. Full input comparisons

The [control](../benchmarks/project033/frontend_bench.py) builds the semantic stream with the existing Python statement reader and checks all original token positions with an independent scanner. It compares counts and SHA-256 of ordered, length-framed records, then replays the frozen plan. Batching digest updates bounds the amount of audit output retained between calls.

| Input | Physical tokens | Expanded statements | Plan digest prefix | R3 findings |
| --- | ---: | ---: | --- | ---: |
| set.mm `4117c0ce` | 6,780,034 | 257,577 | `02408bbd44be` | 975 |
| Before #5436 `9eb2c7bd` | 6,620,293 | 250,573 | `eb2a4fa56c85` | 934 |
| After #5436 `83661b14` | 6,620,344 | 250,578 | `ae6a9f4f50e4` | 933 |
| Nine files from the first input | 6,780,061 | 257,577 | `03f1f71b7268` | Front end only |

All three originals matched across 20,020,671 tokens and 758,728 statements. The generated entry includes eight parts cut at seven `${` boundaries. There are nine edges, one repeated target and a peak depth of nine. Removing physical locations yields the same ordered statement and description digest as the monolith. The nine include directives account for all 27 additional tokens.

The [single-file projection](../benchmarks/project033/native/src/parse/projection.rs) feeds events to the existing scope, proof, ownership and review logic. All three R18 fact digests and R3 normalized report digests match. The legacy note view receives normalized newlines separately. The projection refuses active includes, static errors and incomplete calls. These checks cover the specified relations. Multi-file linking and verification remain separate tasks.

## 3. Shared memory layout

The [source image](../benchmarks/project033/mm_frontend/image.py) uses a sealed Linux memfd. Integers are little-endian. Sizes and offsets are bytes. A reader gets a descriptor, an image digest and the expected plan digest. Names and include edges remain in the coordinator's plan.

| Section | Representation |
| --- | --- |
| 64-byte header | `SKFDSR22`, 32-byte plan digest, file count, statement count and start of the source area. The last three fields are `u64` |
| Directory | Absolute start and length as two `u64` per physical file, then zero padding to a 32-byte boundary |
| Statement table | One allocation in expanded order. Eight `u32` per row give file ID, start, end, line, label end, opcode start, description start and end. Offsets are local to a file. Absent labels and descriptions use zero fields |
| Raw source | Original bytes of each file once in discovery order without gaps |

The first pass supplies the row count. Frozen replay fills one contiguous buffer, then the writer streams the sections into the image. A count mismatch fails. Seals prevent writes, resizing and further seal changes. Attachment validates the seals, digest, plan, directory and extent. Access checks individual rows and file bounds. Controls cover corrupted offsets, missing seals, wrong bindings, revision changes and closing the publishing descriptor. Only selected ranges become Python bytes. Building the image, handing off inputs and checking digests all incur cost.

### Session and commit boundary

[Project 030](../benchmarks/project030/native/shared_worker.py) retains `SKFDCP01`, its 104-byte header binding artifact, environment and proof, and the section directory and five integer arrays from [image_sections](../src/skfd/proof/_packed.py). Shared checkpoints remain an experimental Linux path. Installing the native wheel alone does not distribute mappings.

The [worker exercise](../benchmarks/project033/mm_frontend/workers.py) runs [archived assignments and replies](../examples/agent_team). One `Handoff` provides three target sessions in a [ProofWorkspace](../src/skfd/proof/workspace.py). The host builds an image for each locally checked seed. Four independent processes map one source. Two workers share the same `syl` checkpoint. Each gets only the required descriptors, constructs a private workspace with `Handoff.from_inputs` and rolls back through `apply(commit=False)`. All four reached the packed kernel. The existing API still copies the small normal artifact into `bytes` and scans it. Large proof workspaces may incur substantial private costs.

The host submits the selected responses in reverse order to the original [publish](../src/skfd/proof/agent_handoff.py). The manifest commits `syl → mpd → diamond`. The old sibling attempt and response fail separate version and packet checks. In a second control A and B cite each other. Both candidates pass locally, then the second commit fails the graph check. A checkpoint for another target also fails. Workspace locks operate inside one process. A new source revision gets its own image. Old readers keep their view until the last mapping and descriptor go away.

Cold rebuild, axiom and export policy, mmverify and metamath-knife all passed. The 1,045-byte artifact matched the archived SHA-256 `abd6e550a4c14d24d7c8ee2c61b5cb71c95509748c86282ef04e2a66b62d3e13`. This acceptance evidence covers the three-target task.

## 4. Costs and next experiment

Linux x86-64, AMD EPYC 7763, CPython 3.12.16, Rust 1.93.1 release, PyO3 0.29.0, both released controls at 0.3.0. Four balanced pairs on one logical CPU in one process include input loading, traversal, comments, counting and the language boundary. Audit is off. Speedup is the median of within-pair ratios.

| Traversal | Python median | Rust median | Paired speedup |
| --- | ---: | ---: | ---: |
| Full monolith | 2.087 s | 0.306 s | 6.75× |
| Nine files | 2.087 s | 0.302 s | 6.79× |

The 52,306,702-byte input plus 8,242,464 table bytes and 96 header and directory bytes totals 60,549,262 bytes. Across three separate runs the median capture plus publication time was 0.575 s, with publication alone at 0.317 s. Median attachment across the nine shared readers in the three-worker runs was 48.8 ms including the full digest scan.

| Worker mappings | Aggregate PSS, KiB | Aggregate USS, KiB |
| --- | ---: | ---: |
| One read-only | 59,132 | 59,132 |
| Three read-only | 59,130 | 0 |
| Three with every page privately copied | 177,396 | 177,396 |

All workers remain mapped together after the publisher unmaps. The control checks every line, label and opcode against Python. Workers sample identical raw ranges. The table sums only the source mapping in each worker's `smaps`. KiB rounding explains small differences. All three runs gave the same values. Sharing saved about two thirds of mapping PSS. Interpreter, session, proof checkpoint and host costs are separate. These experiments do not measure full lint speedup, group peak memory or Windows and macOS mapping behavior.

**R23 proposal.** Compare ordered native and Builder unit IR, interleaved hypotheses and scope. Store read-only bindings and assertion relationships in contiguous ranges addressed by offsets. Measure construction, attachment and the private increment for first and additional sessions separately. Keep full proof contexts distinct and retain commit checks. Replay #5436 edits, undo and sustained cycles with old readers alive. Current evidence supports sharing repeated input reads. A one-shot command can still use the streaming path.

Mingli Yuan specified the direction, release scope and multi-session requirements. Codex implemented the prototype, ran experiments and drafted this record. Human review is pending.
