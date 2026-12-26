# Project 033 · Review controls

[Principles](../../references/018-deterministic-review.en.md) · [Engineering record](../../projects/033-deterministic-review.en.md) · [中文](../../projects/033-deterministic-review.zh.md)

## Historical review controls

The [rule guide](../../docs/pr-review.md) specifies the preview predicates.
Use a local clone of [set.mm](https://github.com/metamath/set.mm) with the
pinned commits and a trusted [Metamath C executable](https://github.com/metamath/metamath-exe/commit/580b4bd5ae6f2a0d746398b0033cddccba1b418b)
(0.200.pre in the original run). None of these scripts fetch files or change a
checkout. Run with assertions enabled from the ProofScaffold root.

```sh
mmrepo=/path/to/set.mm-checkout
mmexe=/path/to/metamath
scratch=$(mktemp -d)
tip=49037d357a3b0865bdf63624b814d03715a21afc
uv run --frozen python benchmarks/project033/check_pr_impact.py "$mmrepo" "$mmexe"
for db in set.mm iset.mm; do
  git -C "$mmrepo" show "$tip:$db" > "$scratch/$db"
  uv run --frozen python benchmarks/project033/check_pr_review.py "$scratch/$db" "$mmexe"
done
```

The first control checks every reported [#5542](https://github.com/metamath/set.mm/pull/5542)
axiom delta with `show trace_back /axioms /match ax-*` on both versions, plus
the explicit bound. It asserts the expected count as well as the distribution.
It only sends reported labels and the two bound labels to Metamath C.
The second compares RV009 with an independent scoped set of unordered pairs.
The oracle drops a whole declaration in a temporary copy only if all pairs
are already present. Thus every step preserves the active union. It checks
the candidate for remaining findings and runs `verify proof *` on both copies.

| Database at the pinned tip | Covered groups | Requiring several sources | Proofs verified per copy |
| --- | ---: | ---: | ---: |
| set.mm | 999 | 87 | 48,698 |
| iset.mm | 397 | 25 | 16,615 |

These are verified opportunities to review redundant declarations. Shared
style and readability can justify keeping them. The controls provide no
authorization to rewrite the database.

Use `git -C "$mmrepo" show "SHA:set.mm"` to extract these additional examples.
Some pre-review commits may require a local copy of the PR history.

| PR | Input SHA or pair | Expected evidence |
| --- | --- | --- |
| [#5658](https://github.com/metamath/set.mm/pull/5658) | `1bc863b01ac1731c577ee98cfc82cd588c8a24f6` to `d4ff8978cca22e60282efdc8c95512c17d2f076f` | RV011 gives `wwlknn0` two callers and `wwlknlen` one. RV013 separately gives 15 new order issues. |
| [#5664](https://github.com/metamath/set.mm/pull/5664) | `86387b870abebc4eba43e872bb622e9b2095eb82` to `2d1be00d0833a7036ed7d171f041a83d296979c3` | RV009 gives only `$d m w $.` at `wspthmaxend`. |
| [#5657](https://github.com/metamath/set.mm/pull/5657) | `fd3e126607d1ac64695c7649c2edf81721bdb0c2` | RV012 relates `r19.29a` to `rexlimddv2` by positions 2, 1 with equal support. |
| [#5574](https://github.com/metamath/set.mm/pull/5574) | `35c34a0757c8377eae642d93a75329b836742a84` | RV012 compares `eqhfregs` with `eqhf` and reports `+ax-regs -ax-inf2 -ax-reg`. |
| [#5519](https://github.com/metamath/set.mm/pull/5519) | `f8f1c91a410adde2cfd3d867b23bb5d4f2866eda` | RV017 on `reu6f` needs all three pairs, including `x y` at step 65 with `19.28v`. |
| [#5542](https://github.com/metamath/set.mm/pull/5542) | `ef6ccd07577929caa3c98565521d597d89844c37` | RV017 on `ac6g` reports 10 used and 16 unused pairs. |
| [#5564](https://github.com/metamath/set.mm/pull/5564) | `90cd41dffc5e7c90c1725b0f69a3be9de4f86f23` | RV017 on `reldmoprab` reports two used pairs and one unused pair `x y`. |

## Patch review controls

Run against the same local clone with the merge commits and their first
parents available. This test generates Git diffs, passes them through
standard input, checks the CI exit status and rejects skipped checks.

```sh
uv run --frozen python benchmarks/project033/check_pr_delta.py "$mmrepo"
```

| Merge | Expected evidence |
| --- | --- |
| [#4950](https://github.com/metamath/set.mm/commit/c09e9955cddcbabe51b006f71540f94200104ff1) | RV022–RV026 give nine old RV022 findings on the merged snapshot, zero additions in the patch and one RV026 at `vtoclgft` on reversal. The default selection gives the same RV004 and RV029 locations from either tree. |
| [#5436](https://github.com/metamath/set.mm/commit/ae2cf96cbda80a9e65ac2390e8dfab9fadb74453) | No additions with the default selection. |
| [#5542](https://github.com/metamath/set.mm/commit/d61b62021b2f027b0c3381e5876420a75e8ecd62) | Requesting RV010 explicitly gives 105 reductions, including 90 with unchanged bodies. |

## Usage and change log controls

With the same local inputs as above, pin the databases at
[633dcff1](https://github.com/metamath/set.mm/commit/633dcff125972c61cb066e9ffc226895db38858c).
The first script needs the three files at this revision. The second needs
the original PR objects listed in the script. The third needs 1,000
first-parent steps. It accepts an optional worker count, defaults to one
and writes JSON Lines to stdout. Budget temporary space for one database
per worker and memory for two declaration maps per worker.

```sh
uv run --frozen python benchmarks/project033/check_pr_usage.py "$mmrepo" "$mmexe" --advice
uv run --frozen python benchmarks/project033/check_pr_annotations.py "$mmrepo"
uv run --frozen python benchmarks/project033/check_pr_tables.py "$mmrepo" 2 > tables.jsonl
```

With `--advice` the first script also tries the [proof substitution search](../../docs/pr-review.md#search-for-a-replacement-proof).
Each proposed `eqabbw` body is tested on a fresh copy of the original text.
The script compares all assertion contracts and transitive `$a` sets, reruns
every `iset.mm` obligation and checks all proofs with Metamath C. Both
`nfv` bridges pass. The only smaller support sets are those of `eqabbw`
(12 fewer labels), `eqabcbw` (12) and `ab0w` (6). On `set.mm` the control
checks both paths through `n0` and `disj1` and the rejection of `zfregs`.
Omit `--advice` to run only the original database checks.

### Independent dependency trace

The first script extracts the quoted pairs independently of the lint
parser, asks Metamath C for the full `/axioms` trace of **every** named
theorem and compares both positive and negative results. It also runs
`verify proof *`. With Metamath C 0.200.pre, all proofs passed. RV026 and
the independent trace agreed on exactly four violations in three theorems.

| File | Proofs | Commands | Distinct pairs | Forbidden labels reached |
| --- | ---: | ---: | ---: | --- |
| set.mm | 48,698 | 1,254 | 3,547 | [axregszf](https://github.com/metamath/set.mm/blob/633dcff125972c61cb066e9ffc226895db38858c/set.mm#L584755) reaches `df-clab` and `df-cleq`. |
| iset.mm | 16,615 | 73 | 209 | [eqabcbw](https://github.com/metamath/set.mm/blob/633dcff125972c61cb066e9ffc226895db38858c/iset.mm#L20603) and [ab0w](https://github.com/metamath/set.mm/blob/633dcff125972c61cb066e9ffc226895db38858c/iset.mm#L31451) reach `df-clel`. |
| nf.mm | 5,976 | 0 | 0 | None to check. |

A verifier accepts the proofs independently of these comments. The
[usage pass in this revision of metamath-knife](https://github.com/metamath/metamath-knife/blob/3d7d754f8cf46e1a503bcc1e8ef7e5012788d264/metamath-rs/src/axiom_use.rs#L55)
filters for `ax-`. This is a source comparison only. RV026 checks every
explicitly named local `$a` and reconstructs one decoded route on demand.

### Reviewed files and merged controls

The second script verifies each input blob against its object ID. Each
selected annotation case fired once at the indicated site before the fix
and zero times there at merge. Other findings are outside that comparison.

| Rule | Reviewed locations |
| --- | --- |
| RV022 | Seven targets across [#5392 set.mm](https://github.com/metamath/set.mm/pull/5392#discussion_r3609177989), [#5392 iset.mm](https://github.com/metamath/set.mm/pull/5392#discussion_r3609194504), [#5253](https://github.com/metamath/set.mm/pull/5253#discussion_r3063170036), [#4711](https://github.com/metamath/set.mm/pull/4711#discussion_r1995944462) and [#4559](https://github.com/metamath/set.mm/pull/4559#discussion_r1912393822). |
| RV023 | [#4521](https://github.com/metamath/set.mm/pull/4521#discussion_r1903241918), `exel`. |
| RV025 and RV024 | Two snapshots of #5011 with an [unknown member](https://github.com/metamath/set.mm/pull/5011#discussion_r2350557671) then a [duplicate](https://github.com/metamath/set.mm/pull/5011#discussion_r2350835730) at `trwf`. |
| RV027 | [#5220](https://github.com/metamath/set.mm/pull/5220#discussion_r2867604080). The full reviewed table has four ambiguous groups. `rightpos` has 7 targets, `lltropt` 11, `nulssgt` 3 and `nnsnod` 2. All four disappear on merge. |

The third script emits one row per merge, oldest first. It evaluates
RV022–RV025 and RV027–RV029 on `set.mm` and `changes-set.txt`. Of the
1,000 merges, 230 changed both files, 575 only the database, six only the
table and 189 neither. Identical inputs reuse the same snapshot. When both
are unchanged, these differential predicates have no new observations.
The history control does not decode proofs. The independent full trace
above uses the pinned tip. RV030–RV032 use selected pairs and fixtures.

Of the 1,000 merges, 236 changed the table. The paired analysis examined
the database and label log at each of these edits.
After date and multiset normalization, 1,408 new individual rows included
629 explicit name mappings. RV027 found no multiple targets among those
added mappings within a merge and date. RV028 found 32 endpoint mismatches
in 19 merges. RV029 gave 44 removal, 69 promotion and 19 section-review
notes. Those last 19 notes identify 704 labels for manual review. Overall,
63 of the 236 merges yielded one or more of the 164 table notes.

Across the 575 database-only edits, RV029 reported another 804 removals
and 27 promotions in 101 merges. RV022 separately reported 10 placements
in nine merges across the full history. No new RV023–RV025 issues were
identified in the merged snapshots. In all, 173 merges had 1,005 notes.
Filtering just the removal findings for labels ending in `OLD` leaves
301 notes in 107 merges. Batch retirement can be intentional. The 704
filtered removal notes are unrelated to the 704 labels grouped under
section notes. Compare evidence by rule, label and site. Counts here
are for the pinned sample only.

Two later edits provide checks on the spelling signal. Compare `t1e1ALT`
with `1t1e1ALT` in [#5257](https://github.com/metamath/set.mm/pull/5257)
and [#5289](https://github.com/metamath/set.mm/pull/5289), or `drnginvlrd`
with `drnginvrld` in [#4710](https://github.com/metamath/set.mm/pull/4710)
and [#4717](https://github.com/metamath/set.mm/pull/4717). Historical
corrections, section notes and deletions need author judgment. The sample
informed the checks, so these counts cannot establish precision or recall.

For a further RV026 control, use `--review-usage` separately on the first
parent and merge of [#4950](https://github.com/metamath/set.mm/pull/4950)
(`c09e9955cddcbabe51b006f71540f94200104ff1`). `vtoclgft` keeps its
declaration but ceases to reach `df-clab`. For RV030 and RV031, compare
the #5542 pair used in `check_pr_impact.py` with `--review-base OLD
--review-usage NEW`. Fifteen edited proofs drop dependencies without an
explicit guard. No revision note fires on the 90 unchanged proof bodies.
One local run used about 19 seconds and 296 MiB peak RSS for the pair.
The single-file #4950 runs took about eight seconds and 157 MiB each.
These timings describe one host with CPython 3.12 and vary with system load.

## Required inputs for the small controls

Use the repository and its locked development dependencies. No external
proof corpus, downloaded package or native verifier is needed. Run from
the repository root. The normal pytest suite discovers these tests too.

```sh
uv sync --locked --extra dev
uv run --frozen python -m pytest -q --no-cov \
  tests/feature/test_analysis.py tests/feature/test_lint_review.py \
  tests/feature/test_lint_packages.py tests/feature/test_review_changes.py \
  tests/feature/test_review_usage.py tests/feature/test_interop.py \
  tests/feature/test_style.py tests/golden/test_project033_review.py
PYTHONHASHSEED=7 uv run --frozen python -m pytest -q --no-cov tests/golden/test_project033_review.py
PYTHONHASHSEED=37 uv run --frozen python -m pytest -q --no-cov tests/golden/test_project033_review.py
```

| Control | Evidence to inspect |
| --- | --- |
| [Valid input and fixed report](../../tests/golden/test_project033_review.py) | The bundled verifier accepts three proofs. RV001–RV008 each appear once. The goal reaches six of seven assertions. `step` has one caller and two invocations. `spare` is present in the table and never called. |
| [Review boundaries](../../tests/feature/test_lint_review.py) | A proof with the wrong conclusion gets zero findings and fails verification. An out-of-range slot prevents RV005, RV006 and RV008 from reporting a partial graph. A second caller removes RV005. |
| [Query contract](../../tests/feature/test_analysis.py) | Compare slot choice and disjoint pairs with linker results. Cross-check direct edges against a verified index. A comment-only rule must survive a decoder that raises on use. |
| [Policy](../../tests/feature/test_lint_packages.py) | Reverse import order in a diamond, contradict one incoming pin, combine opposite preferences with an independent API warning, exclude one participant and reject executable fields. |

The [fixed JSON](../../tests/golden/project033-review.json) comes from the R2
CLI with `lint --review-target backup review.mm --json`. Only the exact quoted
absolute entry path becomes `"review.mm"`. The test renders the readable fixture
with the CLI's JSON spacing and compares the complete line, including ordering.
The two R2 and two R3 runs agreed before normalization in the same directory.
Review changes against the old expectation. Explain changed evidence before
updating it. Never regenerate the expected result as part of a passing test.

## Historical R2 to R3 comparison · 22 December 2026

The source checkpoints were local prototypes. The release version remained
0.2.1. The following SHA-256 values identify the particular wheels used.

| Source | Wheel | SHA-256 |
| --- | --- | --- |
| `05375da3` | `0.2.1+review.2` | `66169bab68bcc792a793a31461fdc95605eeb80e0b6defe55f07f0766fba93ca` |
| `4bfdb451` | `0.2.1+review.3` | `774db2cedd9d9752312ebc380e3d02438892636c33b6e5bfb34be5fb1131dc88` |

Six paired invocations produced byte-identical JSON at identical paths. These
are observations on the specified inputs. The corpus participated in design,
so these measurements cannot estimate a false-positive rate.

| Input | Local proofs | Observations shared by R2 and R3 |
| --- | ---: | --- |
| Tree proofs, earlier foundation, four targets | 251 | 14 cross-mathbox pairs and 15 assertions outside the union |
| Same extension, later foundation, four targets | 251 | 2 pairs and 15 outside |
| Later foundation, five targets | 251 | 2 pairs and 10 outside |
| Four entries across 256 source files | 2,302 | 252 findings |
| set.mm before #5436 | 47,673 | RV004 × 924, RV005 × 9, RV007 × 1 |
| set.mm after #5436 | 47,673 | RV004 × 924, RV005 × 8, RV007 × 1 |

The first four rows are historical comparisons on external workspaces. They
are outside the repository test suite. For the two public inputs below, the
only dropped RV005 concerned `f1resrcmplf1dlem`. One timed process per version
on Linux with CPython 3.12.16, using GNU time, gave 16.91 s / 164264 KiB and
24.28 s / 307320 KiB before the change, 17.59 s / 164240 KiB and
28.83 s / 307300 KiB after it, in R2 then R3 order. CPU load was not isolated.
Retain the increased cost as an open issue. These are neither a speed target
nor an acceptance threshold.

## Optional whole-database replay

Use an unmodified copy of either linked file. The script reads the input and
compares the full report digest after replacing the quoted input path with
`"set.mm"`. Use a standalone input without a project descriptor or imports.
No network access is needed once the input is available.

Pinned inputs for set.mm #5436 · [Before](https://github.com/metamath/set.mm/blob/9eb2c7bd3bb273eb4754006881948d4621492258/set.mm) · [After](https://github.com/metamath/set.mm/blob/83661b14b4e482bc243976aa5aa08a19313bbd9d/set.mm)

```sh
uv run --frozen python - /path/to/set.mm <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

# SHA-256 of input bytes mapped to SHA-256 of normalized stdout on Linux.
expected = {
    # Before
    "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668":
        "d588e82ffdfb19d1f6c89da668304cffc6ecc484a49452d09bf0191e578c33da",
    # After
    "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002":
        "15911fb535baa2df7f906340c1181665e7b715801a42f93c3b8553397e817693",
}
entry = Path(sys.argv[1]).resolve()
digest = sha256(entry.read_bytes()).hexdigest()
if digest not in expected:
    raise SystemExit("Unknown input digest")
out = subprocess.check_output(
    [sys.executable, "-m", "skfd.cli", "lint", "--review", "--json", str(entry)]
)
normalized = out.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
if sha256(normalized).hexdigest() != expected[digest]:
    raise SystemExit("Unexpected review output")
print("Matched", digest)
PY
```

This checks the review output only. [Project 030](../../projects/030-incremental-proof-checking.en.md)
defines the separate procedures for proof acceptance.

## R4 lifetime and cache controls · 22 December 2026

[Design](../../projects/033-analysis-cache.en.md) · [中文](../../projects/033-analysis-cache.zh.md) · [API](../../docs/analysis.md)

Use the [pinned 48,618-proof database](https://github.com/metamath/set.mm/blob/4117c0ced28d4395f52d6f28021dbd4e7ee37e20/set.mm)
and the two pinned versions around #5436 linked above. Keep all three
outside the repository. Run on Linux with a Python environment containing
the current project. Pass the Python interpreter of a separate R3 installation
to compare stdout before path substitution. The [driver](replay.py) also
checks a fixed digest for each input and a fixed R3 digest for its report,
so that installation is optional. It never rewrites the supplied files.

```sh
uv run --frozen python -m pytest -q --no-cov tests/feature/test_analysis_cache.py \
  tests/feature/test_analysis.py tests/feature/test_lint_packages.py \
  tests/feature/test_lint_review.py tests/feature/test_style.py \
  tests/feature/test_interop.py tests/golden/test_project033_review.py
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r3-python /env/r3/bin/python --runs 3
uv run --frozen python benchmarks/project033/replay.py /data/before.mm \
  --after /data/after.mm --r3-python /env/r3/bin/python
```

The driver creates a new workspace and cache for each repetition, launches
one fresh process per measurement and fixes `PYTHONHASHSEED=7`. Each phase
runs `lint --review --json` with the default seven rules. The edit replaces
the file at the same path. Copying and independent result checks occur outside
the timed region. Wall time includes process startup, review and JSON output.
Linux `wait4` supplies peak RSS. Cold means no R4 data on disk. The OS page
cache was left alone and CPU scheduling was shared. Use the figures to describe
these runs, not to set a performance threshold.

R3 ran from the baseline wheel identified above, R4 from the experimental
`0.2.1+review.4` wheel. The package version in source is unchanged. CPython
3.12.16 produced the following results on the 52,306,702-byte database. All
twelve outputs matched at the same path within their repetition. Each report
covered 3,090 axiomatic statements and 48,618 theorems, with 966 RV004,
eight RV005 and one RV007 finding.

| Mode | Wall time in three runs (s) | Median (s) | Median peak RSS (MiB) |
| --- | --- | ---: | ---: |
| R3 | 29.682 / 26.479 / 25.960 | 26.479 | 306.2 |
| R4, no cache | 24.648 / 25.701 / 23.526 | 24.648 | 203.8 |
| R4, create cache | 30.150 / 23.007 / 28.757 | 28.757 | 213.4 |
| R4, reuse cache | 21.335 / 17.933 / 19.089 | 19.089 | 213.1 |

The initial run wrote 44,982 slot histograms and reused 3,636 within that
run. The second process reused 48,618, wrote none and still read the entire
source. The SQLite file occupied 22,405,120 bytes. For a single run, creating
a cache cost more at the median than leaving caching off. The default remains
off. Statistics are separate from the report. No wall time is asserted in CI.

To include RV008 on the same large input, add `--review-target amgmlemALT
--review-target amgmlem` in that order. The R3, R4 cold and R4 warm reports
matched byte for byte. Across 51,708 assertions the caller map contained
1,539,708 distinct caller and callee pairs. The targets contributed 8,411
and 15 assertions respectively. The full report, normalized as above, had
SHA-256 `2cd97abd5f6a30ec98e67337313539f2f2c45172d5502005ef1cadf1e0ec2e24`.
Peak RSS in this single control was 429,808 / 345,096 / 344,820 KiB.
The cost of serializing the caller map is included. This case is separate
from the default seven-rule timing.

The small controls compare indexed and unindexed contract projection, retain
a public snapshot across CLI retirement, vary code, bindings, notes, includes,
import order, payloads, pins, policy and target order, and cover locked and
damaged caches. The R2 golden report remains unchanged. An additional local
differential exercise compared exit status and both output streams on 403
small generated inputs. R3, uncached R4 and two R4 passes sharing one evolving
cache agreed. These comparisons cover measured inputs, not arbitrary sources.

### Same-path replacement and import reuse

In the separate #5436 replay, the before input produced 934 findings and
the after input produced 933. The RV005 finding for `f1resrcmplf1dlem`
disappeared. The after input reused 47,669 slot histograms and required
four new decodes across 47,673 proofs. R3 took 28.631 s and 307,300 KiB,
R4 took 17.727 s and 214,084 KiB with the preceding cache. All reports
matched their respective R3 controls. This is one paired edit observation.
The number of misses counts decoder inputs, not theorems judged equivalent.

The four historical extension workloads also matched R3 with and without
the cache. A 251-proof extension importing the 48,618-proof set.mm foundation
took 7.57 s without caching, 8.07 s creating the cache and 1.20 s on reuse.
An alternate foundation forced a new provider summary while all 251 local
compressed proofs retained their slot counts. Findings changed from 30 to 18.
Adding a fifth target reduced the total to 13. The four entries spanning 256
source files retained 252 findings. These external sources are not required
for the public database replay.

R4 wheel SHA-256 `1eae96a95a3e2fd0f818cd8f04dc7e394591f9639e66f1bcab25fb1d9a291cb1`.

## R5 statement block controls · 22 December 2026

[Design](../../projects/033-statement-blocks.en.md) · [中文](../../projects/033-statement-blocks.zh.md) · [Counter definitions](../../docs/analysis.md)

Use the same three complete inputs and a separate R4 installation. The current
environment runs R5. Keep the supplied files outside the repository.

```sh
uv run --frozen python -m pytest -q --no-cov tests/feature/test_analysis_blocks.py \
  tests/feature/test_analysis_cache.py tests/golden/test_project033_review.py
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r4-python /env/r4/bin/python --warm-pairs 3
uv run --frozen python benchmarks/project033/replay.py /data/before.mm \
  --after /data/after.mm --r4-python /env/r4/bin/python
uv run --frozen python benchmarks/project033/scope_probe.py /data/set.mm \
  --r4-python /env/r4/bin/python
```

The paired mode of [replay.py](replay.py) measures one uncached R5 run,
fills separate empty caches in R4 then R5 order, then alternates process
order for the warm pairs. Each run checks the pinned R3 output digest.
Compare stdout before path substitution at each state of the same entry.
Use Linux, CPython 3.12.16, fresh processes, shared CPUs and the same
`wait4` protocol as R4 above. All nine reports for the main input agreed.
Each contained 975 findings. The SHA-256 of the experimental
`0.2.1+review.5` wheel was
`083ff38c593fdb4983f2117c1cc68cf4415bd5f3a2a199ca6a2ce1def3ff89c6`.

| Mode | Wall time (s) | Median or only sample (s) | Peak RSS, median or only sample (MiB) | Cache (MiB) |
| --- | --- | ---: | ---: | ---: |
| R5 uncached | 22.869 | 22.869 | 204.5 | 0 |
| R4 cold | 30.300 | 30.300 | 213.4 | 21.4 |
| R5 cold | 32.628 | 32.628 | 214.4 | 43.1 |
| R4 warm | 19.096 / 19.545 / 19.907 | 19.545 | 213.1 | 21.4 |
| R5 warm | 15.914 / 15.910 / 15.343 | 15.910 | 217.7 | 43.1 |

R5 restored 943 blocks, 51,708 frame projections and 48,618 compressed
proof counts on every warm run, with no writes or fallbacks. The median
wall time fell 18.6% relative to warm R4. Initial population took longer
and storage rose from 22,405,120 to 45,191,168 bytes. These are shared-host
observations. The default remains uncached.

### Propagation controls

[scope_probe.py](scope_probe.py) modifies a temporary copy and compares
every contract in declaration order against uncached R4. It includes line,
label, kind, conclusion, interleaved named hypotheses and sorted disjoint
pairs. It compares the restored state to the original baseline. It selects
`FRAMES` alone. The CLI report is a separate control.

On line 104002 the edit adds `A` to `$d c f g h k n t u v w x y z B $.`.
One lexical miss and two scope misses led to 85 fresh projections and
51,623 reused projections. Exactly 30 contracts gained mandatory disjoint
pairs, including `cantnfs`. Both versions still gave the same 975 findings.
On undo, all 943 lexical blocks hit but two scope misses forced 62 fresh
projections. All contracts returned to their original values. A counter
of lexical hits alone would miss this case.

The last control inserts an unused variable and `$f` on the same line as
`wph` near the root. It changes no contract. The one new lexical block and
942 incoming scope misses still force all 51,708 projections. This measures
the conservative limit of the current key. Any narrower key would need to
account for a newly available floating hypothesis, stack positions that
move and variables introduced by essential hypotheses.

In the separate #5436 experiment the after version reused 904 of 913 blocks
and 49,728 of 50,681 projections. Nine lexical misses forced 953 fresh
projections with zero additional scope misses. Both versions decoded four
new slot histograms and dropped the expected RV005 on `f1resrcmplf1dlem`.
R4 took 16.480 s and R5 16.264 s. A single pair this close does not establish
a speed advantage. Even with full lexical and frame reuse, static checks,
binding, graph construction and rule evaluation still run.

The complete two-target report for `amgmlemALT` and `amgmlem` also matched
the R3 and R4 control, including all 1,539,708 caller and callee pairs.
The four historical extension workloads matched the saved reports. The
256-file case reused 1,600 of 2,302 projections on the second pass, with
all 163 eligible blocks hitting. Short files and blocks with includes
preserve the ordinary projection path. These observations concern review
and provide no proof verdict.

## R6 dependency and propagation controls · 22 December 2026

[Design](../../projects/033-frame-dependencies.en.md) · [中文](../../projects/033-frame-dependencies.zh.md) · [Counter definitions](../../docs/analysis.md)

Use the three pinned inputs above. For matched measurements install R5
from `e251442` in a separate environment and run the drivers with R6.
The cached mode of [replay.py](replay.py) compares complete stdout at the
same path and checks the normalized R3 digest. With `--unused-root` the last
pair uses a temporary copy with a fresh variable and float on the `wph`
line. Retain the same expected report as for the unchanged input.

```sh
uv run --frozen python -m pytest -q --no-cov tests/feature/test_analysis_dependencies.py \
  tests/feature/test_analysis_blocks.py tests/feature/test_analysis_cache.py \
  tests/golden/test_project033_review.py
uv run --frozen python benchmarks/project033/scope_probe.py /data/set.mm \
  --r5-python /env/r5/bin/python
uv run --frozen python benchmarks/project033/scope_probe.py /data/before.mm \
  --after /data/after.mm --r5-python /env/r5/bin/python
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r5-python /env/r5/bin/python --warm-pairs 3 --unused-root
uv run --frozen python benchmarks/project033/replay.py /data/before.mm \
  --after /data/after.mm --r5-python /env/r5/bin/python
```

[scope_probe.py](scope_probe.py) runs in fresh processes, recording each
`Contract.from_active` call under the current assertion's label. This
instrumentation runs outside the CLI timings. Compare every named row,
including its position, to uncached R5. The scope log's `changed_count` is
relative to the original. Undo therefore has zero remaining differences.
The before and after #5436 control ignores line shifts only when finding
which assertions changed across versions. It checks all lines when comparing
two implementations at the same version.

| Workload | R5 fresh projections | R6 fresh projections | R6 direct restores | R6 restores after individual checks |
| --- | ---: | ---: | ---: | ---: |
| Local disjoint group | 85 | 30 | 51,623 | 55 |
| Undo that edit | 62 | 25 | 51,646 | 37 |
| Unused root float | 51,708 | 0 | 51,662 | 46 |
| Exchange the declarations of `wph` and `wps` | 51,708 | 5,144 | 29,828 | 16,736 |
| Complete replacement across #5436 | 953 | 2 | 49,728 | 951 |

The unused float requires just one lexical write and zero downstream scope
misses. Swapping the declarations reverses the first two hypotheses exactly
where both occur. This is an analysis perturbation. Its proofs are not
re-encoded or submitted to a verifier. On #5436 the only reprojected labels
are `f1resrcmplf1dlem` and `f1resfz0f1d`. The former has a changed conclusion.
The latter has the same conclusion, requiring dependency validation.

### CLI observations

Linux, CPython 3.12.16, `PYTHONHASHSEED=7` and shared CPUs. Same process and
RSS protocol as R5. The R6 experimental wheel `0.2.1+review.6` has SHA-256
`b25d72e8231e480429de700525711501eadf291ba81331b0bf1806fb943e1982`.
The R5 wheel is identified above. All eleven outputs on the main input
and its unused-float variant agreed byte for byte, with 975 findings.

| Mode | Wall time (s) | Median or only sample (s) | Peak RSS, median or only sample (MiB) |
| --- | --- | ---: | ---: |
| R6 uncached | 22.683 | 22.683 | 204.5 |
| R5 cold | 29.844 | 29.844 | 214.7 |
| R6 cold | 36.340 | 36.340 | 214.7 |
| R5 warm | 16.878 / 15.434 / 18.808 | 16.878 | 217.5 |
| R6 warm | 17.471 / 17.911 / 17.966 | 17.911 | 217.6 |
| R5 unused root | 20.653 | 20.653 | 216.3 |
| R6 unused root | 16.504 | 16.504 | 217.5 |

Storage after population grew from 45,191,168 bytes to 62,484,480 bytes.
The single #5436 post-edit pair measured 16.452 s for R5 and 17.045 s for
R6. Both gave 934 findings before and 933 after. The two-target report
including RV008 and all four external workloads matched as well. All 2,302
projections in the 256-file case were restored, including 702 through
individual checks. These observations support narrower invalidation. The
unmodified warm median and the #5436 pair show no general latency gain.
Keep caching optional.

## R7 ordered call graph · 22 December 2026

[Design](../../projects/033-call-graph.en.md) · [中文](../../projects/033-call-graph.zh.md) · [Counters](../../docs/analysis.md)

Use the same three immutable inputs and R6 wheel above. Install the R7
experimental wheel separately, or use its source checkout for the candidate.
Run both processes on the same host. The pair driver uses new processes,
independent directories, and alternating order after cold population.
Its R3 comparison substitutes only the quoted absolute path. Time includes
startup, static checks, rule execution and stdout. The extra probes are
correctness and attribution controls. Keep their times separate.

```sh
uv run --frozen python -m pytest -q --no-cov tests/feature/test_analysis_usage.py
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r6-python /env/r6/bin/python --warm-pairs 3 --unused-root
uv run --frozen python benchmarks/project033/replay.py /data/before.mm \
  --after /data/after.mm --r6-python /env/r6/bin/python
uv run --frozen python benchmarks/project033/usage_probe.py /data/set.mm \
  --r6-python /env/r6/bin/python
uv run --frozen python benchmarks/project033/usage_probe.py /data/before.mm \
  --after /data/after.mm --r6-python /env/r6/bin/python
```

For CPU sampling, use an existing warm private cache of the candidate for
the same entry path. Repeat with the R6 interpreter and its own warm cache.
The sampler uses a Linux CPU timer with a 3 ms interval and one attribution
per delivered sample. Deferred delivery, interpreter overhead and shared CPU
load limit precision. Compare stdout to the original invocation.

```sh
export PYTHONHASHSEED=7
unset SKFD_PATH PYTHONPATH
python -m skfd.cli lint --json --review-cache /tmp/my-private-cache /data/set.mm > baseline.json
python benchmarks/project033/phase_probe.py --review-cache /tmp/my-private-cache /data/set.mm > sampled.json
cmp baseline.json sampled.json
```

### What the graph probe checks

The [probe](usage_probe.py) runs an uncached reference and a cached candidate
at the same temporary path. For every input compare first-use-ordered outgoing
counts, the transpose in caller order, explicit references, literal predecessor
sites, declaration line numbers, formulas, label owners, one selected closure
and the default report. Compare all page postings to the dense reverse query.
Track each call to `_Session.counts` and its current declaration independently
of the cache counters. These inputs have compressed proofs throughout.

Change only `( wl-dfclel.basic ) ACDF $.` to `( dfclel ) ACDF $.` at
`wl-dfclel.just` in the temporary copy. The earlier literal frame is a
controlled way to change one edge. The test makes no claim about a suitable
replacement, axiom constraints, author intent or proof acceptance. The
default report stays the same while the two orientations and the closure
of `wl-dfclel` change. The assertions in that closure fall from 278 to
276. Reverting restores the original relation digests.

### Results on the experimental wheel

R7 wheel `0.2.1+review.7` has SHA-256
`112b96b06620db01e68f84d12b7d8a528a39020f4416804a3072b411308e9023`.
The pinned R6 wheel is identified above. Linux, CPython 3.12.16, hash seed 7,
shared CPUs, other checks running concurrently, filesystem cache retained.

| Operation | R6 wall time (s) | R7 wall time (s) | R7 rows computed | R7 pages rebuilt |
| --- | ---: | ---: | ---: | ---: |
| Initial population | 35.104 | 36.897 | 48,618 | 446 |
| Warm runs | 17.076 / 17.167 / 19.576 | 14.769 / 15.311 / 17.883 | 0 | 0 |
| Unused root float | 18.251 | 15.079 | 0 | 0 |
| Complete #5436 edit | 17.000 | 15.223 | 4 | 10 |

The warm median fell by 10.8% on this run. Median warm peak RSS rose from
217.8 to 240.2 MiB. Cold database size rose from 62,484,480 to 72,364,032
bytes. Uncached R7 took 24.068 s. A single measurement after each kind of
edit cannot establish a general latency gain. Retain opt-in caching.

The two sampled runs gave 3,611 and 3,464 samples. Compressed slots, call
graph work and the residual `_declare` bucket together took 25.3% and
19.7% respectively. Static checks took 20.5% and 21.1%. Sparse reverse
queries fell from 1.16% to 0.14%. These categories reflect the nearest
recognized stack frame. They include data movement and bookkeeping.

All 11 outputs on 4117c0ce and its unused-root variant matched R3 with
975 findings. The seven outputs covering #5436 matched the two pinned R3
digests with 934 then 933 findings. On that real edit, four outgoing rows
changed. The four observed slot requests were for exactly those proofs,
including the relocated `f1resfz0f1d`. Ten of 440 reverse pages changed,
including changes of caller order. On the four external workspaces,
uncached, cold and warm outputs still matched the stored R3 reports.
The 256-file workload reused all 2,302 caller rows and 20 reverse pages.

## R8 descriptions and name reads

Use the [R8 design and acceptance criteria](../../projects/033-description-dependencies.en.md).
Run with the candidate on the current interpreter and the R7 reference
installed at `$R7` (the absolute path of its Python executable).
`--r7-python` runs the peer out of process with the same input path.
Supply the full main file and #5436 files pinned above.

```sh
uv run --frozen python -m pytest -q --no-cov tests/feature/test_analysis_descriptions.py
uv run --frozen python benchmarks/project033/description_probe.py /data/set.mm \
  --r7-python "$R7"
uv run --frozen python benchmarks/project033/description_probe.py /data/before.mm \
  --after /data/after.mm --r7-python "$R7"
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r7-python "$R7" --descriptions --warm-pairs 3
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r7-python "$R7" --unused-root --warm-pairs 5
uv run --frozen python benchmarks/project033/replay.py /data/before.mm \
  --after /data/after.mm --r7-python "$R7"
PYTHONHASHSEED=7 uv run --frozen python benchmarks/project033/name_cost.py /data/set.mm
```

Use `description_probe.py` to compare the three rules with uncached R7.
It independently counts calls to the scanner, `description` and `has_assertion`
during the plan. After the plan, read all raw words, reconstruct syntax and
check absolute lines, ordered occurrences, visible membership and the entire
report. For small deltas it maps the actual scanner inputs back to their
current labels. The high fan-out case intentionally breaks proof references
in a temporary copy. Run it only as a description experiment.

Use `replay.py` for CLI timing, including process startup, static checking
and output. The original default review digests are from R3. The
`--descriptions` digest is the R7 result selecting exactly RV001, RV002,
RV003. No targeted proof is implied by those flags. Both comparisons
require identical stdout at the same path. `name_cost.py` isolates one
batch on an already collected snapshot. Alternate direct queries for
every distinct name with validation of a populated cache. Exclude input
collection and block digest construction from this microbenchmark.
Neither its CPU times nor the count of avoided lookups measures CLI speed.

### Experimental results on 22 December 2026

The candidate wheel `0.2.1+review.8` has SHA-256
`5c23030476a01703d3112752cd70d884f40913bd1bbd962f0b9b540e251a3874`.
This identifier belongs to a local build. The release version is unchanged.
The R7 wheel is identified above. Linux, CPython 3.12.16, seed 7, shared
CPUs, other checks running concurrently, separate private caches for each
version, alternating warm order, filesystem cache retained.

On the unchanged main file the lexical pass restored 47,815 distinct texts.
There were 3,893 additional readers of an already encountered text.
All 9,575 spellings were retained. R7 had called `description` 155,124
times and `has_assertion` 22,218 times. No rule in the selection emitted
a finding. On #5436 only two texts were scanned and no spelling needed
a new lookup. The full run also rebuilt two contracts and four outgoing
call rows, matching R7.

An early attempt rebuilt a JSON list from all declarations on every batch.
In a repeat with 15 alternations its median CPU cost was 57.56 ms, versus
14.39 ms for direct lookups. The final design took 10.45 ms versus 13.04 ms
in its independent 15-pair control. The cost of comparing names is small
relative to the cost of reading the whole entry.

For RV001–RV003, warm wall times were 11.169 / 12.355 / 11.177 seconds
on R7 and 8.302 / 8.830 / 8.068 seconds on R8. The 25.7% median reduction
includes lexical block reuse. R7 created no local database for this plan,
while R8 used 24,780,800 bytes. Cold wall time rose from 11.288 to
14.493 seconds. Keep the cache opt-in.

On the full default review of the main database, a three-pair run gave
warm medians of 16.765 s (R7) and 17.800 s (R8). Repeating with five
pairs gave 17.283 s and 16.360 s. Keep both runs because of shared-host variation.

| Trial | R7 warm runs in seconds | R8 warm runs in seconds |
| --- | --- | --- |
| First | 23.759 / 16.765 / 15.896 | 17.800 / 18.444 / 14.838 |
| Repeat | 18.623 / 18.822 / 15.326 / 17.283 / 16.388 | 15.905 / 16.751 / 15.080 / 16.626 / 16.360 |

The eight-run medians were 17.024 s and 16.493 s. Median warm peak RSS changed
from 240.1 to 253.1 MiB. Database size rose from 72,364,032 to 75,051,008
bytes. All default outputs on the main input and its unused-root variant
still match R3 with 975 findings. The real change took 20.174 s on R7
and 16.363 s on R8, a single comparison. These samples do not establish
a general speedup. One separate pair of warm CPU profiles attributed
578 of 3,530 and 196 of 3,038 samples to descriptions and the three
associated rules. The static checker alone accounted for 676 R8 samples.

## R9 static checks

See the [entry conditions](../../projects/033-static-checks.en.md).
Use a Python interpreter with the R8 wheel at `$R8` and R9 as the current
interpreter. Use the three unmodified inputs pinned above.

```sh
uv run --frozen python -m pytest -q --no-cov tests/feature/test_analysis_static.py
uv run --frozen python benchmarks/project033/static_probe.py /data/set.mm \
  --r8-python "$R8"
uv run --frozen python benchmarks/project033/static_probe.py /data/before.mm \
  --after /data/after.mm --r8-python "$R8"
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r8-python "$R8" --unused-root --warm-pairs 5
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r8-python "$R8" --descriptions --warm-pairs 3
uv run --frozen python benchmarks/project033/replay.py /data/before.mm \
  --after /data/after.mm --r8-python "$R8"
uv run --frozen python benchmarks/project033/repeat_edit.py "$R8" 5 /data
```

The CPython probe wraps the original compressed encoding check on both
versions and the explicit-name collection on R9. Observe the labels
directly from the checking loop, then reconcile them with the counters.
`live_name_checks` counts proofs entering the reference loop, including
proofs with fresh syntax. Whole-block set checks still run. Compare exit
status and stdout bytes at one path against uncached R8. Keep timing
separate from instrumentation. The default timings also enforce the R3
normalized stdout digests. `repeat_edit.py` builds an independent cache
per version on `before.mm`, copies that cache before every measurement
and times the CLI on `after.mm`. Alternate the order and exclude the copy.

### Experimental results on 22 December 2026

The R8 wheel is identified above. Two local builds of `0.2.1+review.9`
were measured. The release version is unchanged.

| Stage | Wheel SHA-256 |
| --- | --- |
| Block only | `fb0f47f043b983479422759a7bebf5986badb9ab01b02c4b3eae327cd6640240` |
| Block and individual syntax | `733d91f74aa8bdee02e99fb4ae08db42875c13351b63e222644950f19c46ce6a` |

The original database has 943 blocks and 204,749 non-scope bodies,
including 48,618 compressed proofs. The warm run reused all of them.
Editing the description of `idi` changed one lexical block and scanned one
text. All 943 static records still applied. The only new finding was RV003
on `idi`. Removing `df-topgen` 103,597 lines before `tgval` caused one
failed guard. The first design invoked the encoding checker 270 times.
The second invoked it zero times, rechecking references in 270 proofs.
Both returned only MM005 at line 315605 with no review and status 1.
Restoring the label at EOF and inserting two leading lines moved the
error to 315607. Restoring the original bytes recovered the original 975
findings. The unused root float required 40 individual name checks and
zero encoding checks or frame builds.

On #5436 the block-only design repeated 925 of 47,673 encoding checks.
With the second level, only `f1resrcmplf1dlem`, `f1resrcmplf1d`,
`f1resfz0f1d` and `pthhashvtx` reached the encoding checker. Another 921
proofs needed individual name checks. Two texts, two frames, four outgoing
rows and ten reverse pages were rebuilt. Both versions returned 934 then
933 findings. On the four external workloads all 12 outputs matched R3.
The 256-file workload reused 1,600 static proofs and checked 702 afresh.

Linux, CPython 3.12.16, seed 7, shared CPUs, retained filesystem cache,
fresh processes and separate databases. Other checks ran concurrently.

| Trial | R8 wall seconds | R9 wall seconds |
| --- | --- | --- |
| Default cold | 40.578 | 42.068 |
| Default warm | 15.297 / 14.874 / 17.250 / 16.203 / 13.897 | 13.438 / 15.051 / 15.923 / 12.231 / 12.862 |
| Unused root float | 13.883 | 14.617 |
| RV001–RV003 cold | 13.914 | 16.683 |
| RV001–RV003 warm | 7.192 / 7.321 / 7.228 | 6.259 / 5.608 / 6.093 |
| #5436 after one warm pair | 14.432 | 14.320 |

The default warm median fell 12.2% from 15.297 to 13.438 seconds.
Median peak RSS rose from 253.2 to 254.9 MiB. Initial cache size rose
from 75,051,008 to 79,007,744 bytes. Uncached R9 took 24.198 seconds.
For the three description rules the warm median fell from 7.228 to 6.093
seconds. In a separate pair of CPU profiles the static category went
from 706 of 3,001 samples to 291 of 2,250, including 121 in reuse.
Sampling shares do not measure absolute phase time.

Restoring the pre-edit cache for each #5436 trial produced 14.281 / 12.696 /
11.785 / 12.308 / 13.644 seconds on R8 and 12.657 / 13.997 / 13.095 /
11.350 / 12.180 seconds on R9. All five R9 trials repeated four syntax
checks. The 12.696 and 12.657 second medians differ by only 0.3%.
This control supports a reduction in repeated work. It does not establish
a consistent end-to-end improvement on edited input. Keep reuse opt-in.

## R10 static name visibility

Read the [design and acceptance criteria](../../projects/033-static-visibility.en.md).
Use the pinned complete set.mm and the two #5436 files above. Install the
R9 baseline in a separate environment with its Python executable at `$R9`.
Use the current interpreter for the R10 candidate. The probes require normal
CPython assertions. The timing harness uses Linux `wait4`.

```sh
uv run --frozen python -m pytest -q --no-cov tests/feature/test_analysis_static.py
uv run --frozen python benchmarks/project033/visibility_sweep.py
uv run --frozen python benchmarks/project033/static_probe.py /data/set.mm \
  --r9-python "$R9" --fanout
uv run --frozen python benchmarks/project033/static_probe.py /data/before.mm \
  --after /data/after.mm --r9-python "$R9"
uv run --frozen python benchmarks/project033/replay.py /data/set.mm \
  --r9-python "$R9" --unused-root --warm-pairs 5
uv run --frozen python benchmarks/project033/repeat_edit.py "$R9" 5 /data
uv run --frozen python benchmarks/project033/repeat_edit.py "$R9" 3 /data --deletions
PYTHONHASHSEED=7 uv run --frozen python benchmarks/project033/reader_cost.py /data/set.mm
```

- `visibility_sweep.py` uses a fixed proof sequence with three names.
  Give each name four possible assertion positions, four possible essential
  hypothesis positions or no declaration. Compare the two checkers and the
  exact ordered loop labels against independently specified visibility
  intervals, including unused slots and multiple errors within one proof.
- `static_probe.py` with `--r9-python` keeps two independent caches at the
  same source path. It derives the expected readers from the original R9
  encoding checker's cold headers. Both versions must return the same bytes
  and status. For each deletion, require the R10 ordered loop labels and
  diagnostic labels to equal the entire expected reader list in order.
  `--r8-python` retains an uncached reference option. `--fanout` runs three
  additional independent removals. These probes inspect CPython frames.
  The R9 section above records the previous script at commit `654c2ae`.
- `repeat_edit.py` copies the pre-edit cache for every timed process.
  `--deletions` removes one line from the original main file per trial.
  Require the R9 error digest and status 1. The separate instrumented
  `df-topgen` case follows the edit to `idi` and has a different input hash.
- `reader_cost.py` measures process CPU inside publication of cold reader
  records and sums their SQLite value lengths. This subset includes row
  transposition, layout hashing, compression and writes. It excludes proof
  key construction, syntax checking, later transaction commit and file
  allocation overhead. The complete CLI timings include those costs.

### Experimental results on 22 December 2026

All three local candidates have version `0.2.1+review.10`. Use SHA-256 to
distinguish them. The repository release version is unchanged.

| Candidate | Wheel SHA-256 |
| --- | --- |
| Schedule every distinct name on a miss | `bd5214322588602396a978e3ef14cf0ba7a5316c8ccfd5b048bfa7235c038239` |
| Restrict failed guards to missing names | `e44ddea54c89b2d77b8bd60a5e6f7bd7b530f62202e7369338940947ed549804` |
| Also reuse the relative order of relevant declarations | `d46b976c2ee9ec2505832eb297a985e295da675419e7eb90a5ceaf6a6b30e2c0` |

The 729-case sweep observed 728 index hits after the first five fresh proofs,
2,486 ordered checks and 1,154 proofs covered without an ordered loop.
There were 2 / 21 / 58 / 243 / 405 cases with 0 / 1 / 2 / 3 / 4 failing
proofs respectively. All labels and first-error messages matched the model.

The following counts exclude the complete initial walk. Scheduled checks
count names at individual proof sites, separate from whole-block checks
and the original ordered loop. Indexing is another independent cost.

| Change | Ordered R9 loops | Ordered R10 loops | First scheduled | Filtered scheduled | Final scheduled | Final rows indexed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Warm or description only | 0 | 0 | 0 | 0 | 0 | 0 |
| Unused root float | 40 | 0 | 21 | 21 | 0 | 0 |
| Remove `df-topgen` | 270 | 1 | 1,643 | 375 | 1 | 0 |
| Late repair and two extra lines | 258 | 1 | 1,765 | 497 | 1 | 0 |
| Remove `ax-1` | 9,131 | 165 | 55,810 | 185 | 185 | 0 |
| Remove `wi` | 46,690 | 11,651 | 458,231 | 11,671 | 11,671 | 0 |
| Remove `wcel` | 45,682 | 36,588 | 492,474 | 36,812 | 36,812 | 0 |
| #5436 | 925 | 4 | 6,728 | 6,728 | 6,728 | 925 |

All four deletion lists matched the baseline cold headers exactly.
Only `tgval` produced MM005 after removing `df-topgen`. The misplaced
declaration at EOF did not repair it. The two lines were 315605 and
315607. Both returned 1 and no review. Undo recovered all 975 findings.
The four ordered loops on #5436 were exactly the four new syntax checks
identified in R9. Another 921 proofs in the nine changed blocks were
covered by the reader index. The 934 and 933 findings match R3.

Linux, CPython 3.12.16, hash seed 7, shared CPUs under varying concurrent
load, alternating warm and edited order. Times include full command
startup and output. CPU is user plus system time. The cold trial is a
single pair from the default replay. Temporary database copies for the
repeated edits were outside the timing interval.

| Input | Pairs | R9 median wall / CPU seconds | R10 median wall / CPU seconds |
| --- | ---: | ---: | ---: |
| Cold | 1 | 58.179 / 48.446 | 68.552 / 45.428 |
| Warm | 5 | 16.329 / 14.302 | 17.073 / 15.080 |
| #5436 | 5 | 17.608 / 14.582 | 20.849 / 16.806 |
| Remove `df-topgen` | 3 | 10.984 / 9.739 | 10.272 / 9.102 |
| Remove `wcel` | 3 | 12.309 / 10.866 | 18.606 / 13.164 |

The five warm wall observations in seconds were 16.329 / 15.466 / 28.402 /
17.399 / 14.434 for R9 and 15.528 / 17.073 / 16.422 / 21.155 / 20.329
for R10. On #5436 the corresponding samples were 30.356 / 33.034 / 17.608 /
16.428 / 14.692 and 33.723 / 19.255 / 21.789 / 20.849 / 20.696.
The broad ranges make latency ratios particularly sensitive to host load.

The cache grew from 79,007,744 to 83,537,920 bytes. Warm median peak RSS
rose from 254.9 to 256.5 MiB. In a separate cold run the 943 index records
contained 461,578 block and name pairs and 1,577,272 proof and name pairs.
Stored value lengths totaled 3,649,705 bytes, within 6,817,774 bytes across
the static table. Publication took 2.6854 of 49.9685 CPU seconds. Unchanged
blocks do not read these records. Removing `wcel` needed 907 of them. On
this control lower ordered loop counts coincided with higher CPU time.
Keep caching opt-in and measure the cost of loading individual columns
before changing the storage layout.

## R11 static index storage

Run the R11 candidate against `b0b91d8` (R10) at one absolute input path
with independent caches. Supply the same three pinned files used for R10.
Use the older commits for historical script versions. In particular,
`repeat_edit.py` now labels the reference R10 and the candidate R11.

```bash
export PYTHONHASHSEED=7
cd benchmarks/project033
"$R11" static_probe.py /data/set.mm --r10-python "$R10" --fanout
"$R11" static_probe.py /data/before.mm --after /data/after.mm --r10-python "$R10"
"$R11" repeat_edit.py "$R10" 5 /data --deletions --warm-pairs 5
"$R11" repeat_edit.py "$R10" 5 /data
"$R11" visibility_sweep.py
"$R11" row_sweep.py
"$R11" reader_cost.py /data/set.mm
"$R11" locator_probe.py /data/before.mm /data/after.mm
for python in "$R10" "$R11"; do
  "$python" reader_phases.py /data
  "$python" reader_phases.py /data --edit
done
cache=$(mktemp -d)
"$R11" -m skfd.cli lint --review --json --review-cache "$cache" /data/set.mm > "$cache/out.json"
"$R11" column_probe.py /data/set.mm "$cache" --runs 5
```

The local R11 pilot wheel had SHA-256
`029d4e8fb9a1d35eac93d8cfe7f89e1e416eaa2687ed453fe5fd42bd8dea5b97`.
The final wheel had SHA-256
`5ca96c11dfdfe391554e1ff51112c7fee746f386196fe1b144a64f182a96f77e`.
Both use experimental version `0.2.1+review.11`. Repository release
metadata is unchanged.

### Controls on 22 December 2026

The cold pass over set.mm saw 48,618 proofs, 51,708 assertions, 943
blocks and 975 findings. For each independent deletion require the entire
ordered loop label list to equal the R10 cold headers. Require identical
stdout bytes, status 1 and empty review. Measure actual spelling requests
and count positions before projection. Stored lengths include the record
checksum. These byte counts exclude the database keys and SQLite overhead.

| Omitted name | R10 decoded pairs | R11 decoded pairs | Column value bytes | All static values read, bytes |
| --- | ---: | ---: | ---: | ---: |
| `df-topgen` | 8,247 | 1 | 42 | 1,604,899 |
| `ax-1` | 227,813 | 165 | 314 | 1,626,482 |
| `wi` | 1,532,015 | 11,651 | 7,256 | 1,792,644 |
| `wcel` | 1,561,597 | 36,588 | 7,370 | 1,796,555 |

Each deletion accessed one column and no forward pages. The static probe
removes `df-topgen` after the description edit. A declaration at EOF and
two more leading lines move MM005 from line 315605 to 315607. The timing
control starts from the unmodified database for both deletions. The unused
root float required no proof indexing, scheduled checks or frame builds.
The unchanged warm pass read 1,604,294 bytes of guards alone.

For #5436, R10 rebuilt 925 rows over nine blocks. R11 appended four rows
with 225 distinct proof/name pairs across 158 spellings. It restored 921
rows with 27,493 pairs from 23 pages. The pilot tested all 27,493. Sharing
successful checks until expiry restored the original 6,728 scheduled
tests. Total static value reads fell from 3,315,742 in the pilot to
2,104,860 bytes. The 181 static writes in the final edit used 43,806 bytes.
Both versions agreed on the four ordered loops and 934 then 933 findings.
After that edit, remove `wcel` and compare with a fresh lexer traversal.
Two columns delivered 35,923 positions for 35,919 current readers. Undo
restored 933 findings with no reader loads.

The 729 visibility cases reproduced the R10 labels and messages. The
separate row sweep shuffles 32 proofs, replaces one, removes one then six
names and restores the input in each of 200 cycles. It observed 200 new
rows, 6,200 restored rows and 12,800 expected failing proofs across 400
invalid inputs. It decoded 8,855 positions across the narrow deletions
for 6,400 current readers. Retained older positions and repeated loads
both count. It exercised 799 broad scans. The sweep uses short blocks.

### Costs and choices

`locator_probe.py` uses all 47,673 proofs in the earlier #5436 input and
the actual 925 digest requests in the changed blocks. Match all digest
bits regardless of the bucket width. Simulate the same packed locator
format, compression level and checksum length as the store.

| Prefix bits | Stored records | Stored bytes | Requested buckets | Value bytes read | Entries decoded |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 256 | 1,731,479 | 247 | 1,672,621 | 46,053 |
| 10 | 1,024 | 1,828,381 | 619 | 1,119,161 | 29,209 |
| 12 | 4,096 | 2,110,882 | 845 | 461,739 | 10,525 |
| 14 | 15,465 | 2,917,698 | 899 | 196,947 | 3,487 |
| 16 | 33,919 | 4,224,062 | 917 | 123,812 | 1,546 |

We chose 12 bits to reduce read volume while limiting the number of small
records. Direct instrumentation confirmed 10,525 decoded entries.

`column_probe.py` selects every eighth block, starting with the first,
and shuffles each sorted name list with seed 3311. It compares identical
sets of affected proof positions. Five alternating trials start with
empty application caches and loaded views. The measured regions include
lookup and projection. They exclude guard evaluation, scope handling and
diagnostics. The sample informed the choice of four names as a provisional
cutoff. It does not establish a universal crossover.

| Requested names per block, at most | Median column CPU ms | Median forward CPU ms |
| ---: | ---: | ---: |
| 1 | 12.138 | 55.936 |
| 4 | 63.135 | 67.817 |
| 8 | 136.673 | 61.344 |
| 16 | 243.110 | 59.872 |
| 64 | 1,163.909 | 59.264 |

One separately instrumented cold pass spent 1.2577 CPU seconds staging
rows and 2.1186 publishing batches out of 48.3983 seconds. This excludes
initial predicate checks, final trims and transaction commit from the
publication clocks. The static table held 10,996,195 bytes of values,
including 1,604,294 for guards, 192,175 for views, 3,654,007 for forward
pages, 3,401,691 for reverse columns and 2,144,028 for locators. R10
held 6,817,774 bytes of static values. Full SQLite sizes rose from
83,537,920 to 91,828,224 bytes.

### End-to-end trials

Linux, CPython 3.12.16, hash seed 7. Separate processes, alternating
paired order after cold initialization. Each edit used its own pre-edit
cache copy made outside timing. Other jobs shared the host. Use these
medians as observations and retain the individual samples.

| Input | Pairs | R10 median wall / CPU seconds | R11 median wall / CPU seconds |
| --- | ---: | ---: | ---: |
| Cold | 1 | 42.548 / 42.397 | 49.830 / 49.707 |
| Warm | 5 | 13.729 / 13.711 | 14.417 / 14.404 |
| #5436 | 5 | 13.796 / 13.791 | 14.452 / 14.376 |
| Remove `df-topgen` | 5 | 9.873 / 9.849 | 10.441 / 10.433 |
| Remove `wcel` | 5 | 11.021 / 11.021 | 10.515 / 10.513 |

On `wcel` R11 finished earlier in three of five pairs. The wall samples
were 11.021 / 13.957 / 9.841 / 11.576 / 8.059 seconds on R10 and
11.791 / 10.515 / 8.976 / 10.908 / 9.046 on R11. Peak cold RSS rose
from 253.9 to 279.4 MiB. Warm median RSS was 257.0 MiB in both versions.

The separate `reader_phases.py` probes time only four disjoint regions.
On `wcel`, CPU time in `_prepare` fell from 1,583.961 to 180.116 ms.
On `df-topgen` it fell from 2.930 to 1.029 ms. On #5436 it rose from
47.462 to 127.267 ms as restored rows replaced local transposition.
These probes are individual observations outside the paired series.
Results support selective lookup and row reuse. They do not show general
CLI acceleration. Keep the cache optional.

## R12 index recovery

Use separate installed interpreters for R11 (`8c31c32`) and the R12
candidate. Run the commands below from this directory with the same
three pinned files as in R11. Historical commands above use scripts
from their corresponding commits. Use fresh directories outside the
checkout. The policy probes modify only temporary copies.

```bash
export PYTHONHASHSEED=7
unset SKFD_PATH PYTHONPATH
work=$(mktemp -d)
cp /data/before.mm "$work/set.mm"
for rev in 11 12; do
  python="$R11"
  if test "$rev" = 12; then python="$R12"; fi
  "$python" -m skfd.cli lint --review --json --review-cache "$work/seed$rev" "$work/set.mm" > "$work/out$rev"
  "$python" restore_probe.py /data "$work/seed$rev" --runs 15
  "$python" history_probe.py
done
cmp "$work/out11" "$work/out12"
"$R12" restore_probe.py /data "$work/seed11" --runs 15
for python in "$R11" "$R12"; do
  "$python" reclaim_probe.py "$work/seed11"
  "$python" reader_phases.py /data
  "$python" reader_phases.py /data --edit
done
"$R12" aging_probe.py /data
"$R12" aging_probe.py /data --r11-python "$R11"
for policy in fifo guards queries fanout; do
  "$R12" retention_probe.py /data "$work/seed12" "$policy"
done
"$R12" -m skfd.cli lint --review --json --review-cache "$work/columns" /data/set.mm > "$work/main"
"$R12" column_probe.py /data/set.mm "$work/columns" --runs 9
"$R12" reader_cost.py /data/set.mm
"$R12" visibility_sweep.py
"$R12" row_sweep.py
"$R12" static_probe.py /data/set.mm --r11-python "$R11" --fanout
"$R12" static_probe.py /data/before.mm --after /data/after.mm --r11-python "$R11"
"$R12" repeat_edit.py "$R11" 5 /data
"$R12" repeat_edit.py "$R11" 3 /data --deletions --warm-pairs 3
```

### Locate and recover

`restore_probe.py` uses the nine changed blocks from the two complete
#5436 files. Start every trial with a new SQLite connection and an empty
application cache. Split fresh tokens before timing, as the native reader
supplies them on all paths. Include hashing, lookups, integrity checks and
name recovery. Exclude initial parsing, scope checks, publication and
commit. Verify all 921 old positions and 27,493 distinct row/name pairs
against the R11 sequence digest and each header against the source. The
four new proofs still require ordinary checking in the actual lint run.

| Order and method | Point entries | Page loads | Stored bytes read | Median CPU ms for digest / lookup / recovery | Total median ms |
| --- | ---: | ---: | ---: | --- | ---: |
| Edit, R11 points and name pages | 10,525 | 23 | 559,529 | 1.40 / 23.02 / 6.77 | 31.53 |
| Edit, R12 forced points and tokens | 10,525 | 0 | 461,739 | 1.60 / 27.26 / 5.59 | 34.37 |
| Edit, R12 prediction and tokens | 338 | 23 | 62,762 | 1.54 / 3.90 / 5.87 | 11.39 |
| Edit, R12 on R11 records | 10,525 | 0 | 461,739 | 1.34 / 25.92 / 4.97 | 31.10 |
| Shuffled, R11 points and name pages | 10,525 | 23 | 559,529 | 1.51 / 24.52 / 6.87 | 32.97 |
| Shuffled, R12 prediction and tokens | 10,525 | 15 | 493,104 | 1.60 / 27.59 / 5.61 | 34.92 |

Each median uses 15 samples. R12 alternates forced point lookups with
production prediction. Shuffle each block independently using seed 3312.
The production path confirmed 900 successors in the edit and zero after
shuffling. R12 on R11 records has no digest pages. Token recovery alone
does not establish a speedup. Total medians are computed separately.

The actual edit loaded 25 point buckets and 23 digest pages. Both versions
also read 1,545,331 bytes of other static values, including 904 successful
guards. Total static reads fell from 2,104,860 to 1,608,093 bytes. Both
versions appended four rows and 225 pairs, scheduled 6,728 name tests
and restored the same 933 findings. Removing `wcel` from the edited file
projected 35,923 positions to 35,919 ordered checks across two columns.

On the main 48,618-proof sample the static table held 8,930,644 bytes
of values. Its 760 digest pages took 1,588,456 bytes, replacing 3,654,007
bytes of name pages. The whole SQLite file fell from 91,828,224 to
90,738,688 bytes. The four separate deletions still required a single
column each and exactly 1, 165, 11,651 and 36,588 ordered checks.

`column_probe.py` uses the R11 sample of 118 blocks with views and token
lists prepared outside timing. It compares the resulting position sets
for each method. Nine alternating trials gave the following medians.

| Candidate cap | Column CPU ms | Token CPU ms |
| ---: | ---: | ---: |
| 1 | 12.748 | 23.911 |
| 2 | 25.917 | 22.400 |
| 3 | 38.822 | 24.213 |
| 4 | 60.085 | 23.317 |
| 8 | 125.984 | 27.471 |

Use two as a provisional upper bound for selective columns. The sample
excludes subsequent live visibility checks and their scheduling costs.

### Recurring maintenance and pressure

`reclaim_probe.py` gives both interpreters identical copies of the R11
seed with 49,451 records and 10,780,244 static value bytes. Use the
production 24 MiB limit, random bytes from seed 3312 and one write per
transaction. Check actual value sizes and the latest payload after every
commit outside timing. The CPU interval from completion of the write
through session exit includes maintenance, commit and connection close.
The initial insert installs R12 accounting. A scan in R11 denotes the
size window on every static write. A scan in R12 denotes exact reconciliation.

| Trace, in order | R11 / R12 scans | R11 / R12 sessions evicting records | R11 / R12 median exit CPU ms | R11 / R12 total exit CPU ms |
| --- | --- | --- | --- | --- |
| First 512-byte insert | 1 / 1 | 0 / 0 | 109.02 / 27.21 | 109.02 / 27.21 |
| 40 distinct 512-byte inserts | 40 / 0 | 0 / 0 | 79.37 / 0.14 | 3,290.69 / 5.69 |
| 32 writes to one 512 KiB key | 32 / 1 | 0 / 0 | 81.08 / 0.37 | 2,675.89 / 31.59 |
| 48 distinct 512 KiB inserts | 48 / 5 | 22 / 4 | 77.02 / 0.44 | 3,737.84 / 231.38 |

Static-only writes also skip the unrelated slot table limit check.
R12 removed 13,949,915 value bytes against R11's 11,851,971. The largest
R12 exit in the pressure phase took 95.68 CPU ms. Amortization leaves
occasional expensive passes. The workload is a storage stress test.

`history_probe.py` runs 200 cycles of real lint on short blocks. Each cycle
replaces one proof, shuffles, drops one and six names separately, revisits
the previous revision or every twentieth time the oldest, then returns.
Check all 1,001 inputs including the seed against uncached execution and
a separate first-error oracle. Each series yielded 12,800 ordered errors.
At 24 MiB both appended 232 rows with no eviction. At 64 KiB, R11 / R12
observed 184 / 49 evicting sessions, 526 / 498 appended rows and 469 / 498
fresh syntax checks. R12 saved writes but performed more syntax checks.

### Recovery after eviction

`aging_probe.py` edits the full #5436 input and revisits both revisions.
Clean undo hit all 912 guards. Injecting incompressible unrelated values
evicted 2,854 records. Undo could still use all 912 views but had to replay
47,673 headers and schedule 451,011 checks. A second load removed every
previous static record. Undo then rebuilt 47,673 proofs. Other cache tables
remained warm. In all cases the normalized outputs matched the R3 digests.
The separate R11 → R12 → R11 run used the original 921 old positions and
one size reconciliation on the first R12 write.

`retention_probe.py` uses a different initial state, the cold R12
pre-edit table. Reorder only row IDs in disposable copies, reset the
accounting to the same actual size and insert 32 independent 512 KiB
values. Each resulting cache is copied separately for revisit, edit and
each deletion. The inputs and pressure are identical across policies.
All valid results matched R3 and each deletion matched uncached stdout
at the same path. Only the first policy is the production order.

| FIFO priority experiment | Evicted records | Revisit headers replayed | Edit fresh / replayed | Headers replayed on `wcel` / `df-topgen` deletion |
| --- | ---: | ---: | ---: | ---: |
| Unmodified publication order | 2,524 | 47,673 | 4 / 47,669 | 47,673 / 47,673 |
| Keep guards last | 15,444 | 0 | 4 / 921 | 44,867 / 0 |
| Evict digest pages, then points before columns | 4,559 | 0 | 869 / 56 | 0 / 0 |
| Evict digest pages, then columns by ascending reader count | 40,295 | 0 | 4 / 921 | 0 / 243 |

All four removed about 3.52 MB of stored values. The last policy retained
3,236 of 42,786 columns. It favors popular names and makes some rare reads
more expensive. Treat this as a comparison of surviving facts. The sorting
work is outside timing and the input covers one cold publication order.

### Full command

Linux, CPython 3.12.16, seed 7. Fresh processes, separate caches,
alternating pair order after cold builds and independent pre-edit copies
outside timing. These runs shared the host with other work.

| Case | Pairs | R11 median wall / CPU s | R12 median wall / CPU s | R12 earlier |
| --- | ---: | --- | --- | ---: |
| Cold main | 1 | 42.016 / 41.993 | 44.289 / 44.280 | 0 |
| Warm main | 3 | 13.169 / 13.140 | 12.836 / 12.815 | 2 |
| #5436 edit | 5 | 13.325 / 13.318 | 11.906 / 11.886 | 4 |
| Remove `df-topgen` | 3 | 8.844 / 8.841 | 8.539 / 8.530 | 3 |
| Remove `wcel` | 3 | 9.336 / 9.240 | 8.726 / 8.697 | 1 |

The #5436 wall samples were 13.324 / 13.518 / 13.325 / 12.874 / 14.535
seconds on R11 and 11.692 / 14.762 / 11.924 / 11.906 / 11.432 on R12.
Do not attribute the entire difference to the isolated lookup change.
A single cold run and a few pairs cannot establish general CLI acceleration.

A separate `reader_phases.py` edit pass recorded 125.711 / 8.164 CPU ms
for preparation, 14.551 / 19.764 for proof advancement, 5.468 / 5.899
for publication and 6.795 / 6.551 for finalization (R11 / R12). These
four regions total 152.525 / 40.378 ms. The same instrumented commands
took 11.868 / 12.024 CPU seconds overall. The independent unused-root
`$f` control again built no frames, scheduled no name checks and added
no proof rows. Keep caching opt-in.

## R13 index retention

[Design](../../projects/033-index-retention.en.md) · [中文](../../projects/033-index-retention.zh.md) · [Counters](../../docs/analysis.md#interpreting-static-checks)

Run these R13 scripts from this directory. Use separate installed interpreters
for R12 (`f504963`) and R13, the three pinned inputs from R11, and an empty
work directory. Use each earlier revision's scripts for its historical commands.
Use Linux, CPython 3.12.16 for the recorded runs, with assertions enabled.

```bash
export PYTHONHASHSEED=7
unset SKFD_PATH PYTHONPATH
work=$(mktemp -d)
cp /data/before.mm "$work/set.mm"
for rev in 12 13; do
  python="$R12"
  if test "$rev" = 13; then python="$R13"; fi
  "$python" -m skfd.cli lint --review --json --review-cache "$work/seed$rev" "$work/set.mm" > "$work/out$rev"
  "$python" restore_probe.py /data "$work/seed$rev" --runs 15
  "$python" history_probe.py
  "$python" -m skfd.cli lint --review --json --review-cache "$work/main$rev" /data/set.mm > "$work/main-out$rev"
  "$python" column_probe.py /data/set.mm "$work/main$rev" --runs 5
done
cmp "$work/out12" "$work/out13"
cmp "$work/main-out12" "$work/main-out13"
for policy in fifo fanout; do
  "$R12" retention_probe.py /data "$work/seed12" "$policy"
done
"$R12" trim_probe.py /data "$work/seed12" fanout --runs 7
"$R13" trim_probe.py /data "$work/seed13" recovery --runs 7
for policy in same band matched tight severe steps fifo unbounded; do
  "$R13" priority_probe.py /data "$work/seed13" "$policy"
done
"$R13" value_probe.py /data/before.mm "$work/seed13"
"$R13" value_probe.py /data/set.mm "$work/main13"
"$R13" reader_cost.py /data/set.mm
"$R13" aging_probe.py /data
"$R13" aging_probe.py /data --r12-python "$R12"
"$R13" visibility_sweep.py
"$R13" row_sweep.py
"$R13" static_probe.py /data/set.mm --r12-python "$R12" --fanout
"$R13" static_probe.py /data/before.mm --after /data/after.mm --r12-python "$R12"
"$R13" repeat_edit.py "$R12" 5 /data
"$R13" repeat_edit.py "$R12" 3 /data --deletions --warm-pairs 3
"$R13" replay.py /data/set.mm --r12-python "$R12" --warm-pairs 1 --unused-root
```

### Physical cost and retained facts

The pre-edit #5436 seed has 47,673 proofs and 42,786 names. R12 uses
49,451 static records and 8,759,482 stored value bytes. R13 uses 4,872
records and 5,702,133 bytes. These include 912 guards, 912 views, 1,024
route buckets, 745 digest pages, 767 direct columns and 512 pages for
42,019 packed columns. The main snapshot changes from 50,336 records
and 8,930,644 bytes to 4,961 records and 5,820,678 bytes. The whole
SQLite file changes from 90,738,688 to 83,992,576 bytes there.

With the original 32 competing values (16,783,552 bytes), R13 stays
below 24 MiB without a scan or eviction. R12 crosses the limit and
seeks one eighth of free space. That leaves 5,236,544 bytes for old
facts. For a second comparison use 19,929,280 competing bytes on R13,
making that same allowance a hard limit. These are different loads.
The extra inputs are seeded incompressible values. All real facts come
from unmodified lint commands. Each post-pressure query starts from a
separate copy. Valid outputs match the R3 digests. Both deletion reports
must match uncached stdout at the same path including error order.

| Seed and policy | Old value bytes retained | Physical rows lost | Guards reused on revisit | Fresh checks on edit | Header replays on removing `wcel` / `df-topgen` |
| --- | ---: | ---: | ---: | ---: | ---: |
| R12 FIFO | 5,236,541 | 2,524 | 0 | 4 | 47,673 / 47,673 |
| R12 experimental reader order | 5,236,535 | 40,295 | 912 | 4 | 0 / 243 |
| R13 same 32 values | 5,702,133 | 0 | 912 | 4 | 0 / 0 |
| R13 allowance 5,500,000 | 5,431,270 | 128 | 912 | 4 | 0 / 0 |
| R13 allowance 5,236,544 | 5,191,210 | 256 | 912 | 4 | 0 / 243 |
| R13 same allowance, disable bands | 5,235,807 | 1,029 | 912 | 925 | 0 / 0 |
| R13 allowance 4,710,870 | 4,654,556 | 512 | 912 | 4 | 0 / 243 |
| R13 allowance 4,186,384 | 4,186,139 | 1,542 | 912 | 925 | 0 / 243 |

R12 reader order drops 39,550 small columns and 745 digest pages in **one**
SQL range deletion. R13 under matched allowance drops 35,326 logical columns
in 256 physical rows with two range deletions. In `trim_probe.py`, seven
fresh copies each gave median trim CPU of 130.954 and 8.282 ms respectively.
The timed region includes reconciliation, selection and deletion. Exclude
sorting the R12 experiment, copying the database, writing the competing
values, committing and closing. Reclaimed bytes differ (3,522,947 and
510,923). This measures the combined design under the stated limits.

Holding the R13 layout, publication order and competing values fixed,
`fifo` disables only pack priority. It loses all routes despite keeping
more bytes. With priority, 21 exact route hits and 900 successor matches
recover the 921 unchanged positions. Four fresh rows add 225 pairs.
The `wcel` query decodes one column of 35,919 positions. At 4,186,384 bytes
all 1,024 routes and six digest pages are gone after all 512 pack pages.

`steps` repeats the strongest load as 40 transactions. The set of lost keys
matches the single transaction in this trace. Without the FIFO reserve cap
(`unbounded`), the first transactions exhaust the pages and a subsequent
pass seeks 3 MiB free. Only 570 guards remain. Revisiting the original now
costs 22,188 fresh checks. No general invariance under batching is assumed.

### Why estimate replay work

`value_probe.py` streams the pinned inputs separately, then checks each
individual location, each complete column and every ordinal against source.
The counts are 47,673 / 42,786 / 1,545,220 before #5436 and
48,618 / 43,594 / 1,577,272 on main. On main, `ax-1` has 165 readers
but touches blocks containing 9,131 proofs. `df-topgen` has one reader
and a 243-proof fallback.

Keep the expensive direct names fixed. Reassign the same number of names
per band by estimated work, reader count with lexical ties or a seeded
shuffle. Re-encode through the real writer and charge compressed sizes.
Fill a fixed packed-byte limit from higher bands first, newest first within
a band, skipping pages that do not fit. This is a selection model. Only
the actual R13 order uses the precise surviving top two bands in the
matched experiment. Count each missing name as an independent deletion.
Simultaneous misses in the same block could share replays.

| Snapshot and order | Limit / packed bytes kept | Estimated missing headers | Worst single miss | Missing pairs |
| --- | ---: | ---: | ---: | ---: |
| Before, recovery | 536,654 / 536,654 | 4,603,778 | 511 | 132,829 |
| Before, readers | 536,654 / 535,899 | 5,480,777 | 3,856 | 114,949 |
| Before, shuffle | 536,654 / 534,040 | 8,941,858 | 8,185 | 251,707 |
| Main, recovery | 543,999 / 543,999 | 4,626,164 | 511 | 135,755 |
| Main, readers | 543,999 / 543,216 | 5,515,094 | 3,806 | 117,384 |
| Main, shuffle | 543,999 / 543,169 | 8,836,375 | 8,158 | 249,502 |

The recovery ordering reduces this proxy by about 16% versus reader order
while losing more individual pairs. These are two versions of one project.
We have no evidence that real name queries follow a uniform distribution.

### Recovery cost, history and full commands

An independent offline rerun of the seven-copy trim experiment gave
95.109 / 6.020 CPU ms. The slowest R13 sample was 226.299 ms. Neither
series supports a bound on tail latency. Do not use trim time as a
prediction for the entire CLI.

On the real nine edited blocks, predicting locations and restoring the
old names cost 11.94 / 12.50 CPU ms in R12 / R13 (15 trials). Stored
value reads fell from 62,762 to 59,410 bytes. Shuffling within each block
gave 33.98 / 40.81 ms and no successor hits. On main, `df-topgen` now
loads two packed pages totaling 4,372 bytes instead of 42 bytes. The
`wcel` column remains direct at 7,370 bytes. Both return all positions
in source order. On 118 sampled blocks, five trials at one name per
block cost 21.17 / 29.66 ms by column and 32.11 / 27.90 ms via tokens.
At two names per block, R13 cost 60.79 ms by column against 28.21 ms by
tokens. These samples use different names across blocks. The production
two-name cutoff was kept to separate read policy from this experiment.

In `history_probe.py` each version saw 1,001 inputs per budget and
12,800 ordered failures. Both checked 232 fresh proofs at 24 MiB.
At 64 KiB R12 / R13 checked 498 / 529 proofs in total, with 49 / 50
transactions evicting records. These small batches exercise guard order
and FIFO fallback. On the full #5436 pair, partial eviction preserved
912 / 913 guards across undo and return. After complete loss of static
data the first undo rebuilt all 47,673 rows. An R12 → R13 → R12 run
used the original exact positions with no mandatory migration.

For fresh processes and independent starting copies, alternate version
order after cold build. The table shows medians from `repeat_edit.py`.
The host ran other work concurrently. In particular the three R13 warm
wall samples were 20.284, 27.359 and 22.606 s.

| Input | Pairs | R12 wall / CPU s | R13 wall / CPU s |
| --- | ---: | ---: | ---: |
| Cold main | 1 | 46.506 / 46.373 | 50.293 / 46.788 |
| Warm main | 3 | 14.586 / 12.782 | 22.606 / 13.488 |
| #5436 edit | 5 | 14.863 / 12.759 | 16.022 / 14.017 |
| Remove `df-topgen` | 3 | 10.068 / 9.786 | 10.606 / 9.506 |
| Remove `wcel` | 3 | 10.178 / 9.504 | 10.292 / 9.609 |

The results support smaller indexes and cheaper median reclamation in
these cases. They show no whole-command acceleration. Keep caching
opt-in. Study read amplification and selective recovery of missing
pages before changing thresholds.

## R14 local projections

[Design](../../projects/033-index-projection.en.md) · [中文](../../projects/033-index-projection.zh.md) · [Counters](../../docs/analysis.md#interpreting-static-checks)

Use the R14 scripts from this directory and separate installed R13 and
R14 interpreters. Use absolute paths, Linux, assertions enabled and the
three pinned R11 inputs under `/data`. The observations below use CPython
3.12.16. Run historical commands with their original revision's scripts.

```bash
export PYTHONHASHSEED=7
unset SKFD_PATH PYTHONPATH PYTHONOPTIMIZE
work=$(mktemp -d)
for source in set before; do
  cp "/data/$source.mm" "$work/set.mm"
  for rev in 13 14; do
    python="$R13"
    if test "$rev" = 14; then python="$R14"; fi
    "$python" -m skfd.cli lint --review --json --review-cache "$work/$source$rev" "$work/set.mm" > "$work/out$rev"
  done
  cmp "$work/out13" "$work/out14"
  "$R14" value_probe.py "/data/$source.mm" "$work/${source}14"
done
"$R14" sparse_probe.py /data/set.mm "$work/set14"
"$R14" projection_probe.py /data/set.mm "$work/set14" --runs 9
"$R14" projection_probe.py /data/set.mm "$work/set14" --runs 9 --singleton
"$R14" repair_probe.py /data "$work/set14" main --r13-python "$R13"
"$R14" repair_probe.py /data "$work/before14" matched --r13-python "$R13"
"$R14" reserve_probe.py /data/before.mm "$work/before14"
for rev in 13 14; do
  python="$R13"
  if test "$rev" = 14; then python="$R14"; fi
  for case in matched tight; do
    "$python" priority_probe.py /data "$work/before$rev" "$case"
  done
  "$python" trim_probe.py /data "$work/before$rev" recovery --runs 7
  "$python" history_probe.py
done
for case in same band severe steps; do
  "$R14" priority_probe.py /data "$work/before14" "$case"
done
"$R14" static_probe.py /data/set.mm --r13-python "$R13" --fanout
"$R14" static_probe.py /data/before.mm --after /data/after.mm --r13-python "$R13"
"$R14" aging_probe.py /data
"$R14" aging_probe.py /data --r13-python "$R13"
"$R14" replay.py /data/set.mm --r13-python "$R13" --warm-pairs 1 --unused-root
"$R14" repeat_edit.py "$R13" 5 /data
"$R14" repeat_edit.py "$R13" 3 /data --deletions --warm-pairs 3
```

`sparse_probe.py` reads compressed headers independently and checks exact
positions for **every** name with 1–16 readers, first on the intact seed
and then with all 512 packed pages removed from a copy. Each name gets
fresh readers, one per method. The repeat sees its own first writes in
a savepoint. Roll back before changing names. The column control uses
the unchanged global selector. On a miss it counts required R13 rows
without timing token replay. `repair_probe.py` checks real commands in
separate processes, including the uncached error stream, recovery across
undo and a final R13 read. `reserve_probe.py` fills 128 slots in eight
walks and compares all retained keys and value lengths to a control.

Across 37,002 names, intact first reads fell from 111,980,187 to
56,823,172 value bytes with 1,290,286 written. Immediate retries read
41,682,377 bytes. The entire first-read saving came from names contained
in a single block. After removing packs, 143,692 of 5,830,822 screened
texts required splitting. All 125,498 expected positions were recovered.
Short views and later cross-block uses can still do work on a retry.
See the design for limits and the full breakdown.

`projection_probe.py` takes every eighth block, shuffles sorted names
using seed 3311 and rotates method order over nine runs. The singleton
cohort requires at least two names that each occur in one proof across
the whole input. All methods return the same per-name position lists.
The table gives median selection CPU milliseconds, excluding construction
of views, tokens and the expected answer, and excluding commit. Count
bytes of successful value lookups only. Each local trial may submit up
to 16 lists. Widths 3 and 4 are experiments beyond the production cutoff.

| Blocks | Names per block | Column bytes | Local path bytes | Columns ms | Live tokens ms | Local path ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 112 singleton | 1 | 259,672 | 0 | 11.77 | 25.08 | 7.08 |
| 112 singleton | 2 | 524,085 | 0 | 28.90 | 29.76 | 12.54 |
| 118 mixed | 1 | 424,444 | 124,567 | 29.29 | 28.58 | 18.09 |
| 118 mixed | 2 | 899,789 | 252,093 | 56.39 | 24.71 | 32.00 |

The #5436 matched and tight budgets evicted exactly the same R13 keys
under both versions. At matched pressure, 256 rows in two deletes kept
5,191,210 old bytes. With 128 optional rows present, one extra statement
shed them first. Median trim CPU over seven runs was 14.157 ms in R13 and
12.472 ms in R14, with overlapping samples. In the matched deletion of
`df-topgen`, two searches loaded 4,937 bytes and required 243 row replays
in R13. R14 screened 243 texts and split one on the first visit. The
repeat read 42 bytes with no screening. On intact main the corresponding
R13 read was 4,372 bytes without replay. Neither case changes the checks
for `wcel`.

All 43,594 main columns and 42,786 parent columns matched independent
source readings. Normalized outputs matched R3 (975, 934 and 933 findings).
An unused root `$f` reused all 51,708 frames. The two installed wheels
agreed on ordered static errors and used interchangeable cold databases.

| Command, independent starting copies | Pairs | R13 median wall s | R14 median wall s |
| --- | ---: | ---: | ---: |
| Warm main | 3 | 13.342 | 12.597 |
| #5436 edit | 5 | 13.092 | 13.850 |
| Remove `df-topgen` | 3 | 9.672 | 10.574 |
| Remove `wcel` | 3 | 9.714 | 9.946 |

Processes alternated order on a shared host. These timings show no
consistent end-to-end speedup. The measurements support reduced value
loads and selective recovery. Keep caching opt-in.

## R15 reader choice

[Design](../../projects/033-reader-choice.en.md) · [中文](../../projects/033-reader-choice.zh.md) · [Counters](../../docs/analysis.md#interpreting-static-checks)

Use separate R14 (`8ea21ef`) and R15 installed interpreters, absolute
paths, assertions enabled and the pinned R11 inputs. Run the R15 scripts
from this directory. Historical commands use the corresponding revision.
The measurements use Linux and CPython 3.12.16. Keep the same Python and
compression library for exact byte counts.

```bash
export PYTHONHASHSEED=7
unset SKFD_PATH PYTHONPATH PYTHONOPTIMIZE
work=$(mktemp -d)
for input in set before; do
  cp "/data/$input.mm" "$work/set.mm"
  "$R14" -m skfd.cli lint --review --json --review-cache "$work/$input" "$work/set.mm" > "$work/$input.json"
  "$R14" choice_probe.py "/data/$input.mm" "$work/$input" --limit 0 --runs 4 --states intact
done
"$R14" signal_probe.py /data/set.mm
"$R15" signal_probe.py /data/before.mm
"$R15" dispatch_probe.py /data/set.mm "$work/set" --mixed --limit 0 --runs 2
"$R14" dispatch_probe.py /data/set.mm "$work/set" --mixed --limit 384 --runs 6
for python in "$R14" "$R15"; do
  "$python" sparse_probe.py /data/set.mm "$work/set"
done
# Serial controls. Substitute a CPU in the allowed set if needed.
taskset -c 3 "$R15" dispatch_probe.py /data/set.mm "$work/set" --pair-paths --runs 16
taskset -c 3 "$R15" dispatch_probe.py /data/set.mm "$work/set" --mixed --limit 384 --runs 12
taskset -c 3 "$R15" dispatch_probe.py /data/before.mm "$work/before" --limit 384 --runs 8
taskset -c 3 "$R14" choice_probe.py /data/set.mm "$work/set" --limit 384 --runs 8 --states intact half absent
taskset -c 3 "$R14" choice_probe.py /data/set.mm "$work/set" --limit 0 --runs 4 --states intact
"$R15" priority_probe.py /data "$work/before" matched
"$R15" reserve_probe.py /data/before.mm "$work/before"
"$R15" repair_probe.py /data "$work/before" matched --r14-python "$R14"
"$R15" static_probe.py /data/set.mm --r14-python "$R14" --fanout
"$R15" static_probe.py /data/before.mm --after /data/after.mm --r14-python "$R14"
"$R15" aging_probe.py /data --r14-python "$R14"
"$R15" replay.py /data/set.mm --r14-python "$R14" --unused-root
"$R15" repeat_edit.py "$R14" 3 /data
"$R15" repeat_edit.py "$R14" 3 /data --deletions --warm-pairs 3
```

### Loading time and prediction costs

`choice_cases.py` independently reads the compressed headers. Each name
gets a fresh reader over the same cold single segment. Its requests arrive
in source order. Only reporting and the independent reference use the
complete sequence of future sites. Exclude the three high-frequency
controls from low-frequency totals. A limit of zero includes every label
with 1–16 distinct proof readers. Positive limits sample each of four
strata (one, two, 3–5, 6–16 blocks) with seed 3315.

`choice_probe.py` isolates first versus second use against always using
current tokens. A failed shared search falls back to tokens for the
remaining references. These controls omit persistent repairs. The
forecast uses one exact-label advisory page per query. The threshold
of 128 comes from the first R13 cost band. `signal_probe.py` checks the
input against the actual cold writer. Construction covers grouping, key
generation, compression and SQLite writes. Report the median of seven
builds, excluding commit. No hint is published by the production path.

Rotate method order. Time selection including the lookup decision,
matching and checking positions. Input preparation, the common view and
token construction and commit are outside this scope. Sum each rotation
across the four strata before taking the median. The counterfactual
subtracts the measured decision **within each rotation**. It does not
represent a usable free predictor.

| Initial sweep, CPU seconds | Queries | Immediate | Second use | Tokens | Forecast without decision | Decision | Forecast including decision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Main | 37,002 | 6.262 | 7.285 | 8.258 | 5.925 | 1.014 | 6.963 |
| #5436 parent | 36,323 | 6.336 | 7.673 | 8.156 | 6.088 | 1.104 | 7.167 |

The initial publication medians were 58.12 and 36.67 ms for 111,712 and
113,142 value bytes. On main the forecast read 16,224,753 hint bytes
across independent queries. No hit rate over a real editor session is
implied. The initial sweeps shared the host with other jobs.

In the serial CPU-pinned full main rerun, the four-rotation medians were
4.911 s immediate, 5.863 s second use, 6.736 s tokens and 5.830 s with
forecasting, including 0.854 s of decision time. Building the summary
took another 40.98 ms. Even after subtracting the decision within each
rotation the median was 4.951 s. The apparent benefit of a free predictor
did not replicate. Immediate lookup won in all four complete rotations.

On the same 1,536 serial sample queries, remove bands 0 and 1 or all
four from disposable copies. Charge lookup costs even if the packs
are gone. Each column below is a median over eight rotations in ms.

| Packs | Immediate | Second use | Tokens | Forecast including decision | Decision alone |
| --- | ---: | ---: | ---: | ---: | ---: |
| Intact | 274.83 | 363.59 | 482.11 | 318.35 | 37.78 |
| Half | 525.02 | 507.92 | 513.40 | 496.73 | 48.75 |
| Absent | 578.14 | 571.28 | 523.31 | 611.60 | 52.48 |

Even in the half case, paying the 35.63 ms sample publication cost once
would erase the observed forecast advantage over the second-use policy.

### Actual dispatch

`dispatch_probe.py` times production selection, including projection
writes, in disposable savepoints. The natural-order control starts at
band zero and disables pair streaming. Its counts also match an installed
R14 wheel on the same sample. The two-name controls time preparation and
per-row checks with both names missing. They include view lookups. Keep
these timings separate from the loading-time experiment.

| Dual-name case, median of 16 rotations in ms | Immediate | Natural order | Tokens | R15 |
| --- | ---: | ---: | ---: | ---: |
| 118 mixed blocks | 55.17 | 40.61 | 22.29 | 32.17 |
| 51 short blocks alone | 22.02 | 14.57 | 6.20 | 8.25 |
| 105 repeated hot blocks | 17.50 | 18.44 | 21.01 | 18.33 |

Across 15,023 cross-block names, deferring 7,779 lower bands reduced
pack reads by exactly that amount on the original snapshot. No search
wrapped there. Separate tests force overlapping estimates, collisions,
wraparound and exhausted packs. An isolated loop recomputing the start
from each pair of lengths took 2.54 ms for those 15,023 decisions on
the initial sweep. This timer includes loop and output construction.
The normal production timings already include the decision.

The #5436 edit still indexed four proof rows after matched pressure.
R3 output and ordered diagnostics agree. In three alternating CLI pairs,
R14 and R15 median wall seconds were 12.789 / 13.879 for warm main,
13.155 / 13.157 for #5436, 8.339 / 8.636 for removing `df-topgen` and
8.642 / 8.306 for removing `wcel`. No whole-command speedup is claimed.

## R16 joint queries

Use the R15 wheel from `2077bb9` and an independently installed candidate.
`R15` and `R16` below are absolute paths to their Python interpreters.
`corpus` has the three pinned databases named `set.mm`, `before.mm` and
`after.mm`. Run in this directory with assertions enabled. Set `cpu` to a
permitted logical CPU. Use a fresh directory for each cold seed.

```sh
export PYTHONHASHSEED=7
unset SKFD_PATH PYTHONPATH
work=$(mktemp -d)
for file in set before; do
  cp "$corpus/$file.mm" "$work/set.mm"
  "$R15" -m skfd.cli lint --review --json --review-cache "$work/$file" "$work/set.mm" > "$work/$file.json"
  for python in "$R15" "$R16"; do
    taskset -c "$cpu" "$python" joint_probe.py "$corpus/$file.mm" "$work/$file" --runs 9
  done
done
for python in "$R15" "$R16"; do
  taskset -c "$cpu" "$python" dispatch_probe.py "$corpus/set.mm" "$work/set" --pair-paths --runs 16
  "$python" sparse_probe.py "$corpus/set.mm" "$work/set"
done
"$R16" joint_edit.py "$corpus/set.mm" "$work/set" --r15-python "$R15"
"$R16" joint_edit.py "$corpus/set.mm" "$work/set" --r15-python "$R15" --reverse
"$R16" reserve_probe.py "$corpus/before.mm" "$work/before"
"$R16" priority_probe.py "$corpus" "$work/before" matched
"$R16" repair_probe.py "$corpus" "$work/before" matched --r15-python "$R15"
"$R16" aging_probe.py "$corpus" --r15-python "$R15"
"$R16" replay.py "$corpus/set.mm" --r15-python "$R15" --unused-root
"$R16" static_probe.py "$corpus/before.mm" --after "$corpus/after.mm" --r15-python "$R15"
"$R16" static_probe.py "$corpus/set.mm" --fanout --r15-python "$R15"
```

### Selection costs and position checks

`joint_probe.py` takes every eighth native block starting at zero.
Independent parsing of compressed headers supplies all ordinals and
checks the external name set against the stored guard. Shuffle sorted
external names with seed 3316. Require at least one more name than the
query width. For each independent history remove the first `k` names,
retry, replace one name, reverse the replacement, restore all names and
redo the initial removal. The simulated entry supplies just the current
external visibility. All other names stay valid. A new observer and
reader index serve each step. Keep SQLite writes until the history ends
and roll back before the next one. Compare the exact ordered positions
and the list of rows needing the ordinary reference loop at every step.

`selection_ns` starts upon entering reader preparation and includes
view reads, the policy decision, proof visits, scheduling and fragment
writes. Undo passes the block guard and contributes zero selection time.
`cpu_ns` also charges observer setup, the body digest, guard lookup,
visibility filter and finish. Both exclude token construction, reference
output, transaction commit and the independent oracle. Each table entry
is the median of nine complete sums, in CPU milliseconds. The two wheels
ran separately. Within R16, rotate normal selection, disabling joint
fragments (`tokens`) and attempting to save every width starting at 32
proofs (`memo`). The last control still enforces the 16-write walk limit.
All three use the same joint reader. Use `--split` to separate lengths
32–63 and 64 or more. The first snapshot informed the threshold, the
second is a related earlier snapshot of the same database.

| Long views on 4117c0ce | R15 | Joint, tokens only | Joint, attempt all | R16 | R15 with guards | R16 with guards |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 120.56 | 91.46 | 80.52 | 75.20 | 253.29 | 195.14 |
| 3 | 152.91 | 91.11 | 82.96 | 84.71 | 287.66 | 213.33 |
| 4 | 152.84 | 95.30 | 89.62 | 86.05 | 295.52 | 214.02 |
| 8 | 149.21 | 109.04 | 138.86 | 107.97 | 292.75 | 253.38 |
| 16 | 150.87 | 105.04 | 174.10 | 107.55 | 288.49 | 252.37 |
| 32 | 148.98 | 125.28 | 301.44 | 128.63 | 286.75 | 297.68 |

Widths 2–16 have 66 histories and 4,495 proofs per pass. Width 32 has
65 and 4,443. Local writes in the pair histories went from 3,820 to
8,870 bytes. Total static values read fell from 1,541,783 to 806,832
bytes. Four-name queries instead read 799,523 versus 786,041 bytes and
wrote 4,524 versus zero. The gain for these comes largely from skipping
construction of complete rows.

| Long views on 9eb2c7bd | R15 | Joint, tokens only | Joint, attempt all | R16 | R15 with guards | R16 with guards |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 157.75 | 117.19 | 109.27 | 119.26 | 327.65 | 309.86 |
| 3 | 195.10 | 106.59 | 103.49 | 107.48 | 380.99 | 285.24 |
| 4 | 177.32 | 114.67 | 115.74 | 109.40 | 334.83 | 269.14 |
| 8 | 155.31 | 114.94 | 136.97 | 116.80 | 296.40 | 277.95 |
| 16 | 163.93 | 118.87 | 174.96 | 112.16 | 305.20 | 268.76 |
| 32 | 165.44 | 144.80 | 326.35 | 143.68 | 320.39 | 330.06 |

Widths 2–16 have 65 histories and 4,599 proofs per pass. Width 32 has
64 and 4,547. At width two, R16 and `memo` perform the same work. At
widths 16 and 32, R16 and `tokens` perform the same work. The observed
differences between identical paths illustrate timing noise. Guarded
width-32 totals increased on both snapshots. Short pair selection also
rose from 34.05 to 38.81 ms and 29.20 to 30.68 ms, respectively.

The separate R15 pair probe shares an index across blocks, with no retry.
On the 118 mixed pairs the two installed defaults took 40.70 and 27.46 ms
and read 151,063 and 40,162 bytes. Repeated `wcel` and `wi` on 105 blocks
took 21.53 and 20.45 ms. On R16, `now` forces immediate columns and
`tokens` bypasses shared and local reads. `normal` disables the first-pair
shortcut and band estimate while retaining the installed fallback. Use
the R15 wheel for the historical R15 behavior.

### Independent processes on the full input

`joint_edit.py` renames just the five `$a` declaration labels
`df-funpart`, `df-fullfun`, `df-image`, `df-succf` and `df-apply`,
replacing `df-` with `zz-` without moving any source bytes. Their references
occur in the same 109-proof block. Every changed input is checked against
an uncached command, every undo against R3 and both cached versions
against one another at the same path. Alternate which version runs first.
Pass `--reverse` to invert the order with fresh copies of the same cold
seed. The two extra cross-reads are outside the seven-step totals.

| Step | Renamed indices, starting at zero | Diagnostics | R15 screened / replayed rows | R16 local hits | R16 streamed names / rows | R16 local bytes read / written |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Pair | 0, 1 | 5 | 218 / 0 | 0 | 2 / 109 | 0 / 88 |
| Retry | 0, 1 | 5 | 0 / 0 | 2 | 0 / 0 | 88 / 0 |
| Extend | 0, 1, 2, 3 | 9 | 0 / 109 | 2 | 2 / 109 | 88 / 88 |
| Replace | 0, 1, 3, 4 | 8 | 0 / 109 | 3 | 1 / 109 | 132 / 42 |
| Narrow | 3, 4 | 3 | 218 / 0 | 2 | 0 / 0 | 86 / 0 |
| Undo | none | 0 | 0 / 0 | 0 | 0 / 0 | 0 / 0 |
| Redo | 0, 1 | 5 | 0 / 0 | 2 | 0 / 0 | 88 / 0 |

R15 screening is a per-name substring test. Replay constructs complete
rows. R16 streaming intersects the unresolved set with existing proof
tokens. These units have different costs. The full trace read 11,233,236
and 11,233,542 static value bytes respectively, with 5,930 and 5,974
bytes written. The small increase buys 11 local hits instead of four.
R16 consumed all four applicable R15 fragments in the cross-read.
R15 correctly replayed 109 rows in the opposite direction. The measurements
do not establish a whole-command speedup.

Across the seven commands, the first order took 89.100 s on R15 and
93.763 s on R16. Inverting the alternating order on fresh caches gave
86.927 and 90.219 s. Combined user and system CPU seconds were
88.740 / 92.722 and 85.593 / 89.036. Other regression work shared
the host. The candidate was slower in both trials.

Replay the same seven external name sets in the one affected reader
block to measure the scale of the change. This is a separate experiment
on a prepared view. Verify its positions, rebound counts and fragment
traffic against the whole-file traces.

```sh
for python in "$R15" "$R16"; do
  taskset -c "$cpu" "$python" joint_probe.py "$corpus/set.mm" "$work/set" --edited --runs 201
done
```

Median reader CPU time for all seven steps was 2.8230 ms on R15,
2.6899 ms for R16 with joint fragments disabled and 2.4245 ms on R16.
Including block guards gave 6.1325 and 5.7662 ms for the two defaults.
The initial pair grew from 0.379 to 0.517 ms. Savings on overlapping
and narrower queries more than recovered that cost in the local trace.
The roughly 0.40 ms difference cannot account for the seconds of
variation in complete commands. Profile the common work separately
before attributing a command-level regression to a specific stage.

## R17 whole-command costs

[Results](../../projects/033-lint-cost.en.md) · [中文](../../projects/033-lint-cost.zh.md)

Use Linux, CPython 3.11+ and an installed R16 interpreter. R17 changes
only research code, tests and documentation. Run in this directory with
the three R11 files (`set.mm`, `before.mm`, `after.mm`) under `/data`.
Select one permitted CPU on the host. Use a private temporary directory
with at least 1 GiB free. The reported runs used CPU 3, CPython 3.12.16,
a local tmpfs, warm file pages and the default collector unless specified.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=7
unset PYTHONPATH SKFD_PATH PYTHONOPTIMIZE
taskset -c 3 "$R16" lint_cost.py /data --rounds 1 > matrix.jsonl
taskset -c 3 "$R16" lint_cost.py /data --cases warm edit --rounds 3 --modes control clock defer > paired.jsonl
taskset -c 3 "$R16" lint_limits.py /data set > resident-set.jsonl
taskset -c 3 "$R16" lint_limits.py /data before > resident-before.jsonl
taskset -c 3 "$R16" lint_limits.py /data set --walk --rounds 3 > walk.jsonl
"$R16" lint_summary.py matrix.jsonl paired.jsonl resident-set.jsonl resident-before.jsonl walk.jsonl > summary.json
```

Each `control` starts `python -m skfd.cli lint --json` with an absolute
entry. `static` ends there. `plain` adds `--review`. The remaining cases
also add `--review-cache DIR --review-cache-stats`. The default plan runs
RV001–RV007. RV008 needs a target and has separate regression tests.
A new process and an empty review cache are independent conditions.
For `cold` the directory is absent. For `warm` and `invalid` copy a seed
made on `set.mm`. For `edit` copy the seed made on `before.mm` and write
`after.mm` to the same path. Delete only `df-topgen` for `invalid`.
Corpus and cache preparation, comparisons and statistics aggregation
stay outside the clock. A seed has run number zero. Successive rounds
rotate the mode order by one. Never time different modes concurrently.

The parent uses temporary files for both output streams and waits through
process exit. It records elapsed wall time, user plus system CPU and
Linux maximum RSS. Compare the exit code and SHA-256 of all stdout with
only the JSON string for the absolute entry replaced, using R3 for
successful reviews, R9 for the deletion and a separate native static
control. The counters on stderr remain separate from this comparison.

The `clock` child calls the same CLI entry point and times a single
`Analysis.metamath` call. CPU from process start to that call includes
probe imports. The walk ends at `Plan.consume` or at the return from
`metamath` on static-only runs and failures. Review includes plan
execution, lazy queries, rule checks, sorting and retirement. Cleanup
ends at return from `metamath`. Output ends after CLI return and flushing.
Exit is the remaining process CPU, including writing the sidecar.
`wall_marks` are monotonic timestamps within a child. Never add the nested
rule clocks or the overlapping GC wall pauses to the exclusive CPU phases.

`sample` adds a 2 ms requested ITIMER_PROF interval only during the walk.
The nearest recognized Python frame gets one sample. A suspended generator
does not own its caller's time. CPython can defer signal handling during C
calls and collections. Use the sample distribution to locate work, not
as a precise split of native calls or pause duration. `defer` uses the
same clocks as `clock`, disables automatic cyclic GC for the CLI body and
charges one explicit full collection after return. It runs in a disposable
child. No collector settings escape into the parent.

`lint_limits.py` invokes `main` with an explicit root, the same cache
flags and captured JSON in one interpreter. A successful initial walk
can retain one immutable single-file revision. Later calls include
rechecking bytes, CLI setup, all selected rules and JSON generation.
The `--walk` control always uses the native traversal. Each note edit
replaces `Two applications of ~ a1i .` with `Two applications of ~ zzz .`
at fixed file size and mtime. Compare its complete bytes to a new
uncached CLI process. The last two resident requests exercise fallback
and undo. Peak RSS is process-wide, including setup and fixture copies.
The original observations started from copies of already verified cold
seeds at the same path. These commands recreate them and log one extra
run-zero control per history, excluded by the summary.

The summary takes medians of within-run ratios. For a region occupying
CPU fraction `p` accelerated by `k`, it uses `1/(1-p+p/k)`. The infinite
speed case is `1/(1-p)`. All other CPU costs stay fixed. Phase medians
taken separately need not sum to the median total. Treat repetitions
on the same machine as descriptive measurements.

## R18 Rust baseline

[Engineering record](../../projects/033-native-baseline.en.md) · [中文](../../projects/033-native-baseline.zh.md)

This is an isolated single-file experiment. Keep the installed Python control
and the native wheel in the same disposable environment. R17 used the R16
wheel. A wheel built from R17 has identical Python sources. Use the three
complete frozen inputs from R17 named `set.mm`, `before.mm` and `after.mm`.
The Linux driver checks the pinned input hashes. Run from the repository root
with Rust, Maturin, uv and a compiler toolchain. Set `corpus` to the absolute
input directory and `cpu` to an available logical CPU. These commands write
results and build products outside the tree.

```sh
out=$(mktemp -d)
export CARGO_TARGET_DIR="$out/target" PYTHONHASHSEED=7 PYTHONDONTWRITEBYTECODE=1
unset SKFD_PATH PYTHONPATH
bench="$PWD/benchmarks/project033"
rs="$bench/native"
uv venv --python 3.12 "$out/py"
py="$out/py/bin/python"
uv build --wheel --out-dir "$out/control"
(
  cd "$rs"
  cargo test --locked --release
  cargo build --release --locked
  maturin build --release --locked -i "$py" --out "$out/ext"
)
uv pip install --python "$py" --no-deps "$out/control/"*.whl "$out/ext/"*.whl
exe="$out/target/release/skfd-analysis-baseline"
"$py" "$rs/compare.py" "$exe" > "$out/small.jsonl"
"$py" "$rs/compare.py" "$exe" "$corpus" > "$out/facts.jsonl"
"$py" "$rs/delta.py" "$exe" "$corpus" > "$out/delta.json"
measure_r18() {
  taskset -c "$cpu" "$py" "$bench/native_baseline.py" "$exe" "$corpus" "$@"
}
measure_r18 --modes python cached rust pyo3 adapter bulk > "$out/final.jsonl"
measure_r18 --cases targets --rounds 1 --modes python rust pyo3 adapter bulk > "$out/targets.jsonl"
measure_r18 --cases invalid --rounds 1 --modes python rust pyo3 adapter > "$out/invalid.jsonl"
(
  cd "$rs"
  CARGO_TARGET_DIR="$out/probe" cargo build --release --locked --features sections
)
exe="$out/probe/release/skfd-analysis-baseline"
measure_r18 --modes sections > "$out/sections.jsonl"
```

The standalone command takes `FILE [--review-target LABEL]... [--timing]`.
Use `--facts` separately for a complete successful audit. `compare.py`
compares the Python and Rust streams line by line, checks the PyO3 digest
and reports identities. `delta.py` measures content and line changes in
two independently analyzed revisions. It also compares proof tokens using
the original Python reader. Neither operation participates in normal review.

`warm` denotes the base input. Only `cached` reads an existing cache. Each
`edit` starts with a fresh copy of the pre-edit cache in that mode. Discard
run-zero setup, group by case and mode and take medians of the three fresh
processes. RSS uses Linux KiB. The first two modes rotate to the end each
round. The driver compares stdout bytes within each round and checks fixed
normalized digests except for `targets`, which requires the Python control
and checks target order. The single-observation cases exercise RV008 and the
static failure on deletion of `df-topgen`.

`stages_s` contains read and normalization, analysis, rules, encoding and
destruction. The process wall clock also includes invocation, writing to
stdout and exit. `bridge_s` subtracts internal stages from Python call time
and includes conversion and timer noise. `bulk` exports the audit stream
and times Python restoration, original rules and emission separately.
`adapter` rebuilds the typed report inside an otherwise ordinary Python CLI.
Keep `sections` separate. Its six clocks measure non-brace statement
reading, formula interning, frame creation, reference resolution and slots,
call decoding and counting, and literal matching. The residual includes
scope operations, static checks, allocations and probe overhead.

## R19 resident histories

[Engineering record](../../projects/033-resident-blocks.en.md) · [中文](../../projects/033-resident-blocks.zh.md)

Use the R18 input directory and toolchain. Rebuild the private wheel at
0.1.1 for the `Resident` interface. The installed Python control can stay
at R17. Run from the repository root on Linux with an available CPU number
in `cpu`, an absolute `corpus` path and an installed Python interpreter in
`py`. The optional allocator experiment assumes glibc. The primary
measurements use the system defaults.

```sh
out=$(mktemp -d)
export CARGO_TARGET_DIR="$out/build" PYTHONHASHSEED=7 PYTHONDONTWRITEBYTECODE=1
unset GLIBC_TUNABLES MALLOC_MMAP_THRESHOLD_ PYTHONPATH SKFD_PATH
bench="$PWD/benchmarks/project033"
(
  cd "$bench/native"
  cargo test --locked --release
  cargo build --locked --release
  maturin build --locked --release -i "$py" --out "$out/dist"
)
uv pip install --python "$py" --no-deps "$out/dist/"*.whl
exe="$out/build/release/resident"
measure_r19() {
  taskset -c "$cpu" "$py" "$bench/resident_bench.py" "$exe" "$corpus" "$@"
}
measure_r19 --task matrix --rounds 6 > "$out/matrix.jsonl"
measure_r19 --task cycles --rounds 16 > "$out/cycles.jsonl"
measure_r19 --task audit --python > "$out/audit.jsonl"
"$py" "$bench/resident_summary.py" "$out/matrix.jsonl" --cycles "$out/cycles.jsonl" > "$out/summary.json"
GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072 measure_r19 --task cycles --rounds 16 > "$out/fixed.jsonl"
```

Each process handles one history. `full` calls the R18 full pass and drops
its facts after every request. `replace` builds a complete new session while the
old one is live. `reuse` keeps only the previous generation, consumes eligible
blocks once and moves their vectors. Every step reads a newly staged file
at the same path with fixed mtime and reruns review. A blank line on stdin
requests the default plan. Nonempty lines list explicit proof targets.
A JSON report is flushed to stdout before one timing receipt on stderr.

The five internal clocks include load, analysis and rebinding, review, JSON
encoding and release or retention. Wall time includes the report write.
No interpreter startup, fixture staging, memory probes or external checks
are charged to this Rust request. Check Linux `VmHWM` after resetting the
worker's own peak via `/proc/self/clear_refs` before the request. Track the
maximum of all request peaks for the history. The summary rejects missing
resets, mixed audits, mismatched output, incorrect order, incomplete pairs
and unexpected fallback. It reports medians of paired full/reuse ratios
and separately takes the median of each time, including sums within each
history. Never add medians to obtain the end-to-end result.

The audit exports the actual resident facts and compares every byte with
a separate fresh Rust program. It checks frozen R18 fact digests and R3/R9
report digests where applicable. `--python` also instantiates one PyO3
`Resident` per history. Audit timings and memory include this extra work
and are excluded. To check a private wheel in an isolated installation,
run `bash benchmarks/project033/native/check-wheel.sh host "$out/host"`.
Use `zig` in place of `host` with a Zig-enabled Maturin and Zig available
for the prospective x86-64 manylinux 2.17 build. The script checks the
requested tag and installed module, never uploads and never falls back to
a different platform. Production releases remain with Project 030.

## R20 resident memory

[Engineering record](../../projects/033-memory-layout.en.md) · [中文](../../projects/033-memory-layout.zh.md)

Use the Linux setup, installed R17 Python control, `cpu`, `py` and pinned
`corpus` from R19. Use a disposable Python environment. The two resident
executables must come from distinct builds. The same-process `full` control
uses the new shared parser. Keep profiling separate from all timings.

```sh
set -euo pipefail
bench="$PWD/benchmarks/project033"
out=$(mktemp -d)
export PYTHONHASHSEED=7 PYTHONDONTWRITEBYTECODE=1
unset GLIBC_TUNABLES MALLOC_MMAP_THRESHOLD_ SKFD_PATH PYTHONPATH
git archive e27d831cbfd31bf5b8c6b1d42d8f482ed20762e5 benchmarks/project033/native | tar -xf - -C "$out"
prior="$out/benchmarks/project033/native"
(cd "$prior" && CARGO_TARGET_DIR="$out/old" cargo build --bin resident --locked --release)
(
  cd "$bench/native"
  export CARGO_TARGET_DIR="$out/new"
  cargo test --release --locked
  cargo build --release --locked
  maturin build --locked --release -i "$py" --out "$out/dist"
)
uv pip install --python "$py" --no-deps "$out/dist/"*.whl
old="$out/old/release/resident"
new="$out/new/release/resident"
for task in matrix cycles facts; do
  taskset -c "$cpu" "$py" "$bench/memory_bench.py" "$old" "$new" "$corpus" --task "$task" > "$out/$task.jsonl"
done
"$py" "$bench/memory_summary.py" "$out/matrix.jsonl" "$out/cycles.jsonl" > "$out/summary.json"
"$py" "$bench/resident_bench.py" "$new" "$corpus" --task audit --python > "$out/audit.jsonl"
"$py" "$bench/heap_probe.py" "$prior" "$out/heap19"
"$py" "$bench/heap_probe.py" "$bench/native" "$out/heap20"
"$py" "$bench/memory_bench.py" "$out/heap19" "$out/heap20" "$corpus" --task heap > "$out/heap.jsonl"
```

The matrix uses all six permutations of `full`, `r19` and `r20`, each
starting from an empty worker. The first request stages `before.mm` and
the next two stage `after.mm` and `before.mm` at the same path. The long
series uses four pairs of independent workers in AB, BA, BA, AB order.
Each worker sees the seed once and 16 edit/undo pairs. Take the median of
the 16 sums within each process, then the median of the four medians.
Compare the maximum request peak of each process. Report the largest of
those maxima alongside the median. A report, status or work mismatch stops
the runner. The summary rejects mixed measurement types, broken clocks,
incorrect order, invalid high-water accounting, reset and fallback.

`facts` compares all 33 complete resident fact exports against the frozen
R18 digests. `audit` adds the R19 controls, a bytewise fresh comparison and
the installed PyO3 session. Neither task contributes times or memory.

`heap_probe.py` copies only the manifests and Rust source into a temporary
directory, inserts checked markers, and builds offline using the Cargo
cache or vendored dependencies. The separate single-threaded driver
forwards allocations to `System`. Its `heap` array records requested live
bytes at entry, after load, before retiring the prior state, before and
after literal matching, after the report, then the maximum live bytes.
The last three entries measure source, outer row and remap capacities
immediately before retirement. They overlap the live count. An extra
command after the last request drops the session and measures live bytes
and process RSS. The probe excludes allocator bookkeeping, non-Rust
allocations and short-lived internal copies during `realloc`. It is never
linked into a normal worker, Python extension or published package.

## R21 semantic contract

[Contract](../../references/019-semantic-kernel.en.md) · [中文契约](../../references/019-semantic-kernel.zh.md) · [Evidence and roadmap](../../projects/033-semantic-kernel.en.md) · [中文记录](../../projects/033-semantic-kernel.zh.md)

Use a checkout with the development dependencies. The first command needs
only Python and the repository. The Rust tests use the existing 033 crate.
The ordering control in `semantic_contract.py` runs the same resolved units
through two paths. The installed linker may still reject two documented
permutations on 0.3.0. The control must accept all twelve valid orders,
match source maps and bytes, and reject both invalid orders.

```sh
python -m pytest -q -s --no-cov tests/feature/test_semantic_contract.py
bench="$PWD/benchmarks/project033"
export CARGO_TARGET_DIR="$(mktemp -d)"
cargo test --locked --release --manifest-path "$bench/native/Cargo.toml"
cargo build --locked --release --manifest-path "$bench/native/Cargo.toml" --bin skfd-analysis-baseline
```

For the strict comparison install the matching core and native packages
(0.3.0 in this record) with pytest in an isolated environment. Use the
executable from the preceding build and metamath-knife 0.3.9 on PATH.
These examples use Linux and the R17 `corpus` directory containing the
three pinned databases. No input database is needed for the pytest command.

```sh
export SKFD_R21_NATIVE="$CARGO_TARGET_DIR/release/skfd-analysis-baseline"
export SKFD_R21_KNIFE="$(command -v metamath-knife)"
export SKFD_R21_STRICT=1
unset SKFD_PATH
python -m pytest -q -s -o addopts= tests/feature/test_semantic_contract.py
python "$bench/semantic_census.py" "$corpus" "$SKFD_R21_NATIVE" --bindings
```

The default census verifies input bytes and R18 full-fact digests, then
prints three JSON lines. Counts of repeated calls and unused assertion
slots are per proof. The distinct-entry column sums the number of distinct
unused assertions per proof. An unused optional hypothesis is excluded.
`--bindings` adds 103 small comparisons against the Python CLI and 33
plus 8 resident requests against fresh native reports and the existing
R19 checks. The description edit uses the finding count and fresh report
as controls. Run outside timing loops. These tests check projections and
local decisions. They cannot issue a release acceptance record.


## R22 MM front end and shared input

[Engineering record](../../projects/033-mm-frontend.en.md) · [中文](../../projects/033-mm-frontend.zh.md)

The private wheel enables both `frontend` and `python`. Neither
the published review registration nor the CLI selects this path.
Start in the repository root in an isolated environment with the core
package, pytest and Maturin. The Rust tests need only the locked crate
and Rust toolchain. The strict worker tests below also need Linux with
memfd seals, the matching native package (0.3.0 here) and metamath-knife.

```sh
bench="$PWD/benchmarks/project033"
manifest="$bench/native/Cargo.toml"
out="$(mktemp -d)"
export CARGO_TARGET_DIR="$out/target" PYTHONHASHSEED=7
cargo test --release --locked --manifest-path "$manifest" --features frontend
maturin build --release --locked --manifest-path "$manifest" \
    -i "$(command -v python)" --features frontend,python --out "$out"
python -m zipfile -e "$out"/skfd_analysis_baseline*.whl "$out/module"
export PYTHONPATH="$out/module${PYTHONPATH:+:$PYTHONPATH}"
export METAMATH_KNIFE="$(command -v metamath-knife)"
export SKFD_RPN_EXPERIMENT="$(python -c 'import proof_scaffold_native.skfd_rpn_experiment as r; print(r.__file__)')"
export SKFD_R22_STRICT=1
unset SKFD_PATH
python -m pytest -q -o addopts= tests/feature/test_mm_frontend.py
python -m benchmarks.project033.mm_frontend.workers
```

The worker exercise replays local [recorded responses](../../examples/agent_team).
It launches four Python processes with explicit descriptor lists. They use
the sealed source image and Project 030's checked proof seeds. The single
coordinator integrates the three replies in manifest order and independently
verifies the resulting artifact. No model calls or credentials are involved.
Without `SKFD_R22_STRICT` the tests skip missing optional tools. The shared
mapping experiments are Linux-only.

Use the same pinned `corpus` directory as R21. The first command validates
the inputs and compares every event and raw token site with an independent
Python projection, including the generated nine-file closure. The second
uses the single-file downstream consumer. The last two commands are separate
experiments. Use an available logical CPU in place of 3 as needed.

```sh
python "$bench/frontend_bench.py" "$corpus"
python "$bench/frontend_bench.py" "$corpus" --project
taskset -c 3 python "$bench/frontend_bench.py" "$corpus" --time
for run in 1 2 3; do
    python -m benchmarks.project033.mm_frontend.workers --memory "$corpus/set.mm"
done
```

The timing control alternates Rust-first and Python-first pairs in the
order R/P, P/R, P/R, R/P. It checks counts on every request. Both readers
load files and scan through comments, with no retained audit trace.
The memory control checks the single-file directory and each line,
label and opcode, drops the publisher mapping, then measures only the
workers' source mappings in `/proc/self/smaps`. The private control dirties
one byte per page without changing its value. Compare the output plan
digest with the first command and keep page accounting separate from
process RSS, proof state, cold startup and the verification workflow.

## R23 ordered units and shared sessions

[Decision and measurements](../../projects/033-unit-ir.en.md) · [中文](../../projects/033-unit-ir.zh.md)

Start in the repository root with the R22 tools and `corpus` above. Build the
private wheel with `unit,python`. The `unit` feature includes `frontend`. Extract the new
wheel ahead of any previous research wheel of the same version. Leave
the released `proof_scaffold_native` installed.

```sh
bench=benchmarks/project033
manifest=$bench/native/Cargo.toml
out="$(mktemp -d)"
export CARGO_TARGET_DIR="$out/target"
cargo test --locked --release --manifest-path "$manifest" --features unit
cargo build --locked --release --manifest-path "$manifest" --features unit --bins
maturin build --locked --release --manifest-path "$manifest" --features unit,python -i "$(command -v python)" --out "$out"
python -m zipfile -e "$out"/skfd_analysis_baseline-*.whl "$out/module"
export PYTHONPATH="$out/module:$PWD${PYTHONPATH:+:$PYTHONPATH}"
export SKFD_R22_STRICT=1 SKFD_R23_STRICT=1 PYTHONHASHSEED=7
python -m pytest -q -o addopts= tests/feature/test_unit_ir.py tests/feature/test_mm_frontend.py
python "$bench/unit_bench.py" "$corpus"
python "$bench/unit_bench.py" "$corpus" --task project
```

The audit reads three fixed monoliths and an include closure. It compares
every row and computes v1 anchors with the existing Python serializer.
The projection runs through the R22 consumer that shares the Rust frame
algorithm with R23. Keep these checks separate from measurements.

On Linux with memfd seals, readable `smaps` and writable self `clear_refs`,
run each command separately. The allocator setting records the glibc control
used for the two image histories and worker runs. These results depend on
the platform, allocator and workload.

```sh
bin="${CARGO_TARGET_DIR:-$bench/native/target}/release"
export GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072
for series in edit controls; do
    python "$bench/unit_controls.py" "$bin/resident" "$corpus" "$series"
done
python "$bench/memory_bench.py" "$bin/resident" "$bin/resident" "$corpus" --task facts
for n in 2 1; do
    python "$bench/unit_bench.py" "$corpus" --task history --rounds 16 --capacity "$n"
done
python -m benchmarks.project033.mm_frontend.unit_workers "$corpus/set.mm"
```

The eleven controls compare the full binary, the resident and PyO3 in
sequence. They compare status and report bytes and check the two binaries’
fact digests. The facts-only mode uses the current resident binary for the R20 path.
For each IR capacity compare all 33 image digests and the reuse bits, then
summarize the 31 requests after the first two builds. The worker experiment
compares independent and shared session factories **on the same mapping**.
Each vector gives first session, 256 more on that target, 256 forks of one
attempt and 255 further targets, in that order. The values are per operation.
With `trace=false` use the median of three workers' private page deltas outside
the mapping. With `trace=true` one worker reports retained Python allocations.
Do not add those two measurements. `pss_kib` covers the mapped image alone.

## R24 link planning and emission

[Decision and measurements](../../projects/033-link-planning.en.md) · [中文](../../projects/033-link-planning.zh.md)

Use the R22 corpus and a development install of **the current checkout**.
Keep the 0.3.0 released native extension for Project 030. Point
`METAMATH_KNIFE` at the independent executable. From the repository root
in a fresh environment with the R22 prerequisites, run

```sh
bench=benchmarks/project033
manifest=$bench/native/Cargo.toml
out="$(mktemp -d)"
export CARGO_TARGET_DIR="$out/target"
cargo test --locked --release --manifest-path "$manifest" --features link
cargo clippy --locked --release --manifest-path "$manifest" --all-features --all-targets -- -D warnings
maturin build --locked --release --manifest-path "$manifest" --features link,python -i "$(command -v python)" --out "$out"
python -m zipfile -e "$out"/skfd_analysis_baseline-*.whl "$out/module"
export PYTHONPATH="$out/module:$PWD${PYTHONPATH:+:$PYTHONPATH}"
export SKFD_R24_STRICT=1 PYTHONHASHSEED=7
python -m pytest -q -o addopts= tests/linker/test_ordered_planning.py tests/feature/test_link_kernel.py
export GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072
python "$bench/link_bench.py" "$corpus" > "$out/links.jsonl"
python -m benchmarks.project033.mm_frontend.link_workers
```

`link` includes `unit` and `frontend`. The isolated full-link comparison
uses Linux peak RSS in KiB. Run serially with free space for the emitted
database, the split copy and two verifier processes in succession.
Select a single input with `--case set`, `--case before`, `--case after` or
`--case split`. Check all fields except `metrics` across repeats. The split
case must produce the same MM digest as the monolith when both run. Its
source locations are compared against the corresponding split Python run.
The two output modes for ordinary proofs, valid and invalid compressed
slots and ordered access diagnostics are covered by the fixtures.

The last command needs Linux memfd seals, `SKFD_RPN_EXPERIMENT` from the
released native package and the existing `examples/agent_team` files.
The host creates a fresh handoff and sends the sealed link and unit
descriptors to three processes. Verify all three old replies are refused,
the stale commit fails and the integrated output matches a cold rebuild.
No network, model call, or remote publication is involved.

## R25 proof operations and local replay

[Results](../../projects/033-proof-operations.en.md) · [中文](../../projects/033-proof-operations.zh.md)

Use the R22 corpus, a development install of this checkout and the R24 Linux
worker prerequisites. Build **both** wheels from this tree. Keep their local
builds separate from any published wheels with the same versions.
Set `METAMATH_KNIFE` to a verified executable. From the repository root run

```sh
bench=benchmarks/project033
manifest=$bench/native/Cargo.toml
out="$(mktemp -d)"
export CARGO_TARGET_DIR="$out/target"
cargo test --locked --release --manifest-path "$manifest" --features operations
cargo clippy --locked --release --manifest-path "$manifest" --all-features --all-targets -- -D warnings
cargo build --locked --release --manifest-path "$manifest" --features operations --bins
maturin build --locked --release --manifest-path benchmarks/project030/native/Cargo.toml -i "$(command -v python)" --out "$out"
maturin build --locked --release --manifest-path "$manifest" --features operations,python -i "$(command -v python)" --out "$out"
for whl in "$out"/*.whl; do python -m zipfile -e "$whl" "$out/module"; done
export PYTHONPATH="$out/module:$PWD${PYTHONPATH:+:$PYTHONPATH}"
export SKFD_RPN_EXPERIMENT="$out/module/proof_scaffold_native/skfd_rpn_experiment.abi3.so"
export SKFD_R21_NATIVE="$out/target/release/skfd-analysis-baseline"
export SKFD_R25_STRICT=1 PYTHONHASHSEED=7 GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072
python -m pytest -q -o addopts= tests/feature/test_proof_operations.py
python -m benchmarks.project033.mm_frontend.link_workers --operations
python "$bench/operation_controls.py" "$corpus"
python "$bench/operation_edits.py"
python "$bench/operation_bench.py" "$corpus" --commands
python "$bench/operation_bench.py" "$corpus" --verify
```

Run the measurements serially. Use `--native` with the previous binary for
an independent comparison of the ordered proof rows. The second run can
use the new binary. Ignore only `metrics` when comparing these runs. The
measurement process uses Linux `VmHWM` and returns no audit rows. A separate
worker writes every proof row, which is checked against the fact stream
and the pinned R18 digest. The split case checks the inclusion closure and
uses the original monolith for lint. `--verify` first checks the selected monoliths with both independent
commands, before allocating report buffers and trace files. A split selection
verifies the pinned monolith once. `--commands` runs the Python CLI
entry point with and without the private batch decoder and the standalone
Rust review binary. It compares the full output before normalizing paths.

`operation_edits.py` rotates the measured implementations after one warmup.
It checks the 19 results and proof identities, records the actual backend
for each call and reports medians in microseconds. The `installed` row
follows the companion dispatch policy using the local build. The `eager`
control differs from `operations` only in how much of the suffix is encoded
before the first checkpoint comparison. `operation_controls.py` mutates
temporary copies of the first 476 and 733 lines. It requires identical
review bytes and opposite independent decisions on each pair.

## R26 installation and dispatch

Start from the [release procedure](../../RELEASE.md) and the host build
in [build-native](../../.github/actions/build-native/action.yml). Keep the
portable wheel and the host companion in the same clean directory. Assemble
the platform wheel once. Run the following from the repository root on
Linux with an existing uv development environment and the R19 corpus.

```sh
python tests/distribution/release_check.py --bundle dist
tests/distribution/check-native.sh dist 3.11
tests/distribution/check-native.sh dist 3.15
run=$(mktemp -d)
uv venv --python 3.12 "$run/env"
python_bin="$run/env/bin/python"
uv pip install --no-index --find-links dist --python "$python_bin" proof-scaffold
unset PYTHONPATH SKFD_PATH
export PYTHONHASHSEED=7 GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072
for mode in history commands repeat
do
    "$python_bin" benchmarks/project033/kernel_bench.py "$corpus" --case "$mode" > "$run/$mode.jsonl"
done
"$python_bin" -m benchmarks.project033.mm_frontend.link_workers --installed
```

The worker replay needs Linux sealed files and `METAMATH_KNIFE` pointing to
the pinned verifier. Each child negotiates the same six capabilities. It
does not import the separate benchmark extension. Check the accepted byte
digest, stale replies and stale attempt. For release selection on all seven
target tags run `python tests/distribution/release_check.py --dist dist`
with pip available after collecting the complete eight-file matrix.

The command comparison includes interpreter launch, CLI selection and
captured output. `commands` runs the bundled default then explicit Python.
`repeat` adds the reverse and forward pairs at each input. Child peak RSS
is measured in a fresh supervisor per command. `history` uses separate
processes for full and resident requests. Each starts with #5436 before
the change and applies sixteen edit/undo pairs. The parent replaces the
file and fixes timestamps outside the timer. Peak RSS is cumulative in
each worker. The previous output is released between calls. Compare bytes at
one path within a run and normalized hashes across runs. Only the absolute
entry path is normalized. Findings and status are checked separately from
proof validity. See the [R26 record](../../projects/033-kernel-integration.en.md).
