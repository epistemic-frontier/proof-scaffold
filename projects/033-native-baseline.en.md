# Project 033 · R18 Rust analysis kernel and Python execution boundary

[中文](033-native-baseline.zh.md) · [R17](033-lint-cost.en.md) · [R19](033-resident-blocks.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Replay](../benchmarks/project033/README.md#r18-rust-baseline)

22 December 2026. Baseline `5bcf77c`. This research crate lives under the benchmarks. The shipped CLI, package, caches, rule selection and independent verifier stay unchanged.

**Use a full Rust pass as the baseline for one-shot local reviews. Keep built-in rules next to the facts and let Python receive the finished report in one call.** On the complete frozen `set.mm` this takes about 2.1 s. Reconstituting every fact as a Python object for the original rule plan brings the time to 13.4 s. Test in-memory block reuse before investing in a new persistent index.

## Scope and representation

The base database is `4117c0ce` (52,306,702 bytes). The two complete files `9eb2c7bd` and `83661b14` around #5436 form a different history. Compare modes within an input. A shorter time on the latter history cannot measure the benefit of an edit. The Python wheel `0.2.1+review.16` is the R17 control. All 200 packaged Python sources match R17.

One UTF-8 file with normalized newlines, up to `u32::MAX` normalized bytes. The native command runs static checks and the default review RV001–007. Explicit proof targets enable RV008. It refuses active includes. An eventual dispatcher should route unsupported inputs to the existing implementation before analysis and preserve actual diagnostics. Project discovery, imported packages, inherited rules, arbitrary rule subsets, on-disk reuse and concurrent editing remain outside this experiment. No proof verdict is produced.

`analyze(file, text)` borrows normalized source. `Snapshot::queries()` returns diagnostics on static failure. It supports ordered declarations, lookup, assertion membership, spelling, hypotheses, owner and constant origins and direct calls. Interned symbols are local `u32` values. Rows index distinct vectors for declarations, hypotheses and owners. Never persist or compare these integers across revisions. Notes borrow the source. Built-ins inside this crate still use internal read-only access. The query facade is experimental.

| Row | Audited values | Base rows |
| --- | --- | ---: |
| C | Owned constant, mathbox and line | 456 |
| D | Declaration line, label, kind, formula, mathbox, including `$e` | 121,691 |
| N | First word line and compact description retaining line gaps | 51,708 |
| F | Mandatory hypotheses in order, projected disjoint pairs, first matching theorem | 51,708 |
| P | Compression flag, written labels, direct counts in first-use order | 48,618 |

D supplies the conclusion. F merges relevant `$f` with active `$e` in source order, including variables used only by essentials. Matching compares the complete conclusion, ordered hypothesis kinds and formulas, and disjoint pairs after hashing. Hypothesis labels do not affect literal matches. All header slots face visibility checks. Unused slots and recalls of saved results cannot contribute spurious calls. Unknown compressed indices make the call relation unavailable. Dependent rules explain the skip and complete export is refused.

The default review distinguishes zero, one and multiple callers. Only explicit targets materialize reverse caller lists and closure. The audit encoding is private. It omits internal lexer state and the full compressed body.

## Agreement

| Input | Rows | Audit bytes | Default findings |
| --- | ---: | ---: | ---: |
| Base | 274,181 | 87,442,267 | 975 |
| Before #5436 | 267,914 | 85,425,716 | 934 |
| After #5436 | 267,917 | 85,426,539 | 933 |

Independent encoders read R17 and Rust snapshots. All **810,012 rows** agreed byte for byte in order. PyO3 exports matched their digests. The base audit SHA-256 is `b26a975bef894acf700cb89620f145510aaa67e4badcc5046195b5296825770e`. A separate check of the pre-edit file matched all five uncached reports. The main matrix compares exit codes and complete stdout at the same path. R3 digests normalize only the absolute entry string.

- Explicit targets `f1resrcmplf1d` and `idi` on the base yielded 51,429 findings with identical reports including callers and closure across five uncached paths.
- Deleting `df-topgen` on the base yielded one MM005, no findings and exit 1 across Python, Rust, PyO3 and the CLI adapter. The R9 digest matched. Bulk transfer requires complete facts.
- 103 small three-way cases cover MM001–006, scope, unused slots, saves, target order and duplicates, Unicode and newlines. A separate active include must be refused. Agreement on these samples does not establish equivalence on all inputs.

## Whole commands

Linux x86-64, AMD EPYC 7763, one pinned logical CPU, tmpfs and warm file pages. CPython 3.12.16, rustc 1.93.1 release, PyO3 0.29.0, Maturin 1.17.0. Three rounds with the order rotated by two modes per round. Fresh processes from launch through exit, including reads, review, JSON output to temporary files and destruction. Fixture staging, cache copies and checks are outside the clocks. Only cached Python uses a fresh copy of the same seed per request. The two seed processes are excluded from the 36 primary measurements. Columns give separate medians. RSS is peak child RSS.

| Mode | Base wall s | CPU s | MiB | After #5436 wall s | CPU s | MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Python R17 uncached | 26.651 | 26.128 | 222.0 | 26.190 | 25.721 | 217.6 |
| Python R17 hot or pre-edit cache | 13.534 | 13.246 | 255.3 | 13.863 | 13.624 | 264.2 |
| Standalone full Rust | 2.142 | 2.110 | 172.1 | 1.808 | 1.787 | 168.4 |
| Minimal Python launcher, PyO3 report bytes | 2.100 | 2.073 | 180.1 | 2.005 | 1.981 | 176.6 |
| Python CLI decoding and rebuilding a typed report | 2.710 | 2.685 | 197.9 | 3.011 | 2.960 | 194.3 |
| Rust facts, restored Python snapshot, original Python rules | 13.400 | 13.291 | 328.4 | 12.619 | 12.543 | 319.7 |

Ratios of median wall times give 12.44× and 6.32× for Rust against uncached and fully cached Python on the base, 14.49× and 7.67× after the edit. Medians of within-round ratios give 12.49×, 6.32×, 14.49× and 8.10× respectively. Rust base runs took 2.133, 2.142 and 2.322 s. Edited runs took 2.231, 1.692 and 1.808 s. The earlier five-mode pilot, including one 5.115 s observation, is kept separately. Three repetitions cannot characterize tails or rank small differences between PyO3 and Rust. R17's resident 1.30 s results covered unchanged input and one restricted description edit in an existing interpreter.

`lint(path, targets)` detaches from Python for one request and returns status, JSON bytes and five clocks. There are no Python callbacks per row. The median difference between Python call time and internal clocks was 0.71 ms for base report bytes. This includes conversion, copies and timing noise, excluding startup. The benchmark-only adapter intercepts `Analysis.metamath` inside the original CLI. That row includes CLI overhead, typed report reconstruction and another serialization.

Bulk export also uses one call. Its 87.44 MB NDJSON buffer leaves about 0.097 s outside the native clocks during the call. Python spends another 6.702 s restoring objects and 2.650 s reviewing. This measures one representation. Projected batches for future custom rules deserve a separate experiment. There is no new plugin protocol or portable rule language.

With both explicit targets the report grew to 36,261,187 bytes at the measured path. Python, Rust, PyO3, adapter and bulk took 33.931, 3.243, 3.252, 6.842 and 18.643 s respectively in one additional observation each. Avoid reconstructing a large report solely to serialize it again.

## Selecting incremental mechanisms

Without fine-grained probes, base medians for read, analysis, review, encoding and drop are 0.069, 1.887, 0.109, 0.004 and 0.061 s. Analysis accounts for a median 88.45% of whole-command wall time, rules for 4.69%. Even free review would yield just 1.05× at fixed remaining costs. Separate medians need not add up. Startup, final writes and exit fall outside internal clocks.

The `sections` variant took 2.731 s on the base. Keep its three rounds per input separate. Statement reading took 0.395 s, formula interning 0.218 s, frames 0.229 s, name resolution and slots 0.504 s, call decoding and counting 0.238 s, literal matching 0.190 s. The 0.501 s remainder includes scope work, some static checks, allocations and probes. For each combination take the median fraction `p` of whole instrumented wall time across runs. The ideal multiplier `1/(1-p)` assumes free reuse with all remaining costs fixed. Probes perturb timings and these estimates exclude checks, invalidation and relocation.

| Work hypothetically removed | Base share | Base limit | Edited limit |
| --- | ---: | ---: | ---: |
| Frame construction plus call decoding and counting | 17.77% | 1.22× | 1.23× |
| Also name resolution and slot construction | 38.36% | 1.62× | 1.66× |
| Also statement reading and formula interning | 62.24% | 2.65× | 2.73× |

### Observed changes in #5436

Match labels only across these two fully analyzed revisions, compare content separately from positions, and check proof tokens using the Python statement reader. These are retrospective observations. They cannot authorize skipping checks.

- Declarations grew from 118,459 to 118,462. Three essential hypotheses were added, two existing formulas changed, and two further labels changed mathbox while moving. Another 106,130 declarations moved without content changes across nine distinct line offsets.
- Two of 50,681 descriptions changed content. Another 43,406 changed start line only.
- Only `f1resrcmplf1dlem` and `f1resfz0f1d` changed contracts. All 924 earlier-match links survived.
- The same four of 47,673 proofs changed tokens, written references and direct calls. They were `f1resrcmplf1dlem`, `f1resrcmplf1d`, `f1resfz0f1d` and `pthhashvtx`. R17 rebuilt two frames and four call records.

The formulas and proofs of `swrdrn2` and `0nn0m1nnn0` survived while they entered the mathboxes of Thierry Arnoux and BTernaryTau respectively. Text equality alone misses owner changes. One suffix offset cannot relocate all findings.

### Recommendation

1. Keep full Rust as the one-shot control. Preserve the meaning of queries, unavailability, failure behavior, deterministic ordering and Python fallback. Defer CPython-specific allocation work, persistent name columns, eviction heuristics and reader thresholds.
2. For R19 first compare a resident full pass against one retained validated revision. Test skipping entire unchanged blocks using source identity, relative positions, entry and exit scopes, leading notes, mathbox state and actual variable and name reads. Update positions, owners, frames and calls separately. Rerun cheap global rules. Resolve ownership and release of borrowed text before sharing blocks across revisions.
3. Compare every request with a fresh pass on unchanged text, equal-length description edits, first #5436 edit and undo, unrelated root `$f`, shadowing, mathbox moves, deleted names and recovery. Include validation, relocation, fallback, release and peak memory with overlapping revisions. Require repeatable improvement on the first real edit before adopting a fast path. Investigate disk storage separately only when measured cross-process demand warrants the read and write costs.
