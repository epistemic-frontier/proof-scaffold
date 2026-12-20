# Project 030 cold-build control

The separate [lemma discovery experiment](discovery/README.md) searches for
intermediate rules and checks reuse on a second goal. It leaves the pinned
cold-build control and its policies unchanged.

The [first blind trial](blind/README.md) records a failed transfer, the
independent agents' submissions and a comparison of two decompositions
of a single verified proof.

The target `minimp-syllsimp` derives `|- ( ( ( ph -> ps ) -> ch ) -> ( ps -> ch ) )` in 5,117 normal RPN steps. It directly uses `ax-mp`, `minimp`, `mp2`, `mp2b` and `wi`. The fixed candidate trace removes its final call to `mp2b`, then restores the original proof. Both verifiers must diagnose the rejected target and accept the original monolith.

Run from the ProofScaffold checkout with two sibling clones available under a common directory. The runner reads the pinned Git objects, extracts them to fresh temporary directories and invokes the package driver at conformance level 1. No checkout of either input is modified. Use Python 3.12 or later for the benchmark.

```sh
uv sync --locked --all-extras
uv run --frozen python benchmarks/project030/baseline.py /path/to/clones --knife /path/to/metamath-knife
```

The inputs are [metamath-logic at 334e54b](https://github.com/epistemic-frontier/metamath-logic/tree/334e54b745ba54dab89e76ec1a59f8530cd923cc) and [metamath-prelude at 9af1b7e](https://github.com/epistemic-frontier/metamath-prelude/tree/9af1b7edf3a359f29e3d4bf33731f24ff1319057). These historical packages declared ProofScaffold 0.0.10. This experiment exercises their source with the v0.0.13 driver. Its 1,082,625-byte normal monolith contains 2,682 theorems, covers all 2,681 declared proof labels, and has SHA-256 `659ac5579e79b4897d97df583cdab323ebe9ff08ead1958353ca8aead033d21c`.

[axioms.policy](axioms.policy) freezes the axiom-bearing declarations and scopes of the pinned baseline for regression comparison. Changes require independent review. The baseline runner reads this fixture on every run. Production projects must supply their own approved foundation. The standalone audit accepts an explicit policy file:

```sh
python -m skfd.verifier.axiom_audit build/release.mm --approved path/to/foundation.policy
```

The optional `--expected-exports` flag adds the project's independently maintained
public theorem contracts. The cold control passes [exports.policy](exports.policy)
for both normal and compressed output. It checks `minimp-syllsimp` and `mp2b`.
The full-file digest continues to pin the other theorems and the proof bytes.

```sh
python -m skfd.verifier.axiom_audit build/release.mm \
  --approved benchmarks/project030/axioms.policy \
  --expected-exports benchmarks/project030/exports.policy
```

Each `$a` declaration in the exports file describes a required `$p` in the
delivered database. Only the foundation policy grants axiom approvals. The
export comparison pins the public label, constants and typecodes, ordered
mandatory hypotheses, conclusion and mandatory disjoint-variable pairs.
Variables may be consistently renamed. Other proved helpers may be present.
The independent verifiers still check the proofs.

## Initial measurements

Two fresh Python 3.12.13 processes on Linux x86-64 with two Intel Xeon Platinum 8259CL vCPUs produced the same digest. The processes used different hash seeds. Filesystem caches were left to the OS. The columns report wall-clock seconds, rounded, with verifier process startup included.

| Measured operation | Seed 7 | Seed 37 |
|---|---:|---:|
| Discover, load and compile packages | 5.529 | 5.245 |
| ↳ Build-module loading within that total | 0.507 | 0.513 |
| Link, emit and write artifacts | 0.270 | 0.268 |
| ↳ Text emission within that total | 0.050 | 0.051 |
| Compare 59 axiom frames | 0.188 | 0.184 |
| mmverify on the original | 0.523 | 0.524 |
| knife on the original | 0.036 | 0.035 |
| mmverify on the damaged proof | 0.191 | 0.181 |
| knife on the damaged proof | 0.036 | 0.036 |

Input extraction is outside these timings. The JSON report includes tool hashes, input revisions, coverage, direct assertion dependencies and unrounded timings. The reference knife binary was built from revision `76fc9f7f39f46f4c43499a0c2bd1402eb8b1cf9a` and has SHA-256 `74c4b7dc2fa48ed34640217fab7224fbe9eb9f1239bfbf6609357bf24a67bc3a`. This measures control A. Subsequent session and prefix-cache experiments can replay the same final-step edit for B and C.

## Resident single-target experiment

Append `--resident` to the control command. The experiment first runs the full independent checks and matches the pinned digest. It then opens a read-only environment at the target's declaration in that verified normal monolith. Both verifiers separately replay the broken and repaired proof in an isolated development file with scoped axiom stubs. Only the full original carries release evidence.

The experimental Python entry point accepts the bytes and the digest obtained from independent verification:

```python
from skfd.proof.session import ProofSession
from skfd.proof.slice import TheoremSlice

env = TheoremSlice.from_verified(data, "minimp-syllsimp", verified_sha256=verified_digest)
session = ProofSession(env)
attempt = session.start_attempt()
attempt.check()                         # establish prefix checkpoints
end = len(env.proof)
revision = attempt.replace_steps(end - 1, end, (), revision=0)
failure = attempt.check()               # final_stack_size at end of proof
revision = attempt.replace_steps(end - 1, end - 1, env.proof[-1:], revision=revision)
result = attempt.check()
if result.status == "accepted_locally":
    attempt.commit(revision=revision)
    assert session.proof_tokens == env.proof
```

Offsets address a specific RPN revision. A session allows the target's original direct assertion imports and its active hypotheses, including proof-only variables. This bounds the first experiment to edits within the verified dependency graph. Attempt-private checkpoints store the stack and open-goal state at 64-step boundaries and the end of a replayed prefix. Edits discard checkpoints after the first differing step. A grounded hole can advance a provisional stack; an unresolved hole stops it. Both block local commit. A stale attempt must restart against the new session revision.

B replays the complete target on each edit. C enables prefix checkpoints. The table measures patch plus local check in one Python process after the initial check. Each action was repeated 25 times on the same trace. Extraction, external verifier startup and full-chain validation are outside the hot timings. Different-candidate throughput, author-DAG editing and multi-target integration require separate experiments.

| Mode | Edit | p50 ms | p95 ms | Steps checked, first / median |
|---|---|---:|---:|---:|
| B | remove | 11.058 | 13.058 | 5116 / 5116 |
| B | restore | 11.077 | 13.265 | 5117 / 5117 |
| C | remove | 0.025 | 0.046 | 60 / 0 |
| C | restore | 0.040 | 0.056 | 1 / 1 |

One-time environment extraction took 87.3 ms. The first C deletion replays from step 5,056. Subsequent deletions reuse the terminal checkpoint at step 5,116 and still check final stack shape. Restoration executes the single helper step. The committed repaired token tuple equals the cold control.

## Distinct candidates and middle edits

Pass `--candidates` to the same cold-control command. The workload pins 32 distinct RPN sequences and their execution order. It changes one `wph` operand to `wps` near the center of each of 25 equal-width bins. Seven additional candidates inline each occurrence of `mp2` or `mp2b`, substituting the caller's argument subproofs into the helper body. All 32 preserve the public statement. Both external verifiers run on every candidate's **full monolith** before timing local checks. The JSON report includes each proof hash, first differing RPN offset, diagnostic offset, checkpoint position, executed step count and timing.

Each mode checks the original target once. Each candidate then forks that same parent revision, applies its patch, checks it and rolls back. Siblings share immutable proof and stack values, and independently own their checkpoint indexes. A session commit invalidates other attempts on the old base. The benchmark checks agreement of the complete local diagnostics between B and C, including the first failing rule and formula difference. Throughput covers the serial batch of 32 distinct children, including branch and rollback. The seed check and external verification are outside the batch. Percentiles summarize the heterogeneous candidates in one run.

A middle edit at zero-based offset 2,562 first fails an essential hypothesis at offset 2,626. B executes 2,627 steps. C resumes at 2,560 and executes 67. In contrast, expanding the final `mp2b` changes the proof stream from offset 6. Both modes execute all 5,129 steps in that valid candidate. The location of the first changed RPN token determines the reusable prefix.

| Process hash seed | Mode | Distinct candidates/s | p50 ms | p95 ms |
|---|---|---:|---:|---:|
| 7 | B | 117.5 | 9.47 | 12.93 |
| 7 | C | 308.7 | 1.80 | 11.96 |
| 37 | B | 109.4 | 9.49 | 16.60 |
| 37 | C | 304.2 | 2.09 | 11.68 |

Both fresh-process runs used the Step 1 host and verifier binaries. The 25 operand changes were rejected and all seven inlinings were accepted. Verdicts, first local diagnostics and step counts agreed across seeds.

### RPN steps rechecked per edited step

The same `--candidates` report includes `edited_steps` for each edit and
`recheck_work` for each mode. To count a contiguous edit, trim the common
prefix and the nonoverlapping common suffix from the old and new RPN streams,
then take the larger remaining length. A one-token substitution counts once.
Matching interior tokens remain inside the span. Each group divides its total
executed RPN steps by its total edited steps; a rejected candidate contributes
only work through its first diagnostic.

| Edits | Candidates | Edited steps | B checked | C checked | B checked / edited | C checked / edited |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Operand replacement | 25 | 25 | 83,149 | 19,853 | 3,325.96 | 794.12 |
| Helper inlining | 7 | 14,144 | 36,747 | 20,619 | 2.60 | 1.46 |
| All edits | 32 | 14,169 | 119,896 | 40,472 | 8.46 | 2.86 |

The seven inlinings account for almost the entire denominator. For a search
that mainly replaces single operands, the first row gives the relevant cost
on this trace. Each operand substitution still takes an average of 794.12
steps with prefix reuse, including the work to reach its first diagnostic.

### Work before and after the first changed instruction

The same report splits each candidate's executed steps into
`replayed_prefix_steps` (from the restored position up to the edit) and
`checked_from_edit` (from the first difference through the first diagnostic
or completion). A failing instruction counts once. Final stack comparison
executes zero additional RPN instructions.

| Candidates | Unchanged prefix checked, B | Unchanged prefix checked, C | From edit onward, either mode |
| --- | ---: | ---: | ---: |
| 25 operand replacements | 64,010 | 714 | 19,139 |
| 7 helper inlinings | 16,270 | 142 | 20,477 |

For a single operand replacement, mode C averages 28.56 steps before the
edit and 765.56 from the edit through the diagnostic. Even a checkpoint
exactly at each edit could remove at most 714 of the 19,853 executed steps
(3.60%) on those candidates under the same linear checking algorithm. This
bound concerns instruction counts; the costs of individual instructions vary.

## Scheduled duplicate candidates

Pass `--schedule` to the cold-control command. It runs the pinned 32-candidate comparison, including both full verifiers, then starts a fresh Python worker for each result-cache capacity. The serial trace submits each edit twice consecutively and revisits the whole corpus once (96 tickets). Four additional tickets are cancelled before dispatch. A final parent edit exercises stale-revision rejection after the cache has been populated.

```python
from skfd.proof.scheduler import CandidateQueue

queue = CandidateQueue(parent, revision=0, max_pending=100, cache_size=32)
ticket = queue.submit(start, stop, replacement)
feedback = queue.run_next()
assert feedback is not None and feedback.ticket == ticket
```

Dispatch is FIFO. Queue-local ticket IDs identify submissions. Cancellation succeeds while a ticket is waiting. Each queue belongs to one parent revision; dispatch checks that revision under the session lock before serving a cached result. Cache entries use the complete candidate RPN tuple, so equivalent patches share verdicts and different hole identities remain distinct. Each hit reports zero steps executed. Pending limits and LRU capacities count entries. Retaining long RPN tuples has a memory cost dependent on proof length.

The table measures feedback deliveries per second on the repeated trace. It includes submission, cancellation, dispatch and collection of diagnostics. Independent full verification, process setup, the initial prefix check and memory sampling are outside the timer. For each worker, Linux PSS and private memory are sampled after seeding, after queuing and after draining. The deltas below compare drained to seeded with the result cache and feedback still resident. They describe the whole worker at those points; transient peaks require separate sampling.

| Seed | Cache entries | Hits / 96 | Checks | RPN steps | Feedback/s | PSS delta KiB | Private delta KiB |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 7 | 0 | 0 | 96 | 121,416 | 297.3 | 988 | 988 |
| 7 | 8 | 32 | 64 | 80,944 | 421.7 | 1,400 | 1,400 |
| 7 | 32 | 64 | 32 | 40,472 | 723.0 | 2,292 | 2,292 |
| 37 | 0 | 0 | 96 | 121,416 | 295.8 | 996 | 996 |
| 37 | 8 | 32 | 64 | 80,944 | 402.9 | 1,400 | 1,400 |
| 37 | 32 | 64 | 32 | 40,472 | 729.8 | 2,292 | 2,292 |

All six workers returned the same ordered statuses and diagnostics, skipped the four cancelled tickets, and rejected the stale dispatch. The workload contains 32 distinct candidates; the throughput column counts all 96 feedback deliveries.

## Process-pool experiment on distinct candidates

Pass `--process-pool` to the cold-control command. It verifies all 32 distinct full artifacts with mmverify and knife, then runs a serial coordinator and three separate coordinators with 1, 2 or 4 spawned workers. These are benchmark processes with independent copies of the snapshot and checkpoints. CandidateQueue from PR #28 retains its serial dispatch policy.

Each worker reads the artifact from disk, checks the expected digest, reconstructs the theorem environment and checks the seed proof exactly once. A startup barrier ensures every worker is ready. Each batch submits the 32 distinct edits with no result caching. The coordinator sends RPN patches, collects complete local results as they arrive and restores canonical candidate order. Six batches alternate forward and reverse submission. The ordered result digest covers status, source and target identity, revisions, step counts and the full diagnostic. Both independent verifiers supply the expected verdicts.

Throughput includes patch dispatch, replay, IPC where applicable, and collecting ordered results. Cold first-batch time adds process startup, snapshot loading and seed checking. It excludes building the input monolith and preparing the edit corpus, which are common to all configurations. First-feedback latency starts at dispatch on an already seeded pool and ends when the coordinator gets the first result, regardless of candidate ID. Memory is the sum of Linux PSS or private memory for the coordinator and all proof workers, sampled after replay while they are resident. The Python resource tracker and transient peaks are outside that sample.

| Seed | Workers | Startup ms | Startup + first batch ms | Median first feedback ms | Candidates/s | Total PSS MiB | Private MiB | Batches received out of order / 6 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 7 | inline | 71.5 | 218.2 | 11.7 | 229.5 | 23.1 | 18.6 | 0 |
| 7 | 1 | 289.4 | 441.3 | 13.6 | 199.6 | 39.1 | 33.7 | 0 |
| 7 | 2 | 392.3 | 517.0 | 15.1 | 204.0 | 56.0 | 49.6 | 6 |
| 7 | 4 | 783.0 | 910.1 | 14.2 | 250.4 | 88.7 | 81.2 | 6 |
| 37 | inline | 84.1 | 234.2 | 11.3 | 244.9 | 23.2 | 18.6 | 0 |
| 37 | 1 | 299.5 | 461.0 | 15.6 | 220.5 | 39.2 | 33.7 | 0 |
| 37 | 2 | 395.0 | 517.7 | 13.8 | 256.6 | 56.0 | 49.6 | 6 |
| 37 | 4 | 819.1 | 943.1 | 15.1 | 266.3 | 88.9 | 81.4 | 6 |

All eight fresh coordinators produced the same ordered diagnostic and work-count digest. On this two-vCPU host the inline control had the lowest startup cost, lowest first-batch time and smallest resident footprint in both runs. Keep it as the default for this workload. Larger batches or machines with more CPU capacity need their own measurements before adopting a process pool.

## Serial replay hot path

Pass `--hot-path` to the cold-control command. It runs the 32-candidate full-monolith differential test, then launches separate Python processes for timing and cProfile. Each process seeds the original proof once and warms up with one batch. Each timed batch forks all 32 candidates sequentially, applies their edits, checks them and rolls them back. Eight batches run with prefix reuse and no result cache. The timer excludes setup, comparison of receipts and external verification. The pinned receipt from the inline control in PR #29 covers all statuses, diagnostics, revisions and step counts. Use the script directly with an existing pinned normal monolith to compare implementations without repeating the cold build.

A baseline profile at commit `70b3fec` recorded 20,165 substitutions in 40,472 executed proof steps. Substitution took 0.245 s cumulatively out of 0.424 s of instrumented batch time. The generator expression that flattened replacement formulas recorded 734,051 calls. The optimized implementation appends literal tokens and extends a temporary list with each variable's entire replacement tuple before freezing the result. In a second profile, substitution took 0.113 s of a 0.286 s instrumented batch. Use the independent timings below to estimate feedback latency.

For the paired runs both versions use the same benchmark script, input and interpreter. Point `PYTHONPATH` at the control checkout's `src` or the candidate checkout's `src` before launching a fresh process. Seed 7 uses control/candidate/candidate/control order; seed 37 reverses it. Each row aggregates 16 uninstrumented batches of 32 distinct edits. Throughput counts local candidate checks delivered on this fixed trace.

```sh
PYTHONHASHSEED=7 PYTHONPATH=/path/to/control/src .venv/bin/python benchmarks/project030/hot_path.py /path/to/metamath-logic_full.mm
PYTHONHASHSEED=7 PYTHONPATH=src .venv/bin/python benchmarks/project030/hot_path.py /path/to/metamath-logic_full.mm
```

| Seed | Implementation | Median batch ms | Candidates/s |
|---:|---|---:|---:|
| 7 | Control | 127.44 | 253.4 |
| 7 | Optimized | 73.93 | 422.1 |
| 37 | Control | 121.15 | 259.8 |
| 37 | Optimized | 74.93 | 368.3 |

## Opt-in compressed emission

Pass `--compressed` to the cold-control command to emit a second monolith using
`DriverRunner.verify_package(..., compressed=True)`. The compressed file and
its maps use the stem `metamath-logic_full.compressed`. The benchmark compares
all non-proof text with the pinned normal control, audits the axiom frames and
runs both verifiers on the delivered bytes. It also appends an extra proof step
to the compressed target and requires both verifiers to reject it.

Two cold builds with Python 3.12.13 and hash seeds 7 and 37 produced identical
compressed bytes (SHA-256 `1202c0dbcc1faacfa5fed6be125e1f81f9f274feb590a954bec15ac1e750872d`).
The 2,682 theorems occupy 479,204 bytes including declarations, down from
1,082,625 bytes. One Linux run measured the following wall times and peak RSS
for fresh verifier processes using GNU time. Release budgets still require
measurements on larger representative workloads.

| Verifier | Normal time | Compressed time | Normal peak RSS | Compressed peak RSS |
| --- | ---: | ---: | ---: | ---: |
| Packaged mmverify | 0.61 s | 0.63 s | 22,676 KiB | 22,584 KiB |
| metamath-knife | 0.04 s | 0.03 s | 12,072 KiB | 10,304 KiB |

## Replaying a rejected compressed theorem

Use `skfd verify PACKAGE --compressed` for an opt-in package build. The CLI
runs the configured verifiers on the compressed monolith. On a rejection with
a recognized mmverify or knife source location, it retrieves that theorem's
normal RPN from the same build, reconstructs its active scope and checks an
isolated development slice with the rejecting verifier. It scans declarations
up to the target and skips upstream proof verification during replay.

The JSON diagnostic on stderr identifies the failed artifact by SHA-256 and
points to its preserved copy under `target/failed-*/`. A passing normal replay
classifies the difference as `encoding`. If both representations are rejected
at the target, `proof` includes the first attributable zero-based RPN offset
when the local checker can identify one. An offset equal to proof length
denotes the end-of-proof check. Python file and line identify the theorem
declaration. Unlocalized failures and inconclusive replays yield `artifact`.
The original verifier rejection always counts as a failed check.

The cold control's `--compressed` run also checks this path on the damaged
5,117-step target with both verifiers and reports failure-handling time in
`seconds.replay_mmverify` and `seconds.replay_knife`.

## Verifier resource budgets on Linux

Run the cold control with `--budget-iset PATH` to include compressed emission,
the axiom audit, failure replay and a separate resource check. This requires
GNU time at `/usr/bin/time`, GNU timeout, and util-linux prlimit. Extract the
pinned database from a local metamath/set.mm checkout:

```sh
mkdir -p build/030
git -C /path/to/set.mm show cf7f961faff0f17b72f05daf986daed963184da4:iset.mm > build/030/iset.mm
PYTHONHASHSEED=7 uv run --frozen python benchmarks/project030/baseline.py /path/to/clones \
  --knife /path/to/metamath-knife --budget-iset build/030/iset.mm
```

The budget phase gives each verifier a fresh process and the same private,
SHA-256-checked input for each workload. The project normal and compressed
monoliths each have a 10 s wall-time budget, a 96 MiB peak-RSS budget and a
512 MiB hard address-space limit. For the 11,742,539-byte iset.mm database
(16,274 compressed proofs), the provisional benchmark limits are 90 s,
256 MiB peak RSS and 1 GiB address space. These limits apply to each verifier
invocation in the budget phase. timeout enforces the wall limit, prlimit bounds
virtual memory during execution, and GNU time supplies the peak resident size
checked at exit. The process must also produce the expected verifier verdict.
Both verifiers must specifically diagnose a stack with an extra entry on a
small negative control.

The command exits unsuccessfully if any required check fails. The
`verifier_budgets` report records limits, return codes, measurements, tool and
input digests, platform and Python version. iset.mm exercises verifier scaling
on externally authored compressed proofs. The paired project monoliths exercise
ProofScaffold emission on identical declarations. These are workload-specific
budgets; the verifier measurements do not measure linker memory or live
formula payload sizes.

Two cold builds on Linux x86-64 with two available CPUs and Python 3.12.13
produced the following measurements. RSS is in KiB.

| Hash seed | Workload | mmverify time | mmverify peak RSS | knife time | knife peak RSS |
| ---: | --- | ---: | ---: | ---: | ---: |
| 7 | project-normal | 0.80 s | 22,652 | 0.05 s | 11,944 |
| 7 | project-compressed | 0.70 s | 22,332 | 0.04 s | 10,412 |
| 7 | iset | 14.60 s | 68,640 | 0.58 s | 57,744 |
| 37 | project-normal | 0.66 s | 22,616 | 0.04 s | 12,000 |
| 37 | project-compressed | 0.75 s | 22,520 | 0.03 s | 10,300 |
| 37 | iset | 13.32 s | 68,708 | 0.49 s | 57,512 |

## Linker RSS and live proof formulas

Add `--memory-profile` to the cold-control command on Linux with CPython 3.12+
and writable `/proc/self/clear_refs`. It runs compressed and normal builds
in separate worker processes, loading the same pinned package sources in each.
Each worker checks its output digest. The worker resets the Linux RSS high-water
mark at entry to `LinkerV1.link`, records the resident baseline and reads
`VmHWM` at return. The delta includes the stages and generated text and source
map in memory. The report also records the high-water mark through the
driver's artifact and sidecar writes. Allocator reuse can affect the delta.

Separate verifier workers count token slots in formula tuples reachable from
the proof stack and saved-result table after every completed instruction. One
tuple shared by stack and saved references counts once. Distinct tuples with
equal contents each count. The unit is a token slot; this excludes parser
state, temporary substitutions, Python object overhead and the text storage
of the tokens. The benchmark observes the packaged mmverify execution frame.
The ordinary verifier and its resource-budget runs execute without the probe.
Combining `--memory-profile` with `--budget-iset PATH` also profiles the pinned
iset.mm. The operation index in each theorem is one-based and includes Z and
recalls in compressed mode.

Linux x86-64, Python 3.12.13, RSS in KiB:

| Hash seed | Mode | Link entry | Link peak | Peak above entry | Peak through file writes |
| ---: | --- | ---: | ---: | ---: | ---: |
| 7 | normal | 49,592 | 58,740 | 9,148 | 58,740 |
| 7 | compressed | 49,500 | 57,704 | 8,204 | 57,704 |
| 37 | normal | 49,428 | 58,712 | 9,284 | 58,712 |
| 37 | compressed | 49,496 | 57,488 | 7,992 | 57,488 |

| Input | Theorems | Completed instructions | Peak token slots | Theorem at peak | Stack refs | Saved refs | Distinct tuples |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| normal | 2,682 | 119,698 | 4,730 | minimp-syllsimp | 15 | 0 | 15 |
| compressed | 2,682 | 68,756 | 7,306 | minimp-syllsimp | 15 | 25 | 33 |
| iset | 16,274 | 2,261,446 | 17,092 | prdsex | 38 | 219 | 237 |

### Reordering committed normal proofs

On the pinned 2,682-theorem normal database, give `ProofWorkspace` the verified
base digest and `helpers={"impsingle-ax1": {"minimp-ax1"}}`. Replace the earlier
theorem's entire proof with its mandatory hypotheses in declaration order
followed by `minimp-ax1`. Check and commit the attempt. This exercises a forward
reference and requires moving existing consumers as well.

Call `workspace.verify_full(knife=knife_path, approved_axioms=axioms_text,
expected_exports=exports_text)` with the two policies in this directory.
It returns the normal monolith bytes that passed the independent frame audit,
mmverify and knife. The measured artifact was 1,078,801 bytes, SHA-256
`876cabedb0397c7894371dbf0b035b9131c71a28e57e64559073eaad416a15cb`.
Unedited snapshots preserve the original bytes. Edited snapshots normalize
whitespace and omit comments, so source offsets belong to the new artifact.

For compressed output pass `compressed=True` to the same `verify_full`
call. The workspace reads mandatory hypotheses in their final declaration
order after relocation, then uses the linker codec with emitted label names
as the frequency tie-breaker. On the edit above the verified output was
480,809 bytes, SHA-256
`0855525da9784e3cd5bc8a280f41520274e233e8313e32c5d7df129274035f85`.
The workspace input remains a digest-pinned normal monolith.

On a compressed verifier failure, `verify_full` raises
`WorkspaceVerificationFailure`. Its `verifier` identifies the first failed
check; `report` gives the rejected artifact's SHA-256 and evidence path.
The default evidence parent is `build/workspace-failures`; pass `evidence_dir`
to choose another location. A located theorem is replayed with the failing
verifier against normal proof tokens from the same committed snapshot.
The check remains failed even if replay passes. A missing verifier, timeout,
or unlocalized rejection gives an artifact-level report. Workspace inputs
carry emitted labels and RPN offsets, without authoring source locations.

### Forbidden dependencies at workspace integration

Pass `forbidden_dependencies={"minimp-pm2.43": {"luklem5"}}` to
`ProofWorkspace` to require that every proof path from that theorem excludes
the named assertion. Protected theorems may be outside the editable set.
The policy is copied and checked against the verified base when opened.

On the pinned corpus, admit `luklem5` as an extra helper for `minimp-ax1`.
Replace the latter's proof with its mandatory hypotheses in order followed by
`luklem5`. Local checking accepts the candidate. Committing raises
`skfd.proof.dependency_policy.ForbiddenDependency`, whose `path` is
`("minimp-pm2.43", "minimp-ax1", "luklem5")`. The original proof and
dependency graph remain available. During `verify_full`, the release auditor also reconstructs
assertion references from the final bytes and checks the same policy. It
counts explicit calls in normal and compressed proof streams, including calls
made while defining a saved subproof. Unused compressed table entries and
saved-formula recalls introduce no edges.

To apply the rule directly to a self-contained artifact, run
`python -m skfd.verifier.axiom_audit FILE.mm --approved benchmarks/project030/axioms.policy --expected-exports benchmarks/project030/exports.policy --forbid minimp-pm2.43 luklem5`.
Repeat `--forbid THEOREM ASSERTION` for further pairs. Full proof verification
still requires both independent verifiers.

### Cold rebuild of committed workspace proofs

`ProofWorkspace.verify_full` captures committed proof replacements under the
workspace lock. After frame and policy audits and both verifier checks pass,
it rescans the pinned normal database, reconstructs actual dependency edges
from the base and captured proofs, and repeats emission in the selected
format. The two artifacts must match byte for byte. A mismatch fails
verification and reports both SHA-256 digests. Edits committed during
verification are included on the next call.

This rebuild starts at the workspace's verified normal database. Rebuilding
that input from the original Python packages is covered by the package
benchmark. The extra pass runs at full verification time.

### Workspace verification records

Pass `record_path=Path("build/release/verification.json")` to `verify_full`
to publish a versioned JSON record after the audits, both verifiers and cold
rebuild comparison succeed. The return value is the verified artifact.
Match its SHA-256 to `artifact_sha256` in the record before archiving.

The record identifies the verified base, committed proof replacements, encoding,
artifact size and cold-rebuild digest. Audit inputs include SHA-256 of the
exact UTF-8 policy texts, sorted forbidden dependencies, and accepted frame
counts. Verifier evidence includes the two exit codes, the bundled mmverify
script and native executable SHA-256 digests, and the Python version.
`committed_edits_sha256` hashes compact sorted-key JSON mapping edited theorem
labels to their normal proof labels. The output is deterministic for identical
inputs and tools. A failed run leaves any earlier record at the chosen path
intact. Use separate record paths to retain multiple releases.

### Pinning a local attempt to an admitted theorem

Save `session.anchors.statement_hash` and `session.anchors.contract_digest`
when a task admits a theorem. Pass the saved values to
`session.start_attempt(expected_statement_hash=..., expected_contract_digest=...)`
when opening a later snapshot. Either pin can be supplied independently.
`AnchorMismatch` reports the target, field, expected digest and actual digest
before an attempt is created.

The v1 hashes use SHA-256 of compact ASCII JSON arrays with the emitted
assertion label and literal constants. Variables become zero-based integers
by first appearance in ordered essential hypotheses followed by the typed
conclusion. Mandatory disjoint pairs are numeric, sorted within pairs and
then lexicographically. The statement payload is
`["skfd.statement.v1",label,essentials,conclusion,variable_typecodes,dv]`;
the contract payload is
`["skfd.contract.v1",label,ordered_hypotheses,conclusion,dv]`, where each
hypothesis is a kind/formula pair in original declaration order. Proof edits,
optional floats and consistent local renaming preserve both hashes.
Reordering mandatory floats changes the contract digest. The public name
belongs to the emitted monolith namespace; use the verified base digest
separately when a task also pins a particular library snapshot.

### Pinning proof content and the local checking environment

`session.proof_hash` identifies the current committed normal RPN labels.
`attempt.proof_hash` identifies the candidate revision's content, including
grounded and unresolved holes. Pass `expected_proof_hash` and/or
`expected_environment_hash` to `session.start_attempt` to reject a stale
input before editing. Hashes are computed on request. Forks with identical
content have the same proof hash.

The proof payload is `["skfd.proof.v1",steps]`; a closed reference is a
label string and a hole is `["hole",tag,revision,expected_formula_or_null]`.
The environment payload begins with `"skfd.environment.v1"` and the local
checker rules version `"skfd.local-rpn.v1"`. It includes the emitted target,
typed conclusion, sorted active constants, variables and DV pairs, ordered
active hypotheses (label, kind, formula), and sorted admitted import names
with their contract digests. Both use the same compact ASCII JSON and SHA-256
as the statement anchors. A change to a helper's proof alone preserves the
caller's environment. A change to its contract or to an optional local float
or DV can invalidate that environment.

These pins describe local proof content and logical scope. Snapshot identity,
attempt revision, graph cycle checks and release policy still apply. Queue
results remain scoped to their parent revision and graph version.

### Sharing closed RPN checks across snapshots

Create a `LocalProofCache(capacity=128)` from `skfd.proof.session` and pass the
same instance to `attempt.check(cache=cache)` in each session. It stores a
bounded set of successful closed-proof keys in memory. Each key binds the
local environment (including the checker rules version) and the complete RPN
candidate. A hit reports the current snapshot and attempt revision, zero
checked steps and the full proof length in reused steps. Open candidates and
failed RPN checks undergo checking in each fresh attempt.

Workspace checks still derive the candidate's direct dependencies and test
them against the current graph on a hit. Commit still validates graph and
policy under the workspace lock; full release verification runs independently.

On the pinned database, check `minimp-syllsimp` once, then repeat in a fresh
session over the normal forward-reference edit described above. The base and
edited artifact SHA-256 differ; the target's proof and local environment
match. The first attempt checks 5,117 steps and the second reuses all 5,117.

### Sharing proof checks between candidate queues

Pass the same `LocalProofCache` as `shared_cache` to each `CandidateQueue`.
The queue first looks for its own verdict for the parent revision and current
graph version. On a miss, it can reuse a closed RPN check and still checks
the current graph. `ScheduledResult.cache_hit` counts only queue-local verdict
hits. `shared_cache_hit` counts a shared RPN hit, including when the graph
check subsequently rejects the candidate. A parent prefix checkpoint can also
give zero checked steps; it leaves both hit flags false.

Run `scheduled.py EDITED_MM EDITED_SHA minimp-syllsimp 32 --prime-from BASE_MM BASE_SHA`
using the verified normal artifacts from the forward-reference workload.
Omit `--prime-from` for the control. With 32 distinct candidates submitted
three times, both runs delivered 96 identical verdicts and diagnostics with
64 queue-local hits. Priming added 7 shared RPN hits and reduced executed RPN
steps from 40,472 to 19,853. Priming and snapshot setup are outside the
reported queue throughput.

### Diagnosing a proposed dependency cycle

For a `dependency_cycle` result, `DependencyCycleDiagnostic.path` lists
the emitted assertion labels from the edited theorem, through a newly cited
helper, back to the edited theorem. The first reference into the path is
identified by `rule` and the zero-based normal RPN `offset`. The diagnostic
selects a shortest cycle containing a new edge; ties use emitted label order.
Commit-time rechecking against the latest graph returns the same diagnostic
type as the first argument of the raised `ValueError`.

On the pinned database, admit `ax3` as an extra helper for `con4`. Replace
the target's proof with its mandatory hypotheses in order followed by `ax3`.
Local checking rejects offset 2 and reports
`con4 → ax3 → luklem1 → luk-1 → meredith → con4`.

### Queue latency from submission to first feedback

Run `queue_latency.py EDITED_MM EDITED_SHA minimp-syllsimp` on the same
verified forward-reference artifact used by `scheduled.py`. Add
`--prime-from BASE_MM BASE_SHA` to populate a fresh shared proof cache
from the other snapshot before each timed window. The parent prefix checkpoints
are seeded in both modes. Queue-local verdict caching is disabled.

Each window receives the same 32 distinct candidates in FIFO order. Window 1
waits for each result before submitting the next candidate; window 32 submits
the whole batch before dispatch. The clock starts immediately before each
submission and stops when its local verdict or diagnostic is returned.
The JSON also reports submission-to-dispatch and dispatch-to-return times.
Parsing, prefix setup, optional priming, model generation and release checks
are outside these measurements. Window order alternates across rounds; p50
is the median, and p95 is nearest rank over all deliveries in that window.

Measured on the two-vCPU Xeon Platinum 8259CL host with Python 3.12.13.
Five rounds gave 160 deliveries per row, with identical ordered feedback in
all four configurations.

| In-flight window | Shared proof cache | Submission to feedback p50 / p95 (ms) | Dispatch only p50 / p95 (ms) |
| --- | --- | ---: | ---: |
| 1 | Disabled | 1.25 / 7.38 | 1.24 / 7.38 |
| 32 | Disabled | 28.54 / 62.54 | 1.23 / 7.15 |
| 1 | Primed | 1.35 / 4.14 | 1.35 / 4.13 |
| 32 | Primed | 39.69 / 58.80 | 1.43 / 4.09 |

The primed cache had 35 hits per 160 deliveries. In the primed burst run,
submission-to-dispatch p95 was 58.08 ms on the serial queue. These timings
characterize this candidate order and host; they are not a release threshold.

### Dropping candidates whose queue wait budget expired

`CandidateQueue.submit(..., max_queue_wait_ns=10_000_000)` gives that ticket
10 ms from entry into submission to the start of dispatch. The budget uses a
monotonic clock and includes lock wait. At or beyond the deadline,
`run_next()` consumes that ticket and raises `QueueWaitExpired` before forking
an attempt or consulting either cache. The exception exposes `ticket`,
`parent_revision`, `budget_ns` and `waited_ns`. A caller draining a batch
can record the expiry and continue with the next ticket. Cancellation still
removes a waiting ticket; the parent revision check still runs first.

Expiry is a scheduling outcome with no local proof verdict. An expired
candidate can be submitted again. Omit the budget for unlimited queue wait;
a zero budget expires immediately on dispatch. A check that starts within
budget runs to completion, so this option does not bound total feedback time.

On the edited `minimp-syllsimp` snapshot above, seed the parent checkpoints
and submit the 32 distinct `workload` edits in order, with a 10 ms budget on
each ticket, a 32-ticket window and both verdict caches disabled. In three
local runs, five tickets started and 27 expired each time. Resubmitting the
expired patches without a deadline reproduced all 32 control verdicts and
diagnostics. These counts depend on dispatch timing.

### Bounding RPN work after dispatch

Set `max_checked_steps` on `CandidateQueue.submit` to cap the number of RPN
steps actually checked for that ticket. The queue wait budget is independent.
Prefix reuse and valid cache hits cost zero RPN steps. A check can return a
valid diagnostic or completed verdict on its last allowed step. If more
steps are required, dispatch raises
`CandidateStepLimit` with `ticket`, `parent_revision`, `checked_steps` and
the zero-based `next_offset`. By default the child is rolled back; retry by resubmitting.
The limit counts steps, so the time spent in an individual substitution,
hashing, or dependency graph check can vary.

For a retained attempt, `attempt.check(max_checked_steps=n)` raises
`ProofStepLimit` on exhaustion. With prefix reuse enabled the next call on
that attempt continues at its checkpoint; edits before that position
invalidate it. A partial check cannot be committed or fill a verdict cache.

On the 32 distinct `minimp-syllsimp` candidates from the edited snapshot,
with parent checkpoints seeded and both verdict caches disabled, 256 steps
per ticket completed four checks and stopped 28. The initial pass executed
7,530 steps including partial checks (40,472 with no cap). Resubmitting the
28 stopped patches without a cap recovered all control verdicts and diagnostics.

### Limiting submissions across a candidate search

For a search using one queue, set `CandidateQueue(..., max_submissions=N)`
to allow up to N successful submissions across its lifetime. Each issued
ticket counts once, including duplicates, cancellations, expired tickets
and retries. An invalid submission or a temporarily full queue uses no
ticket. The default is unlimited, and zero closes admission immediately.

Once all N tickets have been issued, the next valid submission raises
`CandidateSubmissionLimit`. The caller can still drain or cancel waiting
tickets. With capacity left in the budget, `max_pending` continues to
limit how many tickets can wait at the same time.

### Recovering candidates after a step limit

Run `budget_recovery.py EDITED_MM EDITED_SHA minimp-syllsimp --budget 256 --rounds 6`
on the verified forward-reference artifact. All three modes start from the
same seeded parent checkpoints and check the same 32 edits through the
Attempt API. After the first limit, restart recreates the edited child and
resume retains it. Both finish the candidate immediately with an unlimited
second check. The batch timer includes forks, patching, checks, recovery
and rollback. Loading the snapshot, seeding the parent, queue waiting and
final verification are outside the timer. The script rotates mode order and
compares each candidate's verdict and full diagnostic with the control.

| Mode | Candidates reaching limit | Initial RPN steps | Recovery RPN steps | Median batch time (ms) |
| --- | ---: | ---: | ---: | ---: |
| Unlimited | 0 | 40,472 | 0 | 111.7 |
| Restart | 28 | 7,530 | 40,110 | 132.7 |
| Resume | 28 | 7,530 | 32,942 | 110.9 |

On this run, restarting repeated 7,168 steps (28 × 256). Resuming executed
exactly the control's total work and reproduced its diagnostics in all six
rounds. The timings describe serial recovery with one live child at a time.

### Memory while candidates wait at retained checkpoints

Run `retained_memory.py EDITED_MM EDITED_SHA minimp-syllsimp --window W --metric M`
in a fresh process for each cell. Use windows 1, 8 and 32 and metrics
`traced` (current traced Python allocations) and `pss` (Linux process PSS).
The baseline follows parent checkpoint setup. Each exhausted child is held
until the window fills or the input ends. Immediately before each drain the
script samples memory, then resumes the suspended children in reverse order
and restores input order for feedback comparison. Sampling excludes transient
peaks inside a check. In addition to checkpoints the samples include edited
proofs, stored feedback and benchmark bookkeeping.

| Window | Maximum children held | Largest sampled traced increase (KiB) | Largest sampled PSS increase (KiB) |
| ---: | ---: | ---: | ---: |
| 1 | 1 | 381 | 16 |
| 8 | 8 | 656 | 20 |
| 32 | 28 | 1,492 | 592 |

These are single runs per cell with 256 steps per initial check. All six
runs reproduced the unlimited control's 32 ordered verdicts and diagnostics
and its 40,472 checked steps. PSS measures resident pages and can reuse pages
already allocated during setup. The traced and PSS readings come from separate
processes. This experiment retains direct attempts in one process and measures
the memory cost of that scheduling choice.

### Resuming queued candidates by ticket

Set `CandidateQueue(..., max_suspended=N)` to retain up to N exhausted
children from a parent with prefix reuse enabled. The default is zero.
When `run_next()` raises `CandidateStepLimit`, its `resumable` flag tells
the caller whether the queue retained this ticket. A full suspension window
leaves earlier checkpoints intact and rolls back the newly exhausted child.

Call `queue.resume(ticket, max_checked_steps=n)` to check that child
immediately under a fresh RPN step budget. Omit the budget to finish it.
Resume keeps the ticket and its submission charge, validates the parent
revision and uses the same cache and dependency checks as dispatch.
Each result reports steps for that call. Pending tickets keep their FIFO
order. Use `cancel(ticket)` to release a suspended child, including after
its parent becomes stale. Resuming an unknown or consumed ticket on a
current queue raises `KeyError`.

On the pinned 32-edit trace, a 256-step budget and 28 suspension slots held
all 28 exhausted candidates. Resuming in reverse ticket order recovered
all control verdicts and diagnostics in 40,472 total steps, using exactly
32 submissions and no verdict cache.

### Shared-cache lookup during repeated resumes

Run `resume_hash.py EDITED_MM EDITED_SHA minimp-syllsimp` with the verified
artifact above. To compare versions, set `PYTHONPATH` to each checkout's
`src` directory. Each batch starts a fresh shared cache and checks all 32
distinct edits with a 64-step budget per call. Each exhausted ticket resumes
immediately. The timer includes submission, cache lookup, checking and
recovery. Each batch must match the unlimited control's ordered verdicts,
diagnostics and executed step count.

In two pairs of fresh processes (control first, then candidate first), the
five-batch medians after one warmup were 484.4 and 472.9 ms for the control
at `d8917e8`, and 96.1 and 94.5 ms with a lazily retained proof hash.
All runs executed 40,472 RPN steps with 620 resumes per batch. The comparison
measures repeated budgeted checking with a shared cache on this workload.

### Proof Lab Task 06 windowed handoff

Run `task06_handoff.py LOCKED_LAB_MM KNIFE NEW_DIRECTORY` with the normal
monolith from Proof Lab revision `4033108` (SHA-256
`c9b13c9a44c1b15219d3f79cccd949906652960363d72d0a420d69dd7b211756`).
For each target the script alternates deleting the last rule and replacing
it with the admitted helper `pm3.2i0`. One resident checker per target
seeds prefix checkpoints. Eleven feedback messages per checker include one
initial response and ten warm responses. The measured interval starts before
writing the request and ends after reading its JSON result. Initial response
includes outstanding process setup. The final integration receives both
selected patches in reverse order and verifies one artifact.

| Target | Full / window packet bytes | Full / patch reply bytes | Steps for deletion / replacement | Warm median (ms) |
| --- | ---: | ---: | ---: | ---: |
| dc_parity_table | 329684 / 19126 | 310986 / 371 | 62 / 63 | 5.11 |
| dc_payer_bijection_table | 327784 / 24824 | 303397 / 380 | 22 / 23 | 5.25 |

Sizes use compact sorted JSON. The packet retains the complete target
statement, including the large table conclusion. The local run's first
feedback took 525 and 520 ms respectively. This is a scripted suffix-edit
experiment. The regression policies preserve the locked control's axioms and
six exported frames; formal policy approval remains with Proof Lab.

Add `--position middle` to select the occurrence of `pm3.2i` nearest the
zero-based midpoint of each pinned proof (earliest wins ties). The default
retains the suffix workload. Both modes compare the resident verdict and
complete first diagnostic against a fresh check without prefix reuse. Each
deleted candidate also runs through mmverify and knife as a separate full
monolith; both must reject and name the target. The report splits warm times
by outcome, and counts unchanged prefix replay separately from instructions
executed from the edit through the diagnostic (inclusive).

In the middle trace the edits occur at offsets 27,577 and 26,900. Deletion
first fails a floating type check at offsets 28,652 and 28,429. An accepted
replacement rechecks 27,263 and 26,647 instructions through completion. Reply
sizes match the suffix run on this fixture. The two worker processes run in
sequence; the experiment measures edit locality within each proof.

### Task 06 projected release verifier budgets

On Linux, generate the two recovered normal artifacts and their compressed
counterparts using Proof Lab's cycle replay with the projected emitter and
`--projected --compressed --save-artifacts`. Set `RUN` to its output
directory and `RECEIPTS` to the archived `project030-cycle/projected`
directory in the Lab checkout. Run the following in the ProofScaffold checkout:

```sh
.venv/bin/python benchmarks/project030/task06_verifier_budget.py "$RUN" "$RECEIPTS" "$KNIFE" > verifier-budget.json
```

The benchmark checks each input against the archived release and cold-rebuild
digests, then uses the existing Project 030 per-verifier budget and negative
control. Five serial rounds alternate forward and reverse job order. Each
invocation starts a new verifier process on the local copies. The OS file
cache is left populated. A failed budget or negative control produces a
nonzero exit status; the report retains individual runs.
