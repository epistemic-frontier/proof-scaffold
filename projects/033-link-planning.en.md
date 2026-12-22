# Project 033 · R24 link planning, relocation and MM emission

[中文](033-link-planning.zh.md) · [Contract 019](../references/019-semantic-kernel.en.md) · [Six phases](033-semantic-kernel.en.md) · [R23](033-unit-ir.en.md) · [Reproduction](../benchmarks/project033/README.md#r24-link-planning-and-emission)

2026-12-23 · v0.3.x phase four · Base `166b77eef7354d8fc3bda5ce9780250ee5233105`.

**Decision.** Order units by written references. Resolve executed calls only once the final scope supplies the mandatory hypotheses. Using these two relations for planning and browsing respectively removes both false rejections and silent false dependencies.

The Python production path includes the corrections. Two batch entry points sit behind the private Rust `link` feature. The released extension, default CLI backend, package loading policy and independent acceptance protocol retain their existing roles. These experiments measure full links. The cost of an incremental link remains open.

## 1. Why order matters

Keep symbol allocation fixed. Foundation F declares `$c T $. $v x $. fx $f T x $. ax $a T x $.`. Unit U proves `goal $p T x $= … $.`. Given U before F, the earlier low-level API extracted preliminary contracts to build the graph and missed the mandatory `fx` slot.

| Proof in U | Interpretation | Outcome |
| --- | --- | --- |
| `( ax ) AB` | A selects fx and B selects ax | Both orders pass. Reversed input previously failed |
| `( ) A` | Even an empty table inherits fx | Both orders pass |
| `( ax ) A` | A selects only fx. The table requires ax to be visible | No browser edge to ax. The old graph could report a false call |
| `( ax spare ) AB` | A third unit D exports unused spare | D precedes U. Only ax appears in the graph |
| `( ax ax ) AC` | C selects the second ax slot | Preserve table order and duplicates, deduplicate graph edges |
| `( ax ) AC` | No third slot exists | Reject both orders |

The [Python linker](../src/skfd/linker/api.py) and [theorem browser](../src/skfd/web/theorem_browser.py) share `prepare`. Keep the stage identifiers and run 1 → 4 → 2 → 3. Check symbols and access, then take every ordinary label or compressed table entry as a visibility requirement. Put the foundation first. Extract contracts and project disjointness once in final order before scope planning and emission. Use first appearance and ready batches to break ties. A fixed request gives a repeatable order. Permuting unrelated units may change bytes.

- The definition owns a label. Strict mode rejects a different unit claiming it with `E_FOREIGN_LABEL_EXPORT`. Compatibility mode orders the actual definition before its use. Reject duplicate units, multiple foundations, leaked ordinary hypotheses and inaccessible labels. An ordinary proof label required by a foundation produces `E_FOUNDATION_DEPENDENCY`.
- With one fixed foundation, exhaust all 12 possible directed edges between four ordinary units using unused slots only. Across 4,096 graphs, all 543 acyclic orders and call sets matched. The other 3,553 complete cycle diagnostics matched as well.
- Unused slots can complete a cycle. Report `E_DEPENDENCY_CYCLE` with its closed path and first unit origin before resolving slots. Rust uses an explicit stack. Tests cover a 25,000-unit chain and cycle.
- Record assertion lines during emission. Origin zero is valid. A negative origin is absent. Multiline comments containing apparent statements cannot hijack browser locations. Relocated labels `same` and `same0` point to their own assertions. Python docstrings still use the original local name and origin.

## 2. Execution and representation

The [batch adapter](../benchmarks/project033/mm_frontend/link.py) supplies two inputs.

1. Resolved `MMBuilderV2.finish()` or `read_unit` batches pass Python level-1 access checks. Rust orders units, replays R23 scope, assigns names, decodes and emits. Access diagnostics compare propagation through a shared policy. `ProofUnitIR` lacks direct import declarations, so this check covers ownership and exports inside the supplied closure only.
2. Python freezes authorized files for one self-contained native entry and its include closure. Rust consumes R22 events directly. Match the normalized `read_unit` output. Native comments remain front-end information. Explicit LIR comments survive emission. Relinking generally changes the original bytes.

The [kernel](../benchmarks/project033/native/src/unit/link.rs) reserves names for all symbols in allocation order, even unused entries. Emit `$c/$v` together and wrap each ordinary body separately. A vocabulary-only consumer can precede the provider, while the declaration still has a lexical lifetime inside its own unit. A resolved nonstandard foundation may carry ambient top-level `$d` under F11 of reference 010. The standard prelude and native foundation import keep their distinct restrictions.

Both modes preserve existing compressed tables and code. In compressed mode only ordinary proofs need encoding. Use mandatory slots in declaration order, iteratively merge identical subproofs and emit `Z` and recalls for reused non-leaf nodes. Original symbol keys break frequency ties. Browser edges are sorted, unique, executed assertion IDs. R25 review still needs multiplicities and first-call order.

Each call returns a contiguous little-endian `SKFDLK24` image. The 36-byte header contains the magic and seven `u32` counts. It precedes the unit permutation, name offsets, 24-byte statement sites, 12-byte theorem edge directories, target IDs, UTF-8 name pool and MM bytes. Sites hold output line, assertion ID, origin, start, end and source line. LIR retains OriginRefs. Native sites use file IDs and half-open byte spans. IDs are local to this request.

## 3. Differential checks and acceptance

The [full audit](../benchmarks/project033/link_bench.py) compares the MM byte strings directly. It separately hashes ordered relocation tables, output lines with relative input paths and source lines, assertion names with line numbers, and each theorem's target set. The native synthetic outer braces correspond to line one of the Python entry. The split case has one entry, eight parts, open scopes across boundaries and a repeated include. Compare locations to Python on the corresponding input.

| Input | Assertions | Theorems | Sites | Unique call edges | MM bytes | Output SHA-256 prefix |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| set.mm | 51,708 | 48,618 | 255,829 | 1,539,708 | 38,243,955 | `f915ae845d62` |
| Before #5436 | 50,681 | 47,673 | 248,868 | 1,508,403 | 37,392,959 | `662a6e4aad59` |
| After #5436 | 50,681 | 47,673 | 248,873 | 1,508,418 | 37,393,461 | `be63c650a25a` |
| Nine files | 51,708 | 48,618 | 255,829 | 1,539,708 | 38,243,955 | `f915ae845d62` |

All four comparisons matched. Check file digests around `mmverify` and `metamath-knife --verify --split` for all three distinct outputs. The first visited every theorem and the second reported zero diagnostics. The split case reuses the identical verified bytes. These checks establish proof validity on those outputs. Approved axioms and expected exports have their own tests.

The large databases contain compressed proofs only. [Dedicated tests](../tests/feature/test_link_kernel.py) cover six valid representations in 16 input permutations and both modes for 32 comparisons, plus interleaved `$f/$e`, shared subproofs, line wrapping, relocation collisions and invalid slots. The Builder fixture passed the axiom and export audit. Removing the expected export's `$d` failed it. Both verifiers rejected a wrong-type proof that linked successfully.

**External limitation.** On the retained explicit LIR comment beginning with “你好”, Python and Rust agree on bytes and locations. `mmverify` passes. `metamath-knife 0.3.9` exits 101 with a UTF-8 character boundary error during diagnostic handling. Replacing CRLF with LF reproduces the failure. Replacing only that text with ASCII passes with both line endings. Retain the originals and failure status. The two Unicode samples lack dual acceptance. This observation is specific to the fixture and version.

## 4. Cost boundary

First completed serial run on Linux x86-64, CPython 3.12, release build. Run Rust then Python in fresh processes, one observation per path and input. Measure reading plus linking. Peak is process `ru_maxrss` sampled at link return, converted to MiB.

| Input | Python s | Rust s | Python peak MiB | Rust peak MiB |
| --- | ---: | ---: | ---: | ---: |
| set.mm | 20.246 | 2.573 | 575.7 | 208.3 |
| Before #5436 | 18.546 | 1.691 | 563.8 | 206.1 |
| After #5436 | 17.954 | 1.615 | 563.7 | 205.9 |
| Nine files | 20.246 | 2.075 | 575.8 | 207.0 |

For set.mm Python took 6.363 s to read and 13.883 s to link. Rust took 0.580 s for input capture and 1.993 s to return a 52,754,466-byte result. The time ratio was 7.87 and the peak fell 63.8%. Rust includes the edge index and packing. Python builds the browser graph after the sample. Exclude startup, comparisons, disk emission and verification. Cache state, memory pressure and ordering can affect the result. An earlier Python preflight received signal 9 under memory pressure. Removing old temporary build caches allowed the full audit to finish. This comparison cannot predict whole-command, multi-package LIR conversion or incremental edit performance.

The offline replay reproduced all non-metric fields and dual verification of the three distinct artifacts. Its set.mm observation was 19.821 s for Python and 2.070 s for Rust, with peaks of 575.8 and 208.3 MiB. The runs span refinements to ownership checks and nonstandard foundations. Other engineering checks also ran during replay. Treat the second run as a correctness check and keep the timing ratios separate.

## 5. Cross-process sessions

The [three-worker replay](../benchmarks/project033/mm_frontend/link_workers.py) uses `Handoff`, `ProofSession` and `examples/agent_team`. Relinking changes the base from `42c6698f75a1` to `b89bf92d9377`. Verify the new bytes, bind a fresh task and reject all three old responses. Only the candidate proof steps carry over.

The Linux coordinator shares a sealed link image and an R23 image built from the new bytes. Each reader checks task binding, artifact digest and environment hash, opens a private session, checks a candidate locally and rolls back. Collect in reverse order. The coordinator commits in `syl → mpd → diamond` order and rejects a stale competing commit. Existing readers can still read both old mappings after replacement. The final artifact `9bb56605b450` matched a cold rebuild and passed approved axioms, expected exports, dependency restrictions and both verifiers.

Shared data is read-only. Returning PyO3 bytes and publishing still copy data. Each attachment hashes the whole image. Candidate state, workspace revisions and commit authority stay private. This Linux replay establishes no cross-platform result or aggregate memory figure.

**R25.** Preserve separate views of written references, executed operations and actual assertion calls. Share operations between the eight review rules and local checking. Compare multiplicities and order, package configuration, R3 results, open proofs, budgets, invalidation and stale commits. Retain independent acceptance on final bytes.
