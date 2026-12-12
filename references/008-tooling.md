# Tooling & Verification Workflow

This document introduces the **skfd** (ProofScaffold) CLI toolchain and its verification capabilities. The system supports two distinct workflows for validating Metamath proofs: standard **Package Verification** for project builds and **Scatter Proof Verification** for rapid prototyping and debugging.

## 1. Overview: skfd CLI

`skfd` is the command-line interface for the Proof Scaffold, providing tools for project management, building, verification, and diagnostics.

In this repository, the CLI is typically invoked as:

```bash
python -m skfd.cli <subcommand> ...
```

### Key Capabilities
- **Project Management**: Initialize projects, manage dependencies.
- **Building**: Compile high-level Python/DSL proof definitions into Metamath `.mm` files.
- **Verification**: Orchestrate multiple verifiers (Python, C, Rust) to ensure correctness.
- **Diagnostics**: Provide detailed error reporting and source mapping.

## 2. Scenario A: Package Verification (Standard Flow)

This is the primary workflow for maintaining a structured Metamath project. It treats the project as a cohesive "package" with defined dependencies, source roots, and build targets.

### Initialization

Use `init-pkg` to create a new standard package structure:

```bash
$ python -m skfd.cli init-pkg my-logic
Initializing package 'my-logic' at .../src/my-logic...
Creating default config at .../.skfd...
Done.
```

### Structure
A typical package structure looks like this:

```text
my-logic-project/
├── .skfd              # Configuration file
├── pyproject.toml     # Python dependencies
└── src/
    └── logic/
        ├── __init__.py
        └── build.py   # Entry point exporting the System
```

### Configuration (`.skfd`)
The `.skfd` file defines active verifiers and project settings:

```toml
[project]
name = "my-logic"
version = "0.1.0"

[verifiers]
active = ["mmverify", "metamath-c", "knife"]
```

### Workflow
To verify the entire package:

```bash
$ python -m skfd.cli verify my-logic
```

**What happens behind the scenes:**
1. **Discovery**: `skfd` finds the package root and entry points.
2. **Build**: It calls `build(ctx)` for each package in topological order, producing unit IR (LIR).
3. **Link**: The Linker resolves, relocates, and linearizes all units into a monolith.
4. **Emit**: Artifacts are generated in `target/` (`*_full.mm`, `*_full.mm.map`, `*_full.names.json`).
5. **Verify**: All configured verifiers run against the generated `.mm` file.

## 3. Scenario B: Scatter Proof Verification (Ad-hoc/Scripting)

This workflow is ideal for:
- Prototyping a single lemma.
- Debugging a specific proof strategy.
- Learning and teaching (e.g., writing a script to prove `Modus Tollens`).
- Unit testing specific logic without building the whole project.

### Generate and verify a proof

```sh
skfd init-proof my_proof.py
skfd verify my_proof.py
```

The generated script defines `build_proof(mm: MMBuilderV2)`. It derives
`Even S S 0` by applying the two-successor rule to zero and the proof that zero
is even. Edit the declarations and the RPN steps in the generated file, then
rerun the second command. The runner links the unit, writes
`target/my_proof_script.mm` and reports each available configured verifier's
result. A new project uses the bundled mmverify. Verification fails if the
configured verifiers are all unavailable.

Existing scripts that define `prove_*` functions keep the ProofBuilder workflow.
The runner calls those constructors with the project's logic system, lowers
the returned proofs and verifies the linked artifact. Use that entry point when
your project supplies its own theorem catalog.

## 4. Verifier Management

`skfd` is designed to be verifier-agnostic. It acts as a frontend that can dispatch verification tasks to multiple backends.

### Built-in Support
- **mmverify**: A pure Python reference verifier (always available).
- **metamath-c**: The standard C `metamath` executable (requires `metamath` binary).
- **metamath-knife**: The high-performance Rust verifier (requires `metamath-knife` binary).

### CLI Commands

Manage your verifiers via the `verifier` subcommand:

- **List available/active verifiers**:
  ```bash
  $ python -m skfd.cli verifier list
  ```

- **Add a new verifier**:
  ```bash
  $ python -m skfd.cli verifier add knife /path/to/metamath-knife -- --verify
  ```

- **Remove a verifier**:
  ```bash
  $ python -m skfd.cli verifier remove old-verifier
  ```

By enabling multiple verifiers, you ensure your proofs are robust and compatible with the wider Metamath ecosystem.
