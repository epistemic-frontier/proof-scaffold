# ProofScaffold

A layered, sanity-checked scaffold for building **modular Metamath** artifacts.

[Citation](CITATION.cff) · [Authorship and provenance](AUTHORSHIP_AND_PROVENANCE.md) · [AI contributions](docs/AI_ATTRIBUTION.md)

ProofScaffold treats **Python as the builder** (compiler/linker) and **Metamath as the verifier** (semantic authority).
It follows a **Transient Monolith** strategy: build modular packages into IR (LIR), then concatenate them into an **ephemeral `.mm`** file for verification by one or more verifiers (e.g. `metamath-exe`, `mmverify`, `metamath-knife`).

ProofScaffold requires Python 3.11 or newer.

Install: `pip install proof-scaffold`  
Import: `import skfd`  
CLI: `python -m skfd.cli ...` (or `skfd ...` if installed)

> Note: the PyPI distribution name is `proof-scaffold`, while the Python import package is `skfd`.

---

## Review a pull request · development preview

```sh
skfd lint --review-patch pr.diff
skfd lint --review-delta before.mm after.mm --fail-on-new
skfd lint --review-base before.mm after.mm
skfd lint --review-dv reu6f set.mm --json
skfd lint --review-usage set.mm --json
skfd lint --review-base old/set.mm --review-changes old/changes-set.txt new/changes-set.txt new/set.mm
```

For only new issues, supply a unified diff from the base directory or a pair
of snapshots. Add `--patch-head` on a checkout that already contains the diff.
Use `--review-advice` to search for repairs to new usage violations.
The optional `--fail-on-new` gate also fails on skipped checks.

Trace axiom changes through unchanged proofs, compare lemma callers and
hypotheses, and inspect distinct-variable obligations. Check written
`$j usage` claims against decoded proof paths, including definitions, or
compare a change table with both databases. Use `--sarif` for
code scanning or `--json` for the complete evidence. These opt-in checks
leave the default review and verifier unchanged.
[Review guide](docs/pr-review.md) · [中文示例](docs/pr-review.zh.md)

## Pre-submission review in 0.3.0

