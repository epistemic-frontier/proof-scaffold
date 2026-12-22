# Project 033 · R23 ordered units, scopes and shared sessions

[中文](033-unit-ir.zh.md) · [Contract 019](../references/019-semantic-kernel.en.md) · [Six phases](033-semantic-kernel.en.md) · [R22](033-mm-frontend.en.md) · [Reproduction](../benchmarks/project033/README.md#r23-ordered-units-and-shared-sessions)

2026-12-23 · v0.3.x phase three · Base `de1a924675ef54bbff5f9beb7ce0aa5fa7a275b6`. The private research crate gates the experiment behind `unit`. Released APIs, the CLI, the linker, workspace commits and independent acceptance retain their existing boundaries.

**Decision.** Use one Rust algorithm for declaration order, binding lifetimes and disjointness projection. Each assertion needs both its public ordered frame and a way to reconstruct the full local checking context. Share the read-only image across processes. A reader can reuse immutable environments while other sessions hold them. Each session owns its candidate changes.

## 1. Two inputs, one scope algorithm

The [native reader](../benchmarks/project033/native/src/unit/native.rs) consumes a self-contained MM entry and its include closure from a frozen R22 plan. A [batch adapter](../benchmarks/project033/mm_frontend/unit.py) accepts `ProofUnitIR` from `MMBuilderV2.finish()` or `read_unit` with a shared symbol table in an already resolved unit order. External packages still need the existing resolver. Preserve unit kinds, exports, origins, symbol kinds, interner IDs and statement sites. Builder vocabulary can be implicit in the interner. Explicit `$c/$v` declarations retain their lexical lifetimes. Use R22 sites to look up native comments. LIR comment rows survive the adapter.

- The [Rust fold](../benchmarks/project033/native/src/unit.rs) uses origin, spelling and kind for identity. An optional foundation comes first. Its root `$f` bindings continue into other units and root `$e/$d` are forbidden. Ordinary units restore their incoming environment on exit. Unknown or unexported assertion references, expired hypotheses, duplicate active bindings and missing `$f` declarations fail. Multiple units or ambiguous vocabulary need relocation before projecting named v1 contracts.
- The Rust review path also uses `ordered_frame`. Collect variables from the conclusion and all active `$e` hypotheses. Interleave the relevant `$f` and all `$e` in actual declaration order. Restrict disjoint groups to mandatory variables and remove duplicate pairs. Six permutations produced one statement hash and six contract digests. Controls reverse interner allocation order and cover variables used only by `$e` and repeated bindings in sibling blocks.
- One counterexample shows why field equality matters. For `Z::x` and `A::y`, origin order reverses spelling order. The v1 hashes agree in either orientation, but the named contract requires `(x,y)`. The projection now restores spelling order and the regression compares the objects directly.
- Compressed proofs keep the original label table, duplicates and encoded text for later decoding under the final order. This phase checks declarations and references. Verifiers still decide validity. Python retains the existing v1 serialization.

## 2. Contiguous image and authority

The [layout](../benchmarks/project033/native/src/unit/image.rs) starts with `SKFDIR23` and six little-endian `u32` counts. After this 32-byte header come units, symbols, statements, a label directory, an integer pool and a byte pool. The first three record sizes are 36, 24 and 64 bytes. References are ordinals and ranges. `u32::MAX` denotes absence and overflowing fields fail. Readers binary search labels by unit and spelling. Each row points to its prior active declarations. Only `$c/$v/$d/$f/$e` extend the chain. Popping restores the saved head, so a local proof can recover hypotheses and disjointness omitted by the public frame.

The [publisher](../benchmarks/project033/mm_frontend/unit_store.py) assumes one build and a fixed `book/library` profile. PyO3 fills one contiguous byte string. Publication writes a 64-byte plan and source prefix plus the image into a sealed Linux memfd. Temporary allocations and copies still occur during construction. Readers materialize the unit directory and exports on attachment and read statements on demand. Readers check seals, the complete image hash and the expected plan before use through a read-only mmap. The single writer checks the expected generation. Failure preserves the previous generation. An undo hit gets a fresh generation. Eviction closes the publisher's descriptor and leaves existing mappings intact.

The [session factory](../benchmarks/project033/mm_frontend/unit_image.py) needs the independently verified digest of a single source artifact. Unbound, closed, multi-file and `DEV_STUBBED` inputs cannot supply sessions here. Ordinary RPN seeds and blank authoring with selected earlier references are available. A compressed source currently supports blank authoring only. One factory interns touched vocabulary by symbol ID and holds weak references to live hypotheses, sets, imported frames and environments. Each environment is specific to the image, target, authoring mode and reference set. Each request gets an independent `ProofSession`.

For `syl`, `mpd` and `diamond` from `agent_team` the environments and hashes matched the existing workspace. The test checks and rolls back a private replay of each response. The original `Handoff` coordinator commits in order. The resulting artifact matches the archived digest. The workspace retains control over revisions, dependencies and conflicts. Publication grants no right to commit.

## 3. Differential and recovery evidence

| Source | Statements | Frames | `$p` | Slots | DV pairs | Image bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| set.mm `4117c0ce` | 257,577 | 51,708 | 48,618 | 383,107 | 199,173 | 60,145,218 |
| #5436 before `9eb2c7bd` | 250,573 | 50,681 | 47,673 | 374,548 | 193,550 | 58,682,464 |
| #5436 after `83661b14` | 250,578 | 50,681 | 47,673 | 374,551 | 193,550 | 58,683,327 |

The [audit](../benchmarks/project033/unit_bench.py) maintains independent scope state over Python statements. It compares sites, labels, formulas, proof references and code. All 153,070 frames matched `Contract.from_active` and both v1 anchors. Independent metamath-knife verification returned zero diagnostics for each source. Splitting the main sample into nine files changed sites and image hashes, preserving counts and the ordered anchor hash `50d3c54a3588ca4b9b4504ada366a9bdab1de07aff52d585e84338119afc84fe`.

Separately the R22 review consumer matched three R18 fact streams and normalized R3 reports with 975, 934 and 933 findings. This checks the shared algorithm. Full lint still uses its existing storage. All 33 requests in the R20 #5436 history matched with zero resets or fallbacks. The first edit reused 50,176 frames and 47,183 proofs, rebuilding 505 and 490 respectively. Rust tests exercise fallback on excessive displacement.

The [eleven controls](../benchmarks/project033/unit_controls.py) include first edit, undo, an unrelated root hypothesis, a comment edit, target selection, invalid input and recovery. An overlapping run was killed. Running the readers in separate series succeeded. Status and report bytes matched across the resident, full and PyO3 paths. The two Rust executables returned the same fact hashes for valid inputs. No facts were published on the invalid revision.

## 4. Workers and sessions

The [experiment](../benchmarks/project033/mm_frontend/unit_workers.py) selects 256 targets including the edited lemma, its caller, `idi` and 253 sampled by statement position. Statement, contract and environment hashes for blank authoring matched the existing scanner. Both controls use the same sealed image. Image PSS summed across three workers was 58,734 KiB versus 58,736 KiB with one. Compare a new factory for each session with one factory per process, retaining all live sessions and attempts.

| Phase in order | Fresh factory, retained Python B/op | Shared factory, retained Python B/op | Fresh ms/op | Shared ms/op |
| --- | ---: | ---: | ---: | ---: |
| First session | 50,776 | 80,536 | 2.991 | 2.822 |
| 256 more on that target | 44,875 | 232 | 3.119 | 0.045 |
| 256 forks of one attempt | 774 | 774 | 0.0021 | 0.0015 |
| One each on 255 further targets | 163,019 | 57,181 | 10.318 | 6.743 |

Retained Python allocations use a separate `tracemalloc` process and post-GC deltas. Forks amortize the parent attempt. Timings are medians of three untraced workers' per-batch means. Private page deltas outside the image, measured separately via `smaps`, fell from 170.0 to 58.9 KiB per additional distinct target, about 65%. A lone session retains about 29 KiB extra for the cold cache. Verification, attachment and commits are outside these batches.

## 5. First edit and undo

Linux x86-64, CPython 3.12, release, `glibc.malloc.mmap_threshold=131072`. Run 16 edit and undo pairs at one path with the first reader held open. One run per capacity, two first. All 33 corresponding complete image hashes matched.

| Capacity | Initial | First edit | First undo | Median last 31 | Hits | Process peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1.649 s | 1.562 s | 1.582 s | 1.562 s | 0 | 270.3 MiB |
| 2 | 2.563 s | 2.046 s | 0.398 s | 0.335 s | 31 | 265.9 MiB |

On hits the median capture, lookup and publication, and attach and validation times were 252, 35 and 48 ms. The two backing images occupy about 111.9 MiB. Process peaks exclude unmapped kernel storage. An early sequence was killed under memory pressure. We shortened temporary byte lifetimes and fixed the allocator parameter without isolating a single cause. One fixed-order run gives no causal comparison for first edits or peak memory. Exact revisits benefit here. Every unseen source revision rebuilds the image. R20 block reuse remains a separate path.

**Next.** Establish final link order and relocation before decoding compressed slots in R24. Check normal and compressed output, source maps, browser behavior, visibility and diagnostics with Python controls and two independent verifiers. Continue to measure novel edits separately from repeated undo.

Mingli Yuan set the research goal and cross-process requirements. Codex implemented the prototype, compared outputs, measured the runs and drafted this record. Human review is pending.
