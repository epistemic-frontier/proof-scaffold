# Project 033 · R20 Memory layout and lifetime of resident Rust facts

[中文](033-memory-layout.zh.md) · [R19](033-resident-blocks.en.md) · [Review principles](../references/018-deterministic-review.en.md) · [Replay](../benchmarks/project033/README.md#r20-resident-memory)

22 December 2026. Base `e27d831cbfd31bf5b8c6b1d42d8f482ed20762e5`. This experiment changes the Project 033 prototype, tests and documentation only. The shipping CLI, rules, verifier, disk caches and release workflow are unchanged.

**On #5436 the resident process now peaks within 6.5 MiB of a full pass on the first edit and 1.3 MiB on undo.** Paired speedups over the new same-process full pass were 5.19× and 5.22× respectively. Across 16 edit/undo pairs the median history peak fell from 318.8 MiB to 150.2 MiB. A larger revision jump exposes a limitation in block relocation, discussed in section 6.

## 1. Workload and controls

The complete `set.mm` inputs for #5436 are `9eb2c7bd` and `83661b14`. They contain 51,127,744 and 51,128,349 bytes and differ in size by 605 bytes and three declaration rows. Each process starts empty and reads the original, the edit and the original again at a fixed path and mtime. No reread precedes the edit. Only the edited generation is available for undo.

- The full control uses the updated R20 parser and releases its facts on every request in one live worker. R19 uses the preserved release executable. R20 uses the new resident path. Each comparison checks the entire output and both resident arms must agree on all work counters.
- Short histories use all six permutations of the three workers, giving 54 timings. Long histories use four pairs of workers ordered AB, BA, BA, AB. Each sees one seed and 16 pairs of edit/undo requests, giving 264 timings. Later edits can benefit from new block boundaries.
- Linux x86-64, AMD EPYC 7763, logical CPU 3, glibc 2.41, Rust 1.93.1 release, warm file pages, tmpfs and default allocator settings. Load varied, with some builds and audits on other CPUs. Time includes input, relocation, analysis, review, encoding, report write and generation handover. It excludes process startup, external staging and checks, measurement probes and teardown of the final session.

Reset the worker's `VmHWM` via `/proc/self/clear_refs` before each request. Carry the maximum across the history. Process RSS includes pages already resident at request entry. All memory figures use 1,048,576 bytes per MiB. These are Rust worker measurements, without the Python host or the rest of the system.

## 2. Cost and peak memory

| Operation | Full s | R19 s | R20 s | Full / R20 | R19 / R20 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Seed | 1.628 | 2.178 | 1.609 | 1.00 | 1.39 |
| First edit | 1.596 | 0.585 | 0.308 | 5.19 | 1.94 |
| Undo | 1.609 | 0.605 | 0.310 | 5.22 | 1.99 |
| Seed through first edit | 3.347 | 2.755 | 1.912 | 1.68 | 1.45 |
| Seed through undo | 4.885 | 3.429 | 2.222 | 2.24 | 1.51 |

Times are six-run medians. Sum within each process and calculate ratios within each round before taking medians. R20 took 0.287–0.362 s on the first edit and 0.252–0.335 s on undo. Both beat both controls in every round. Full and R20 split the seed wins evenly. Keep full analysis as the one-shot control.

| Request | Full peak MiB | R19 peak MiB | R20 peak MiB | Reduction vs R19 | R20 RSS after MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Seed | 140.4 | 195.8 | 144.8 | 26.0% | 138.7 |
| First edit | 141.7 | 282.8 | 148.1 | 47.6% | 148.1 |
| Undo | 148.8 | 287.4 | 150.0 | 47.8% | 150.0 |

| Long histories | R19 | R20 |
| --- | ---: | ---: |
| Four peaks in MiB | 317.84, 318.30, 321.46, 319.36 | 150.08, 150.15, 152.37, 150.20 |
| Median peak MiB | 318.83 | 150.18 |
| Largest peak MiB | 321.46 | 152.37 |
| Final RSS range MiB | 240.43–244.67 | 150.08–150.20 |
| Seconds per edit plus undo | 1.130 | 0.575 |

Pair time uses the median of 16 sums inside each worker, then the median across four workers. All four pairs of histories favored R20, with a paired median speedup of 1.99×. The slowest R20 edit took 0.881 s. Alternating these two inputs gives no memory or latency bound for arbitrary editing sessions.

## 3. Ownership during a request

1. **Check bytes before overwriting them.** Reuse the prior string's byte allocation. Advance by 2 MiB with 64 KiB of overlap on either side and space for blocks up to 1 MiB. The window holds up to about 3.125 MiB. Try the predicted displacement, then up to eight 48-byte prefix matches. Only complete equality records a new offset. Validate UTF-8 after writing. A CR triggers in-place newline normalization and discards all candidates. File length is a capacity hint.
2. **Apply all R19 guards.** At a balanced root edge check the trailing delimiter, mathbox, projected hypotheses, distinct-variable groups, external bindings and duplicates. Closed local labels still prevent redeclaration. Absent floating hypotheses and unused compressed slots still matter.
3. **Expose only the current prefix.** Rotate old declarations and hypotheses behind 512 empty slots in each vector. Both old nonempty ranges must still be ahead of the writer. Each transfer advances the corresponding reader and writer once. Inserting 512 rows works at equality. Inserting 513 requires reparsing the affected block. Preserve root hypotheses separately. Row numbers only participate in request-local rebasing.
4. **Control retained capacity.** Store spellings contiguously with end offsets including empty spellings. Use dense symbol IDs for bindings and label rows. Closed `$e` labels remain queryable. The file length bound permits compact note ranges and external reads. Tighten deduplicated guards, calls and contracts. Compare literal frames by borrowing the snapshot, with full structural equality after hashing.
5. **Release by phase.** Truncate old tails and release the directory, rebasing arrays, bindings and call positions before matching and review. Freeze descriptions as ranges. Failed reads publish no partially moved state. Static errors and incomplete calls take the full path. No failed snapshot is installed.

## 4. Live allocations and resident pages

Separate disposable drivers forward allocations to `System` and count successful outstanding requests. The regular binaries and wheel have no probe. Reallocation is recorded at the resulting size. The probe excludes allocator metadata, transient internal copies, other runtimes and retained free pages. Capacity and live bytes overlap. Subtracting live bytes from RSS cannot establish leakage.

| First edit, MiB | R19 | R20 |
| --- | ---: | ---: |
| Live at entry | 173.07 | 129.77 |
| Live after load | 221.83 | 129.80 |
| Source capacity before retirement | 97.52 | 48.82 |
| Outer declaration and hypothesis capacity then | 88.04 | 29.24 |
| Rebase capacity then | 1.42 | 1.42 |
| Peak requested live bytes | 303.14 | 142.21 |
| Live after return | 197.87 | 129.83 |

R19 reserved exactly the old row count for the new declaration table. Three more rows triggered growth while the old table was still live. Source and outer table capacity together fell by about 107.5 MiB. The rebasing tables account for just 1.42 MiB.

| Cumulative variant | First edit peak live MiB | Live after return MiB |
| --- | ---: | ---: |
| R19 | 303.14 | 197.87 |
| Single source, compact guards, growth allowance and early release | 202.00 | 146.70 |
| Dense bindings and tighter call and contract vectors | 180.20 | 132.56 |
| Recycled declaration and hypothesis arrays | 159.13 | 137.13 |
| Borrowed literal matching | 152.37 | 137.13 |
| Dense label rows and capacity trimming | 145.83 | 134.37 |
| Contiguous spellings and temporary capacity changes, R20 | 142.21 | 129.83 |

Each variant ran three edit/undo pairs in a separate worker. The replay keeps all intermediate sources and 49 samples. Recycled arrays lowered the peak but temporarily increased retained size by 4.57 MiB until trimming was added. Differences depend on the order of these grouped changes.

All 16 R20 edits returned with 136,137,716 live bytes and all 16 undos with 136,137,100. After session destruction both drivers had about 9.7 KiB of live allocations. Their RSS was still 133.4 and 75.1 MiB respectively. No global allocator changes or explicit page trimming were required.

## 5. Correctness

| Step | Hits | Bytes reused | Frames reused | Proof call records reused | Findings |
| --- | ---: | ---: | ---: | ---: | ---: |
| First edit | 1,194 | 49,844,063 | 50,176 | 47,183 | 933 |
| Undo | 1,195 | 49,845,826 | 50,177 | 47,184 | 934 |

- All 318 timings checked the complete report, status and normalized R3 digest. Every resident step matched R19 work counts, with no reset or fallback. The first edit still rebuilds 505 frames and 490 proof call records.
- A separate export matched the frozen R18 digests checked against Python R17 at all 33 steps, covering 8,841,210 fact lines. The 11 R19 audits compared 2,723,012 fact lines from ten valid snapshots byte for byte with fresh Rust processes and checked the installed PyO3 session. Both totals include repeated versions.
- The audit covers the full primary sample, an unrelated root `$f`, a same-size description edit, two targets, MM005 after deleting `df-topgen` and recovery. New tests exercise cursor overlap, closed names, Unicode across windows, oversized blocks, dictionary reset, invalid UTF-8 and interrupted reads.

## 6. A large revision jump

A sensitivity test replaces the #5436 seed with the full primary database `4117c0ce` and switches back. The size difference is 1,178,958 bytes and 3,232 declarations. Run the five variants once in each order. These observations for the forward switch are diagnostic. Reports matched and hit counts repeated exactly.

| Variant | Search radius | Row gap | Guards | Hits | Two times in s | Larger peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R19 | Global directory | Separate arrays | 816 | 816 | 1.403, 1.654 | 311.3 |
| R20 | 64 KiB | 512 | 57 | 57 | 3.695, 2.721 | 160.8 |
| More rows | 64 KiB | 4,096 | 57 | 57 | 2.483, 2.576 | 162.0 |
| Wider search | 2 MiB | 512 | 810 | 222 | 14.180, 14.875 | 159.3 |
| Both | 2 MiB | 4,096 | 810 | 810 | 12.772, 13.231 | 155.3 |

The narrow search loses distant candidates first. A wider search then encounters 588 candidates whose old rows have been overtaken. Widening both limits spends 11.806 and 12.103 seconds in load and relocation alone. Enlarging the linear search for every block is too expensive. A different row gap can also change when allocations grow, so RSS need not increase monotonically.

A separate sequence switches databases, removes `df-topgen`, repairs and rereads. R20 peaked at 164.6 MiB on failure and returned with 114.8 MiB. The repaired file had zero hits, followed by 1,229 on rereading. The entire sequence peaked at 164.8 MiB for R20 and 342.8 MiB for R19. This is one observation of recovery.

## 7. Decision

Keep the 64 KiB radius and 512-row gap in this research version. The session still crosses PyO3 once per request. Private wheel `0.1.2` passed a host Maturin build, isolated installation and offline source rebuild. Retain PyO3, Maturin and cargo-zigbuild as the prospective distribution path. There was no cross-build or release in this round. Active includes still require Python. There is no persistent index or proof verification in this experiment.

Median R20 stages on the first edit were 37 ms for input and relocation, 146 ms for analysis and rebinding, 117 ms for review, 3 ms for output and 5 ms for handover. Medians are independent. Reducing the small remap arrays further would leave the large-jump regression untouched.

**Proposed R21 question.** How can we locate candidates and transfer rows under a memory budget for large displacements? Preserve #5436 as the small-edit control and test both directions of the revision jump. Compare one scan for candidate anchors, evidence-based displacement prediction and a budgeted switch to full parsing. Measure discovery, full byte verification, transfer and recomputation separately. Keep complete equality and semantic guards mandatory for reuse.