Run `skfd lint --review .` to check Metamath descriptions, compare literal
theorem frames and inspect proof interfaces and cross-mathbox references.
Use `skfd lint --review-target result . --json` with your local theorem label
to see its dependencies and the direct callers of each local assertion.
Repeat `--review-target` to see what each additional proof uses.
Only ordinary lint errors affect the exit code. The
[review guide](src/skfd/skills/proofscaffold-prove/references/style.md#review-a-metamath-contribution)
explains the evidence, its scope and where human judgment is needed.

Select a built-in with `skfd lint --review-rule RV002 .`. Use the
[shared analysis API](docs/analysis.md) to query the same facts from Python.
Full review also reads [declarative package rules](docs/package-lint.md) from
installed native dependencies. It records disagreements for the consumer.

## Changes in 0.2.1

- Run `skfd proof-cost optimize` or call `proof_optimize` over stdio to search verified ordinary proofs without proposing rules or lemmas. Both use the same bounded search for typed witnesses, matching formulas, ordered premise proofs and shared helpers. The [worked example](src/skfd/skills/proofscaffold-prove/references/optimize.md) includes both calls.
- Each plan pays for helper definitions and calls. The default `uniform` guard checks work, height, premise uses and axiom support, and replays affected callers. Use `proof_extract` for compressed proof bodies.
- The [agent guide](src/skfd/skills/proofscaffold-prove/references/knowledge.md) covers all 25 MCP tools (10 index queries and 15 proof tools). Refresh existing Codex and Claude copies after reviewing local edits, restart the stdio server and run `skfd harness doctor --index PATH`.
- Dependency diagnostics now accept local builds of a pinned public version while still checking explicit local identifiers and proof digests.

## Changes in 0.2.0

- Use the [MCP proof tools](src/skfd/skills/proofscaffold-prove/references/knowledge.md) to trace premise use, compare and check rules, extract lemmas, compile witness studies, audit a handoff or retrieve verified candidates. For the [joint search](projects/032-joint-witness-design.en.md), use `witness_design` with the same obligations as the CLI.
- All 14 new computations require the snapshot from `index_info`. They run in memory over stdio. The ten index queries remain available to both readers. The host controls files, independent verification and worker dispatch.
- Run `skfd harness doctor --index PATH` after installing. It checks all managed pages, reports missing or modified files per host and exits nonzero on a partial or modified copy. Review local edits before running `skfd skill install --force`. Add `--host claude` for Claude.

## Changes in 0.1.0

- Link [native Metamath and Python units](src/skfd/skills/proofscaffold-prove/references/interop.md) in either direction. Install proof sources from PyPI, GitHub, wheels or local files with `skfd install`. Explicit dependencies and `SKFD_PATH` select the build environment.
- Run `skfd lint` for static diagnostics and `skfd format --check` to preview source changes. The [style guide](src/skfd/skills/proofscaffold-prove/references/style.md) covers project directories, explicit widths and the optional Ruff integration.
- Multi-file databases preserve inclusion order, scope, compressed proof sharing and source locations. The driver records selected inputs and exact pin differences beside the monolith.
- Use `skfd index build` for a shared proof and concept index, `skfd serve` for the browser, `skfd mcp` for stdio queries and `skfd harness doctor` for a local preflight.
- Compare proof costs, audit callers and preview reusable lemmas with `skfd proof-cost`. Browse the bundled guides with `skfd skill list`.

## Changes in 0.0.16

- Both mmverify entry points now enforce hypothesis and variable scope consistently. Proofs that cite expired hypotheses or use variables without an active type declaration are rejected.
- The bundled verifier processes included files before resuming the parent line, preserves the parent's line numbers, and accepts comments around an included filename.
- Malformed comments, invalid labels, unknown directives, empty declarations, and labels without a statement now produce explicit verification errors.

## Native installation and resident review in 0.3.1

Starting with 0.3.1, install `proof-scaffold` normally. On standard
CPython 3.11–3.15, compatible platform wheels include the Rust kernel on
Linux x86-64 (glibc 2.17+), macOS 11+ on Apple Silicon and Windows x64.
Installers can select the same version's pure Python wheel on other targets,
including Intel Macs. No Rust build is required.

```sh
python -m pip install proof-scaffold
skfd lint --review --json --show-backend example.mm
```

Standalone JSON reviews use the bundled kernel when eligible. See the
[analysis guide](docs/analysis.md) for selection and fallback. The published
0.3.0 release uses a separate companion. The `[native]` extra remains for
code that imports `proof_scaffold_native` directly. From a source checkout
with Cargo, `uv sync --extra native` builds that companion locally.

For repeated review of one UTF-8 Metamath file, keep a session alive across
edits and pass the labels whose proof dependencies you want to inspect.

```python
import json
from skfd.kernel import negotiate

kernel = negotiate("resident", backend="native").require_native()
session = kernel.Resident()
status, report, timings = session.lint("set.mm", ["idi"])
print(status, json.loads(report)["ok"])
```

The session keeps one previous input and returns JSON bytes with every call.
Use `kernel.lint(path, targets)` for a one-shot request.
Use `skfd lint --review` for includes, package rules and project-wide checks.
See the [analysis guide](docs/analysis.md) for the scope of the native API.

`ProofSession` and `check-stream` automatically use the packed checker for
the first closed, unbudgeted edit against the original proof with prefix reuse.
A session reuses its packed seed across independent candidates. Holes, step
budgets, later revisions of an attempt and edits on a committed base use Python.
Read `attempt.last_check_backend`, or add `--show-backend` to `check-stream`
to see which checker handled a verdict. All local verdicts are provisional.
Full artifact acceptance requires mmverify, metamath-knife and the release audit.

## Changes in 0.0.14

- Generate a self-contained example with `skfd init-proof my_proof.py`, then run `skfd verify my_proof.py`. The generated script derives that two is even, emits a Metamath theorem and verifies it with the bundled mmverify.
- Install the `proofscaffold-prove` skill with `skfd skill install`. For pinned databases, use `TheoremSlice.for_authoring` and `apply_rule` from `skfd.proof` to inspect visible contracts and check individual rule applications. Project 030 supports incremental candidate checks, cold rebuilds and independent release verification.
- For Python 3.10, the last compatible core release is 0.0.13. Check the version pins before upgrading an existing logic project. Both downstream 0.0.8 candidates pin `proof-scaffold==0.1.0`. Earlier pins differ. `metamath-logic==0.0.7` requires `proof-scaffold==0.0.10` and `metamath-prelude==0.0.7` requires `proof-scaffold==0.0.13`. The self-contained starter needs only the core package. [Logic metadata](https://pypi.org/pypi/metamath-logic/0.0.7/json) · [Prelude metadata](https://pypi.org/pypi/metamath-prelude/0.0.7/json)

## Why ProofScaffold

If you are maintaining a growing Metamath codebase, ProofScaffold aims to make it:

- **Modular by construction**: proofs live in explicit Python packages with declared dependencies.
- **Traceable**: symbol interning + origin tracking keep generated artifacts debuggable.
- **Sanity-checked**: the builder can enforce invariants before invoking verifiers.
- **Verifier-agnostic**: run multiple verifiers consistently via a single config (`.skfd`).
- **Deterministic**: canonical builds enable stable caching and reproducible verification.

---

## Unicode authoring, canonical builds

Proofs are authored in **Unicode** (e.g. `¬`, `→`, `∨`, `∧`) for readability.
Internally, the builder **canonicalizes** formulas into a stable ASCII representation for IR, caching, and verifier interop.

Canonicalization is deterministic and whitespace-insensitive: the same formula always maps to the same canonical token stream.

---

## Quickstart

```bash
pip install proof-scaffold
mkdir my-proofs
cd my-proofs
python -m skfd.cli init-pkg my-proofs
python -m skfd.cli doctor check
python -m skfd.cli verify my-proofs
````

This will:

1. Discover package build modules under `src/` (`_build.py` preferred;
   `build.py` supported for compatibility).
2. Topologically sort packages by declared deps.
3. Build each package in memory (LIR).
4. Emit `target/<project-name>_full.mm` (Transient Monolith).
5. Run configured verifiers (if available).

> Tip: `my-proofs` is a **project name** (from `pyproject.toml` → `[project].name`).
> `verify <project-name>` targets that project’s build unit (and its dependency closure).

---

## Read or install the proof-authoring skill

Use the CLI from the same Python environment that will run your proofs. In a build of this branch, `list` and `show` read the bundled guides without installing anything into your project.

```sh
skfd skill list
skfd skill show
skfd skill show proof-cost
skfd skill show extract
skfd skill show knowledge
skfd skill show interop
skfd skill show style
```

To infer which interval coordinates share weights from verified hypotheses, run `skfd proof-cost scope DB`. Try `skfd proof-cost extract DB --infer-scopes --depth 12 --limit 1` for automatic caller discovery or call `witness_scopes` on a pinned index. See the [scope experiment](projects/032-quantifier-scopes.en.md) ([中文](projects/032-quantifier-scopes.zh.md)) for supported formulas, controls and limitations.

Run `skfd proof-cost dual DB` to compile the supported diagonal and affine witnesses, check the resulting study proofs and measure strictly cheaper edits. The [compiler notes](projects/032-dual-witnesses.en.md) ([中文](projects/032-dual-witnesses.zh.md)) describe the two outputs and the same-encoder control.

For finite symmetries inspect `orbits` and `optimal_margins` in the dual report. Use `skfd proof-cost extract DB --orbit-lemmas --depth 12 --limit 5 --budget 400` to mine exchanged estimates and mirrored projection sites. See [invariant dual search](projects/032-reynolds.en.md) ([中文](projects/032-reynolds.zh.md)).

For an inferred witness reconstruction, compare `dual --lift-rules`, `extract --lift-lemmas` and `lift-study` under `skfd proof-cost`. The [equivariant lift experiment](projects/032-equivariant.en.md) ([中文](projects/032-equivariant.zh.md)) separates the full commuting diagram from its compatibility with earlier choices.

For paired maps and joint subsequences, try `skfd proof-cost sync-study DB` and `proof-cost extract` with `--sync-lemmas focused`, `combined` or `factor`. See [the Riemann experiment](projects/032-synchrony.en.md) ([中文](projects/032-synchrony.zh.md)).
For conditional uniqueness rules and finite observations, run `skfd proof-cost rigidity-study DB`. Compare `--rigidity-lemmas guided` and `all` on the same endpoint. See [the rigidity experiment](projects/032-rigidity.en.md) ([中文](projects/032-rigidity.zh.md)).

For six-point bracket products, inspect `bracket_charts` in `skfd proof-cost scope DB` or `witness_scopes`. See the [Pascal experiment](projects/032-brackets.en.md) ([中文](projects/032-brackets.zh.md)) for the chart search and the cost of reversing an equality chain.

For a checked ordinary project with no proposed rules, run `skfd proof-cost optimize DB --prefix PROJECT --endpoint END` or call `proof_optimize` on a pinned MCP snapshot. The [search protocol](src/skfd/skills/proofscaffold-prove/references/optimize.md) covers hidden arguments, actual ordered premises, shared cuts, whole-database replay and the limits of the search.

To choose witness coordinates, equivalent expressions, minimal supports and shared derivations together, run `skfd proof-cost design-study DB --source RULE1 RULE2 --cuts patterns --certificate`. See [joint selection](projects/032-joint-witness-design.en.md) ([中文](projects/032-joint-witness-design.zh.md)).

Inspect a [witness tower](src/skfd/skills/proofscaffold-prove/references/witness.md) with `skfd proof-cost witness examples/witness/ray.json`. Use `--witness` to constrain extraction, ranking, advice or reuse. See [Project 032](projects/032-witness-tower.en.md) ([中文](projects/032-witness-tower.zh.md)) for the A4 and A10 checks.

Run `skfd proof-cost trace DB END` to locate repeated logical calls, then compare alternatives with `--objective multiplicity` or prioritize repeated inputs with `extract --endpoint END --priority multiplicity`. Use [proof costs and reuse](src/skfd/skills/proofscaffold-prove/references/proof-cost.md) to choose between allowed rules and check downstream changes. For repeated reasoning across several proofs, [automatic lemma extraction](src/skfd/skills/proofscaffold-prove/references/extract.md) includes a worked example where protecting one more theorem removes the entire gain.

To make the skill available to your agent, run the installer from the proof project.

```sh
skfd skill install
```

This copies `proofscaffold-prove` and its reference pages into `.agents/skills/`. Invoke it as `$proofscaffold-prove` in Codex. For Claude Code use `skfd skill install --host claude` and invoke `/proofscaffold-prove`. Add `--user` for a personal installation across projects. After upgrading the package, run the installer again. It reports differing local files. Use `--force` to update the bundled pages and preserve unrelated files.

For a task with a pinned database and digest, try this request.

> $proofscaffold-prove Look for a reusable lemma across t1 through t4. Protect control and its dependencies. Preview the savings after charging the definition and calls. Leave the source unchanged.

For worker replies and independent final review, see the [two-target replay and worker protocol](examples/agent_handoff/README.md). Dispatch and integration require the project's metamath-knife executable.

## Coordinate a proof team

Use the [three-author implication example](examples/agent_team/README.md) to replace two lemmas and their caller in parallel. The host can use its own workers or start separate Codex CLI sessions. Each author receives one verified contract. A coordinator checks the replies, retries rejected candidates within a budget and integrates the selected bytes in the task's commit order. The example includes a separate offline replay.

## Example: a tiny proof script

```python
from typing import Any


def prove_modus_tollens(sys: Any) -> Any:
    """
    Modus Tollens: φ → ψ, ¬ψ ⊢ ¬φ
    """
    from skfd.proof import ProofBuilder

    lb = ProofBuilder(sys, "modus_tollens")

    h1 = lb.hyp("h1", "φ → ψ")
    h2 = lb.hyp("h2", "¬ ψ")

    s1 = lb.ref("s1", "( φ → ψ ) -> ( ¬ ψ → ¬ φ )", ref="con3", note="con3")
    s2 = lb.mp("s2", h1, s1, note="MP h1, s1")
    s3 = lb.mp("s3", h2, s2, note="MP h2, s2")

    return lb.build(s3)
```

Verify:

```bash
python -m skfd.cli verify <project-name>
```

For a larger proof that showcases lifting/distribution patterns and origin tracking, see `examples/`.

---

## Concepts and layout

### Terminology

* **Project**: a ProofScaffold workspace root (contains `pyproject.toml` + `src/`).
* **Build unit**: what `skfd verify` targets; named by `pyproject.toml` → `[project].name`.
* **Package (Python)**: the import package under `src/<name>/` (often `<project-name>` with `-` → `_`).
* **Driver**: resolves deps, builds packages, emits transient monolith `.mm`.
* **LIR**: the builder’s intermediate representation emitted by packages.

### Key components

#### 1) Generic Logic Driver (`skfd.driver`)

Manages the build lifecycle of logic packages.

* **Explicit dependencies**: packages declare deps in `_build.py` or the
  backwards-compatible `build.py` (e.g. `metamath-prelude`, `metamath-logic`).
* **No implicit globals**: dependencies are injected by the driver.
* **Primary command**: `python -m skfd.cli verify <project-name>`

#### 2) Builder API (`skfd.builder`)

A fluent Python API for constructing Metamath databases.

* Atomic LIR generation.
* Symbol interning + origin tracking (for debuggability).

#### 3) Engineering standards (`AGENT.md`)

CI-enforced discipline:

* Ruff (lint/format)
* MyPy (strict typing)
* Pytest

See [`AGENT.md`](./AGENT.md) for the contributor protocol.

---

## Verifier configuration (`.skfd`)

ProofScaffold can run multiple verifiers in a single `verify` pass. The active set is controlled by `.skfd`.

### Minimal config (single verifier)

Example: only `metamath-exe` (adapt `command` to your environment)

```toml
active = ["metamath-exe"]

[verifiers.metamath-exe]
command = "metamath"
args = ["target/<project-name>_full.mm"]
```

### Advanced config (multiple verifiers + shims)

Example (mmverify + metamath-knife + metamath-exe + shim):

```toml
active = ["mmverify", "metamath-knife", "metamath-exe"]

[verifiers.metamath-knife]
command = "../metamath-knife/target/release/metamath-knife"
args = ["--verify"]

[verifiers.metamath-exe]
command = "/usr/bin/env"
args = [
  "METAMATH_BIN=../metamath-exe/src/metamath",
  "./.venv/bin/python",
  "./verifier/shims/metamath.py"
]
```

Environment check:

```bash
python -m skfd.cli doctor check
```

---

## Usage

### Dev mode vs. user mode

**User mode (installed via PyPI)**

* Dependencies are installed packages; no `PYTHONPATH` needed.
* `.skfd` can be minimal and extended only if desired.
* Typical usage: `python -m skfd.cli verify <project-name>`.

**Dev mode (multi-repo / local path deps)**

* Repos may live side-by-side; dependencies can be pulled via local path (e.g. `uv` sources).
* You may need `PYTHONPATH` depending on your workspace layout.
* `.skfd` often points to local binaries and shims (multi-verifier runs).

### Initialize a project

**Package mode:** creates `src/` + `pyproject.toml` + `.skfd`

```bash
mkdir my-proofs
cd my-proofs
python -m skfd.cli init-pkg my-proofs
```

**Standalone proof script**

```bash
python -m skfd.cli init-proof my_proof.py
python -m skfd.cli verify my_proof.py
```

Edit `build_proof(mm)` and rerun `verify` to update `target/my_proof_script.mm`.

### Build & verify a project

```bash
python -m skfd.cli verify <project-name>
```

`verify` checks the generated transient monolith. If a package exposes a
larger authoring-facing theorem registry than it emits in `build(ctx)`, validate
that registry in the package's own tests:

```python
from skfd.proof import assert_valid_proof_registry


def test_public_proof_registry() -> None:
    system = System.make(interner=interner, names=names)

    assert_valid_proof_registry(
        system=system,
        constructors=SETMM_TO_HILBERT_LEMMAS,
        axioms=system.compile_axioms(),
        reserved={"wi", "wn", "wa", "mp"},
    )
```

This catches dangling `lb.ref(..., ref="...")` labels, constructor-time proof
errors, self-references, and dependency cycles before verifier invocation.

Packages can also declare their intended proof surface during `build(ctx)`:

```python
def build(ctx: BuildContextV2) -> None:
    ...
    ctx.coverage.declare_registry("hilbert", SETMM_TO_HILBERT_LEMMAS)
    ctx.coverage.require_all_declared_verified()
```

Then run:

```bash
python -m skfd.cli verify --coverage declared <project-name>
```

`--coverage declared` fails if any declared label is missing from the emitted
verification monolith. Packages without coverage declarations keep the existing
behavior and report that coverage is limited to the emitted monolith.

### Share a verified index between the browser and an MCP client

```bash
skfd index build set.mm -o target/set.sqlite
skfd harness doctor --index target/set.sqlite
skfd serve --index target/set.sqlite --port 8000
```

Open [the browser](http://127.0.0.1:8000/). Configure the MCP host to run
`skfd mcp --index /absolute/path/to/target/set.sqlite` over stdio.
Both readers share ten queries and report the snapshot ID. The stdio server also provides fifteen proof tools.
The browser shows actual dependencies and class implications separately.
Inspect all hypotheses and disjoint-variable conditions before using a suggested law.

Pass a trusted project name in place of `set.mm` to build and verify the linked monolith.
`skfd serve <project-name>` still works and builds a temporary index.
See [the query guide](src/skfd/skills/proofscaffold-prove/references/knowledge.md)
for digest checks, boundaries, examples and troubleshooting. The [design note](projects/032-knowledge-index.en.md) and its [Chinese edition](projects/032-knowledge-index.zh.md) explain how the evidence is derived.

---

Run tests:

```bash
pytest
```

If you use `uv`:

```bash
uv run pytest
```

See [`CONTRIBUTING.md`](./CONTRIBUTING.md) for development workflow and contribution guidelines.

---

## Documentation

Start here:

* [Project 031 · Proof engineering and program verification](projects/031-program-verification-boundary.en.md) ([中文](projects/031-program-verification-boundary.zh.md)) — how downstream projects use ProofScaffold and own their application claims.
* [Project 032 · Choosing and refactoring proofs by cost](projects/032-proof-cost.en.md) ([中文](projects/032-proof-cost.zh.md)) — optional rule ranking, reuse proposals and downstream impact checks with `skfd proof-cost`. See [automatic lemma extraction](projects/032-lemma-extraction.en.md) ([中文](projects/032-lemma-extraction.zh.md)) for the checked refactoring workflow.
* [Reference 018 · Evidence and authority in deterministic review](references/018-deterministic-review.en.md) ([中文](references/018-deterministic-review.zh.md)) explains which observations a rule may report. [Project 033](projects/033-deterministic-review.en.md) ([中文](projects/033-deterministic-review.zh.md)) records the R3 prototype, compatibility limits and [regression checks](benchmarks/project033/README.md).
* `projects/009-logic_driver.md` — driver design, IR, and the Transient Monolith strategy.
* `examples/` — minimal and larger proof examples.
* `src/skfd/` — core toolchain implementation.

---

## License

See `LICENSE`.
