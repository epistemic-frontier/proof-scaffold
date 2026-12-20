# Install and link Python and Metamath proof units

Use this when a proof crosses a language or package boundary. Get a trusted source, name its build dependencies explicitly, inspect its exports, then verify the complete linked artifact. Python build modules execute code. An installed package is a source for a build, with no proof verdict yet.

## Select the proof path

```sh
export SKFD_PATH="$PWD/proof-libs"
skfd install pypi:metamath-prelude==0.0.8
skfd install pypi:metamath-logic==0.0.8
skfd install github:metamath/set.mm@4117c0ced28d4395f52d6f28021dbd4e7ee37e20 --entry demo0.mm --name demo-zero
skfd verify demo-zero --level 1
```

For unpublished builds, substitute local wheel paths for the two PyPI arguments. Use a separate path for a different version. On POSIX separate directories with `:`, on Windows with `;`. An install uses `--target DIR`, the first nonempty path, or the project's `.skfd-packages`. A custom target has to appear on the proof path when used later. The build driver prefers workspace units, then searches the path in order, the project default, and finally existing uv or Python dependencies. It does not modify the user's shell or Python installation.

Each invocation installs one proof unit. Use `--entry` to select a build module or a Metamath root in a repository or wheel. Use `--kind mm` for ambiguous trees and `--name` for an explicit unit name. GitHub accepts a tag, branch or commit and records the resolved commit. PyPI requires a wheel and uv or pip. For ordinary Python runtime dependencies prepare a compatible virtual environment separately. Prefer `[tool.skfd] build-dependencies` or repeated `--require UNIT` for the proof graph. With no override the installer uses unmarked distribution dependencies except ProofScaffold. Inspect the resulting names and version requirements. Exact pin differences are advisory, not a complete package resolver.

For a local Metamath file, `skfd install lib/main.mm --name lib` follows active `$[ filename $]` directives recursively. A filename is relative to the containing file, with a package-root fallback. The default boundary is the entry's directory. To use siblings, run `skfd install lib --entry sub/main.mm --name lib`. The installer preserves the reachable relative paths. Comments cannot introduce files. Repeated inclusions expand once in source order. Missing files, cycles, absolute paths, symlink escapes and parent traversal outside the package are errors. The install receipt includes source lines and a reuse flag for each edge.

Review `unit.json` and keep it with the package. `--sha256` pins the payload tree digest printed by a trusted prior installation. A build rechecks the payload. For changed contents install under a fresh name or location. Never use a digest supplied by an untrusted directory as proof of its authenticity.

## Expose an installed database to a project

Install the database as `setmm`, then declare it in the consuming project's `pyproject.toml`.

```toml
[project]
name = "my-proofs"
version = "0.1.0"
dependencies = ["proof-scaffold==0.2.0"]

[tool.skfd]
build-dependencies = ["setmm"]
```

The project's `build(ctx)` now receives `ctx.deps["setmm"]`. The path locates available sources. The explicit list defines the direct proof imports and overrides inference from `project.dependencies`. Include every proof unit used directly. A raw database has no Python distribution requirement. For a standalone file the corresponding option is `--require setmm`. When installing a compiled wheel without the source pyproject.toml, pass the complete proof import list with `skfd install my_unit.whl --require setmm`. Python wheel metadata alone cannot describe a raw Metamath import.

## Round trip with a local set.mm

Build the following example in a separate proof path with no other foundation. Install the database first.

```sh
skfd install set.mm --name setmm --foundation
```

Save this Python unit as `identity.py`.

```python
from skfd.api_v2 import BuildContextV2

def build(ctx: BuildContextV2) -> None:
    base = ctx.deps["setmm"]
    mm = ctx.mm
    label = mm.sym.label("pyid")
    mm.p(label, tc=base["|-"], expr=[base[t] for t in "( ph -> ph )".split()],
         proof=[base["wph"], base["id"]])
    mm.export(label)
```

Save this caller as `check.mm`.

```metamath
roundtrip $p |- ( ph -> ph ) $= wph pyid $.
```

```sh
skfd install identity.py --require setmm
skfd verify check.mm --require setmm --require identity --level 1 --compressed
skfd index build check.mm --require setmm --require identity
skfd harness doctor
```

Read `target/check_full.compressed.units.json` for selected inputs and `target/check_full.compressed.mm.map` for locations. Use `proof_neighbors` on `roundtrip` then `pyid`. Both new statements must remain theorems. Require an independent verifier for release acceptance.

## Scope and failure checks

- Raw units export top-level math symbols and assertion labels. A Python builder exports labels with `mm.export`. Constants appearing in exported statements are part of their visible syntax. Hidden proof labels and local hypotheses remain private.
- Ordinary units get an outer scope. Only one dependency-free foundation can contribute ambient top-level `$f`. Move top-level `$e` and `$d` into explicit blocks before importing a raw foundation. Keep ordered frames and DV restrictions intact.
- A raw consumer uses unqualified imported names when unique. Resolve ambiguity with `unit::symbol` in the input. Only the linked result with relocated standard labels goes to a Metamath verifier.
- A single-file `build_proof(mm, deps)` can use the same imports with `--require`. Existing standalone `build_proof(mm)` and `prove_*` scripts retain their original workflow.
- Flat Python proofs can be compressed during emission. Imported compressed proofs keep their encoded stream, including saved steps, and relocate their header labels. Unused header slots require visibility but do not count as actual proof calls.

## Ship a native Metamath package

Place the entry beside pyproject.toml. List proof inputs in the order used by the project. The following example depends on a separately installed foundation.

```toml
[tool.skfd]
entry = "package.mm"
build-dependencies = ["setmm"]

[tool.skfd.dependency-sha256]
setmm = "0bb0d48597ef21fe52ee35ff4ffe571247a184d84060e8fac7698a76ad417153"
```

The optional digest above pins the installed tree for the set.mm revision in this guide, with the file named set.mm. It covers relative names and content. A raw file checksum is a separate value. Use the digest of a trusted installation. A build with a different payload fails.

For a wheel, ship pyproject.toml, the entry and reachable files under a single package directory with the distribution's name in project.name. The installer removes this directory prefix. Installing a local checkout, a fixed GitHub revision or its wheel then yields identical proof trees. The two example distributions are parallel-postulate and riemann-mapping-theorem. Install setmm first, then each package into the same proof path and run `skfd lint riemann-mapping-theorem` and `skfd verify riemann-mapping-theorem --level 1 --compressed`.
