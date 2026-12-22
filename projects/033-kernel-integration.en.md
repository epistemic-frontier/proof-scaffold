# Project 033 · R26 kernel integration, selection and rollback

[中文](033-kernel-integration.zh.md) · [Semantic contract 019](../references/019-semantic-kernel.en.md) · [Roadmap](033-semantic-kernel.en.md) · [R25](033-proof-operations.en.md) · [Reproduction](../benchmarks/project033/README.md#r26-installation-and-dispatch)

2026-12-23 · v0.3.x stage six · base `f06a1152369c1504168d00fd64fdb20c09050140`.

**Use native wheels by default for the next 0.3.x release.** Ship three
platform wheels and one portable wheel under the same project and version.
The installer chooses a file. At runtime, a request needs a specific set of
capabilities. Some requests still require Python on all platforms.

## 1. Installation and diagnosis

```sh
python -m pip install proof-scaffold
skfd lint --review --json --show-backend set.mm
skfd lint --review-backend python --json set.mm
```

The second command explains the decision on stderr and preserves JSON on
stdout. The third runs the reference implementation in the same installation.
The [release workflow](../RELEASE.md) requires eight files.

| Builder | `proof-scaffold` | `proof-scaffold-native` |
| --- | --- | --- |
| Ubuntu, Python sources | `py3-none-any` and sdist | — |
| Linux x86-64, glibc 2.17+ | `cp311-abi3` | Same tags |
| macOS 11+, Apple Silicon | `cp311-abi3` | Same tags |
| Windows x64 | `cp311-abi3` | Same tags |

Use Maturin with cargo-zigbuild on Linux and native Apple and MSVC
toolchains on their own builders. Target standard GIL-enabled CPython
3.11–3.15. All four core wheels share metadata, dependencies and Python
sources. Each platform wheel adds the tested extension and its SBOM, writes
a platform `WHEEL` and hashes the new `RECORD` entries. The combined gate
reconstructs the expected members from the two inputs and compares their
contents. A missing supported build blocks publication.

Keep the exact `[native]` pin for direct users of `proof_scaffold_native`.
This can install two copies. The core owns and prefers the one inside
`skfd`. Removing the companion leaves it intact. Publish the companion,
then the platform core wheels, then the portable wheel and source archive.
The published v0.3.0 artifacts remain unchanged.

## 2. Semantic boundaries within one extension

The [selector](../src/skfd/kernel.py) caches the first probe per process.
Restart after an upgrade or a downgrade. `kernel_info()` reports protocol 1,
semantics 1, build version and features. Validate exact versions, the list
and its advertised callables. An unavailable requirement selects Python for
the whole request or fails in strict mode. A matching legacy 0.3.0 companion
without a handshake exposes only its three original capabilities. Import
failures, execution errors, diagnostics and proof rejection never cause a
second analysis.

| Capabilities | Consumers and limits |
| --- | --- |
| `packed` | Closed seed edits keep the fast path. Ordinary requests with holes or budgets retain their Python policy |
| `review`, `resident`, `review-input` | Path, resident and frozen input review. The bundled CLI default covers one standalone file with default rules, JSON and optional targets |
| `frontend`, `units`, `link`, `replay` | Explicit research adapters can use the same extension through replay. Python still coordinates normal builds and linking |
| `calls`, `edits` | `using_kernel()` negotiates both together. Contexts nest. New attempts and their forks keep the implementation after the context exits |

Plain lint remains static. A companion-only installation can select the new
review path with `--review-backend auto`. Strict `native` reports `SK001`
when the profile is unavailable. Python handles text, multiple files,
projects, dependencies, rule selection and persistent caches. For eligible
input Python reads the file and freezes its text. Rust checks for an active
`$[` outside comments before analysis. A request with includes returns to
the resolver at this point. Rust never reopens a classified file.

Three independent Linux workers used `--installed` with shared sealed
read-only mappings and private check stacks. The coordinator retained
revision, commit and verification authority. Three stale replies and a
competing stale attempt were rejected. Both installations reproduced R25
accepted bytes with SHA-256
`9bb56605b450e447d42cd02b1a5d9e1c16079030e29dd3545bc1db7a2db63754`.
Review equivalence alone cannot authorize acceptance.

## 3. Commands and resident state

Linux x86-64, CPython 3.12.16, installed platform wheel. Each command
ran three times in pairs, starting with native, Python and native
respectively. Report median wall seconds and maximum per-process peak RSS.
The timer includes launch, selection, reading, analysis, serialization,
capture and exit. Check return status and identical output bytes at the
same path outside the timer. Normalize only the absolute entry path across
runs to check the frozen R3 and target hashes.

| Input | Findings | Python s | Default s | Speedup | Python MiB | Default MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `set.mm` | 975 | 16.774 | 1.806 | 9.29× | 217.0 | 163.7 |
| Two targets | 51,429 | 21.984 | 2.603 | 8.45× | 320.9 | 237.9 |
| #5436 before | 934 | 17.230 | 1.733 | 9.94× | 212.9 | 160.6 |
| #5436 after | 933 | 18.076 | 1.963 | 9.21× | 212.9 | 160.6 |

Targets were `f1resrcmplf1d` and `idi`. These are standalone reviews.
Repositories with package rules require separate measurements.

For #5436 run two fresh processes. One recomputes each request and the
other reuses the previous snapshot. Each starts from the same seed and
performs sixteen edit/undo pairs. The parent changes the bytes and fixes
the timestamp outside the timer. The child rereads the file and generates
the complete report on each request.

| Mode | Seed s | First edit s | First undo s | Median of remaining 30 s | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full | 1.555 | 1.017 | 1.155 | 1.211 | 165.0 |
| Resident | 1.254 | 0.235 | 0.316 | 0.258 | 169.7 |

All 66 reports matched. The later median fell to about 21% of full time
for about 4.7 MiB more peak RSS. First edit and undo are single
observations. RSS is a cumulative process high-water mark.

## 4. Build cost and compatibility

- One cold build each, with dependencies available and fresh Cargo
  targets and Zig caches. Maturin 1.17.0, ziglang 0.14.1, Rust 1.93.1,
  CPython 3.11.18. The R25 companion took 39.38 s, 344,468 KiB and
  437,427 bytes. R26 took 47.56 s, 344,960 KiB and 613,172 bytes.
  The platform core was 1,147,002 bytes and the universal wheel was
  556,357 bytes. Ordinary wheel installation needs no compilation.
- On Linux CPython 3.11, 3.12, 3.13 and 3.15, test plain installation,
  budgets, holes, includes, legacy extra, companion removal, reinstalling
  the portable wheel and dependency consistency. No local 3.14 interpreter.
- pip and uv selected the expected files for seven tags. The three
  supported targets selected native. Intel Mac, Linux arm64, musl x86-64
  and Windows arm64 selected portable. Foreign resolution used fixtures
  assembled from published 0.3.0 files. macOS and Windows R26 builds and
  execution still require the native CI runners.
- Rehearse 0.3.1 in an isolated copy. Upgrade the published 0.3.0 pair
  normally with an old companion still present. Then install the portable
  core and reject the old version before import. Check legacy capability
  limits, upgrade the extra and return to the published pair. The same
  small CLI output and dependency checks passed at all six points. No
  repository version or release request changed.
- Python regression ran 1,371 tests at 91.53% coverage with two existing
  generic hypothesis warnings. Another seven passed from a temporary copy
  using the available GNU time path. The bundled selection passed 219
  focused tests. The portable wheel passed 204 with 15 native-only skips.
  Differential checks include 103 small inputs. Rust passed 23 default
  and 40 operations tests. Sets overlap. Ruff, mypy, rustfmt, Project 033
  all-feature Clippy and workflow lint passed. Project 030 retains three
  argument-count warnings.

Run the same installation and rollback gates on both remaining native
runners. The next semantic question is how to pass resolved project policy
and ordered include relationships to the same kernel while keeping file
authority and independent proof acceptance intact.
