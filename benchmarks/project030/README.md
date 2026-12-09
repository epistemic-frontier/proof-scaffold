# Project 030 cold-build control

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

The audit checks complete axiom frames, including syntax axioms. Independent proof verification and expected theorem exports remain separate checks. For this fixed workload the expected full-file digest pins all exports as well as their proofs.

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
