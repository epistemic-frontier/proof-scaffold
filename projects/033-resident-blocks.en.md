# Project 033 · R19 Resident Rust snapshots and statement blocks

[中文](033-resident-blocks.zh.md) · [R18](033-native-baseline.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Replay](../benchmarks/project033/README.md#r19-resident-histories) · [R20](033-memory-layout.en.md)

22 December 2026. Baseline `c26f2be`. Experimental code, tests and documentation only. The shipped CLI, Python package, Project 030 companion, caches and verifier stay unchanged.

**Block reuse paid for itself by the first real edit in all six paired histories.** On #5436 the first edit took a median 0.591 s against a resident full pass at 1.911 s. Undo took 0.584 s against 1.949 s. Peak RSS during the first edit grew from 169 to 283 MiB. Prefer full analysis for one-shot work. Investigate memory before introducing persistent index storage.

## Same-process baseline and controls

First, a Rust worker repeatedly called R18 `run`. In this preliminary run the edit and undo took 1.765 and 1.780 s. All six reports matched R3. Keep those observations separate. The final comparison uses the same executable in three modes.

| Mode | Retained between requests | Work during the next request |
| --- | --- | --- |
| `full` | No analysis snapshot | R18 full analysis and drop inside the live process |
| `replace` | One complete reusable snapshot | Build a fresh one while the old one is still alive, then release the old one |
| `reuse` | Only the preceding accepted generation | Recheck bytes and guards, move eligible vectors, rebuild the remainder |

Each process handles one history. Read `9eb2c7bd`, immediately replace it with `83661b14`, then restore `9eb2c7bd`. There is no intervening warm request. Undo can only consult the edited version. A separate history reads the full `4117c0ce` base twice. Five requests per mode, three modes, all six permutations of mode order give 90 timed requests. Each file is staged at the same path with fixed mtime. Every request reads actual bytes.

Linux x86-64, AMD EPYC 7763, CPU 3, glibc 2.41, rustc 1.93.1 release, tmpfs and hot file pages. Time from loading the file through review, JSON flush, generation handover and release of temporary objects. Worker startup, final teardown of its last generation, preparation, memory probes and external checks are outside request timing. Reset the process's own `VmHWM` before every request. Observe `VmRSS` before and after, request high water and maximum observed high water per history. This measures Rust requests. Python and full fact export participate in separate correctness checks. Other host activity may affect timings.

## Results

Each column is a separate median over six rounds. Speed is the median of within-round full/reuse ratios.

| Step | Full s | Replace s | Reuse s | Reuse range s | Speed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial pre-edit file | 2.218 | 2.363 | 2.244 | 1.842–2.741 | 1.00× |
| First edit | 1.911 | 2.499 | 0.591 | 0.425–1.051 | 3.22× |
| Undo | 1.949 | 1.972 | 0.584 | 0.447–0.787 | 3.26× |
| Initial base | 2.196 | 2.381 | 2.255 | 2.084–2.472 | 0.98× |
| Unchanged base | 2.005 | 2.598 | 0.664 | 0.428–0.777 | 3.36× |

Both edit and undo won all six comparisons. Whole replacement lost all six on each step. One edit exceeded a second. No tail bound follows. The two histories concern different inputs. On first edit, load, analysis and rebinding, review, encoding, and retention/release medians were 69, 385, 113, 3 and 5 ms. Separate medians need not sum to the total.

| Sum within each round, including setup | Full s | Reuse s | Speed | Wins |
| --- | ---: | ---: | ---: | ---: |
| Through first edit | 4.206 | 2.949 | 1.38× | 6/6 |
| Through undo | 6.155 | 3.590 | 1.75× | 6/6 |
| Two base reads | 4.128 | 2.950 | 1.46× | 6/6 |

| Step | Full peak MiB | Replace peak MiB | Reuse peak MiB | Reuse RSS at return MiB |
| --- | ---: | ---: | ---: | ---: |
| Initial pre-edit file | 168.6 | 195.8 | 195.8 | 184.8 |
| First edit | 168.8 | 368.7 | 282.8 | 206.8 |
| Undo | 169.7 | 374.8 | 286.7 | 214.6 |
| Unchanged base | 172.5 | 377.1 | 285.5 | 210.6 |

Moving blocks saved 86 MiB against overlapping replacements on first edit, while costing 114 MiB above full. The highest observed short-history peak through undo was 287.5 MiB for reuse. RSS includes both source buffers, row tables, transient data and allocator-retained pages.

## Which blocks qualify

1. The original walker reports boundaries after complete statements and scope exits at root. Full analysis uses an empty callback. Target 64 KiB, preserving whole scopes and leading comments. Always replay root `$f`, `$e`, `$d`, `$c` and mathbox transitions. Do not index fragments shorter than 48 bytes or without public declarations.
2. Look up the first 48 bytes. Try at most eight candidates per boundary to accommodate repeated headings. Check the entire byte sequence and the following token boundary. A lookup miss resumes ordinary parsing, with further opportunities to rejoin later.
3. Check owner and all root disjoint groups. Include every root `$e`. Project root floats onto symbols from block formulas and root essentials, retaining order, labels and formulas. An absent float becoming relevant invalidates the projection. Recheck external written names including unused compressed slots against the current prefix and binding class. Reject prior duplicate declarations including closed local floats.
4. Rebuild the interner with the retained spellings in order. Reset the generation if historical spelling storage exceeds the input budget or the symbol bound is at risk. Each old block can be consumed once. Move formula, hypothesis, disjoint, reference and call vectors. Rebind declaration and hypothesis rows, rebase source lines and reslice notes from the new bytes. No pointer into the old source is retained.
5. Recompute global earliest matches, target closure, incoming usage when needed, all selected rules and serialization. No cached report or proof verdict. Release the old source after lookup. On a failed parse, static error or unavailable calls discard partial results and repeat full analysis on the same bytes. Incomplete results cannot seed the next request. Active includes are unsupported. The caller still needs the original resolver.

Byte agreement fixes local scope behavior and the guards check the ambient facts read by this single-file subset. A balanced hit exports no local hypotheses. By induction on the prefix the required bindings and frames can be reconstructed. Any future rule or static check reading additional incoming state must add its dependencies or decline reuse. Concurrent writers, a version stack and persistent storage are outside the experiment.

## Parity and granularity

| Request | Hits | Reused bytes | Reused frames | Reused proof records | Findings |
| --- | ---: | ---: | ---: | ---: | ---: |
| First #5436 edit | 1,194 | 49,844,063 | 50,176 | 47,183 | 933 |
| Undo | 1,195 | 49,845,826 | 50,177 | 47,184 | 934 |
| Base reread | 1,229 | 51,378,500 | 51,631 | 48,548 | 975 |
| Unrelated root float | 1,229 | 51,378,500 | 51,631 | 48,548 | 975 |
| Equal-length note change | 1,228 | 51,312,687 | 51,469 | 48,392 | 976 |

The first edit reused 1,194 of the prior 1,201 blocks, covering 97.49% of the new bytes. The resulting 1,202 blocks were the only candidates for undo. Two contracts and four call records actually changed. R19 rebuilt 505 and 490 respectively. R17 was finer grained. Adding an irrelevant root float replayed 77 boundary frames, the same number as a base reread.

Eleven separate audit requests compared the actual session snapshot and report with fresh Rust output byte for byte, plus the installed PyO3 session report. The ten successful requests contributed 2,723,012 audit lines including repeats. The three pinned input digests for facts agree with R18's independent Python R17 comparison. Every timed request checked the normalized R3 digest and raw report identity at the same path.

Explicit targets `f1resrcmplf1d` and `idi` gave 51,429 findings. Deleting `df-topgen` triggered a name guard miss and full fallback, matching R9 with one MM005, exit 1 and no findings. No failed snapshot was exported. Recovery had zero hits. No failure latency bound was established.

## Longer histories

Each run used 16 edit/undo pairs, 33 requests. The default main history was followed by fixed, default, default and fixed settings. Inputs, reports and work counts agreed across the five runs. Subsequent edits may reuse partitions formed by earlier requests. Keep them separate from the first edit.

| glibc setting | Peak MiB | RSS after final edit MiB | RSS after final undo MiB | Median pair s |
| --- | ---: | ---: | ---: | ---: |
| Default, initial history | 318.1 | 315.0 | 241.9 | 1.174 |
| Fixed 1 | 281.1 | 182.4 | 182.4 | 1.303 |
| Default 2 | 318.9 | 315.7 | 242.5 | 1.088 |
| Default 3 | 318.6 | 314.0 | 240.8 | 1.096 |
| Fixed 2 | 281.2 | 182.5 | 182.5 | 1.163 |

Only the fixed experiments set `GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072` to disable dynamic adjustment of that threshold. See the [glibc manual](https://sourceware.org/glibc/manual/latest/html_node/Memory-Allocation-Tunables.html). Process RSS is sensitive to allocator policy. These data cannot establish a general memory bound, exclude leaks or support changing the allocator settings of arbitrary Python hosts.

## Python and packaging

The private wheel 0.1.1 adds `Resident().lint(path, targets)`. Keep the instance between calls. Each request detaches from Python, operates on a single writer's Rust state and returns status, JSON bytes and five clocks. The one-shot `lint` remains available. Neither interface publishes revision-local identifiers.

For a future Linux build use PyO3 and Maturin's integrated `--zig` path. See [Maturin distribution](https://www.maturin.rs/distribution) and [cargo-zigbuild](https://github.com/rust-cross/cargo-zigbuild). `check-wheel.sh` checks build, tag, isolated installation and session behavior. The host `cp311-abi3-manylinux_2_34_x86_64` wheel passed on CPython 3.12.16. The `manylinux_2_17_x86_64` experiment stopped because Zig was missing and downloads timed out. That target and other platforms remain unverified. No changes to production release workflows.

**R20 should measure memory lifetimes.** Separate live heap, overlapping source buffers, row capacity, transient remapping and allocator retention. Compare container reuse and block ownership under first edits, undo, broad changes and failure recovery with both the six-round and long-history controls. Then use time breakdowns to judge whether reducing the remaining 505 rebuilt frames merits finer invalidation.
