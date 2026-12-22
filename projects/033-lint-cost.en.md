# Project 033 · R17 whole-command costs and limits of incremental lint

[中文](033-lint-cost.zh.md) · [R16](033-joint-queries.en.md) · [R18](033-native-baseline.en.md) · [Principles](../references/018-deterministic-review.en.md) · [Replay](../benchmarks/project033/README.md#r17-whole-command-costs)

22 December 2026. Baseline `090b077`. This round adds experiments, tests and documentation only. The CLI, rules, storage format and independent verifier are unchanged.

**The largest remaining cost is walking statements again.** With all 943 blocks, 51,708 frames, 48,618 call records and static proof checks reused, about 79% of process CPU precedes rule execution. Removing the entire review phase would yield at most 1.19× with other costs fixed. Keeping one certified input and its facts in memory lets two restricted requests run in about 1.30 seconds. An actual proof change still falls back to R16.

## Whole commands

Linux, CPython 3.12.16, one pinned CPU, tmpfs, warm file pages and a fresh installed interpreter per command. The base command runs `python -m skfd.cli lint --json`. Review adds `--review`. Cache cases also add `--review-cache DIR --review-cache-stats`. Default review runs RV001 through RV007. RV008 has separate tests with explicit proof targets. The workloads exclude proof verification, dependency projects and interactive terminal rendering.

The first matrix has one observation per cell. Wall time and peak RSS come from unmodified commands. The last four columns are exclusive CPU seconds from separate instrumented runs. Probe imports count toward startup.

| Case | Wall s | Peak MiB | Startup and selection | Walk and static checks | Review | Cleanup, output and exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Static only | 4.489 | 74.6 | 0.390 | 4.308 | 0 | 0.052 |
| Uncached review | 19.002 | 222.0 | 0.374 | 16.503 | 2.317 | 0.121 |
| Populate cache | 44.504 | 272.4 | 0.676 | 43.003 | 3.586 | 0.220 |
| Unchanged, warm | 10.498 | 255.8 | 0.456 | 8.170 | 1.937 | 0.169 |
| First edit at #5436 | 11.844 | 263.4 | 0.395 | 8.713 | 2.173 | 0.142 |
| Delete `df-topgen` | 8.682 | 211.0 | 0.427 | 7.905 | 0 | 0.064 |

Each edit starts from an independent copy of its seed. Successful reviews match R3 stdout after normalizing only the absolute JSON entry path. The base has 975 findings. The #5436 inputs have 934 and 933. Deletion exits 1 with one static error, no review and the R9 output. Static-only output has its own native control. Equal reports say nothing about proof validity.

For first-fill, warm and plain times C, H and P, a cache pays for itself on n unchanged requests when `C + (n−1)H < nP`. The fourth request approximately breaks even here, by only 0.01 s. A preliminary run gave 39.76, 13.51 and 21.68 s respectively. Storage, load, eviction and the edit mix can move the crossing.

## Work on a hit

Block hits still locate boundaries, decode events, reconstruct tokens and dispatch statements. Reused frames restore scope and bindings. Call records still need proof and binding checks and assembly of the current pages. Static consumers maintain declarations and scopes. The #5436 edit had 904 block hits, nine misses, two new frame computations, four checked proofs and four rebuilt call records. Both successful warm cases read zero static name columns. They cannot rank the R16 multi-name reader alternatives.

A separate sampling pass attributed each delivered CPU signal to one category during the walk. There were 1,941 samples on the unchanged input and 2,063 on the edit. Storage includes cache checks and codecs. Events include block JSON and token reconstruction. Static includes the loop and index.

| Case | Frames and scope | Calls | Reader and events | Storage | Static | Other source work | In GC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Warm | 23.1% | 22.4% | 17.7% | 8.2% | 11.9% | 10.6% | 6.1% |
| Edit | 23.6% | 22.3% | 18.2% | 8.0% | 11.4% | 9.9% | 6.5% |

CPython may deliver signals after native calls and collections. The samples locate work. Separate callbacks measure pauses. Rule timers, lazy queries and GC overlap the phase clocks and must never be added again.

## Conditional CPU limits

Three further rounds rotated native controls, clocks and delayed collection. Uninstrumented unchanged requests took 12.31–14.47 s, median 13.08. Edits took 11.70–13.70 s, median 12.50. Their ranges overlap. The table takes medians of ratios computed within each clocked process.

If a region accounts for fraction p of CPU and speeds up by k, the command speeds up by `1/(1−p+p/k)`, approaching `1/(1−p)` as k grows. Walk spans `Analysis.metamath` entry to `Plan.consume`. Review includes lazy queries, rule checks, retirement and sorting. Startup, output and exit remain charged.

| Case | Walk share | Walk 2× | Walk 10× | Free walk | Free review |
| --- | ---: | ---: | ---: | ---: | ---: |
| Warm | 79.2% | 1.66× | 3.48× | 4.80× | 1.19× |
| Edit | 75.6% | 1.61× | 3.13× | 4.10× | 1.24× |

Median review CPU was 1.86 and 2.72 s. RV001 pays for first use of the shared syntax index. RV003 includes name resolution. Warm output CPU was about 0.02 s. These limits hold other costs fixed. A resident execution can change startup, index materialization and collection as well.

## Two interventions

**Delay cyclic collection.** In a disposable interpreter, suspend automatic cyclic GC during the CLI body, restore it and charge one full collection on return. Reference counting continues. Both paths use the same clocks. The last column takes the median of the three paired wall ratios.

| Case | Default wall | GC pauses inside default | Delayed wall | Final collection | Paired speedup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Warm | 12.331 s | 2.679 s | 8.984 s | 0.027 s | 1.359× |
| Edit | 14.770 s | 3.209 s | 11.053 s | 0.027 s | 1.365× |

All six pairs improved. Maximum RSS was about 261 MiB on both warm paths and 268 versus 269 MiB on the edit. Host variability and probe costs matter, especially on the edit where clocked defaults were slower than native controls. The paired estimates do not predict a release speedup. GC settings are interpreter-wide. Neither library nor production CLI changes them here.

**Retain one entry.** Both histories invoke `main`, select inputs, check or validate reuse, rerun the selected rules and produce JSON. Interpreter startup, shutdown and staging the edit are outside these request times. The two series ran separately. Ratios compare medians.

| Request | Native walk, 3 runs | Retained facts, 5 runs | Of which validation and patch | Of which review | Ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unchanged | 10.725 s | 1.296 s | 0.036 s | 1.225 s | 8.28× |
| Fixed-size note edit | 11.716 s | 1.302 s | 0.108 s | 1.147 s | 9.00× |

1. In a single-writer experiment retain the first successful, complete local traversal without imports or includes. Match its R16 revision to the consumed bytes. Keep raw pieces, read-only facts and description syntax. Retain no diagnostics, reports or decisions. Select the current plan, check the entry and projected facts, and read the bytes on every request.
2. Reuse exact byte matches. Permit one changed piece with equal length and ASCII alphanumeric substitutions only. Reparse both pieces with the existing reader. Match every marker, label, operator, body, statement line and note start. Permit one changed assertion note. Rebuild its syntax and shallow-copy two mappings, sharing other relations. Changes always refer back to the original anchor.
3. Replace `~ a1i` in one note with `~ zzz` while preserving size and mtime. RV003 adds one finding. All 976 findings match uncached command output byte for byte. Undo returns 975. A separate target-switch test re-executes RV008.
4. Other inputs use native traversal. The #5436 hypotheses and proof edit took 11.090 s, undo 0.898 s. Deletion took 9.538 s, undo 1.219 s. Each was observed once. The prototype does not accelerate a first proof edit.

Filling from a warm disk cache took 11.606 s including 0.399 s for promotion. Exact repeats ranged from 0.822 to 1.422 s. Peak process RSS reached 362 MiB in the native series, 405 MiB during resident repeats and note edits, then 512 and 551 MiB across the two fallback histories. Peaks include fixture copies, prior requests and temporary objects. Every hit still reads the full source and runs global rules.

## Next experiment

Measure allocation lifetime and peak memory for scope and call objects, bounded collection thresholds and coexistence of generations on fallback. Use uninstrumented controls, multiple Python versions, imports and includes, and constrained memory before considering a CLI change. For interactive latency the harder acceptance case is the first #5436 edit. Investigate stable block entry conditions, outgoing scope, relative positions and actual name dependencies for skipping unchanged suffixes, with complete cold equivalence and bounded fallback memory.
