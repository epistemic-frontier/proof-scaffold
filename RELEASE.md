# Release policy

The `Release` workflow builds the pure Python distribution and its optional
PyO3 companion together. Standard GIL-enabled CPython 3.11 through 3.15 is
tested. The core remains installable without a Rust toolchain.

| Distribution | Builder | Files |
| --- | --- | --- |
| `proof-scaffold` | Ubuntu, `uv build` | Python wheel built from the sdist, plus the sdist |
| `proof-scaffold-native` | Ubuntu x86-64, Maturin with cargo-zigbuild | `cp311-abi3`, manylinux 2.17 x86-64 |
| `proof-scaffold-native` | macOS arm64, native Apple toolchain | `cp311-abi3`, macOS 11+ arm64 |
| `proof-scaffold-native` | Windows x64, native MSVC | `cp311-abi3`, win_amd64 |

The companion packages the packed checker and resident review in one extension.
Zig is confined to the Linux builder. Intel Macs can use the pure Python core.

## Prepare a release

1. Set the same stable `X.Y.Z` version in the root `pyproject.toml`, the exact
   `native` extra pin, the fallback in `src/skfd/__init__.py` and the Project
   030 native `pyproject.toml` and `Cargo.toml`. Refresh `uv.lock` and the
   companion's `Cargo.lock`. Update the install examples.
2. For automatic publication, put one tag `vX.Y.Z` in `.github/release-version`.
   A merge to `main` that changes this file is an explicit release request.
   Ordinary pushes leave it alone. A manually pushed matching `vX.Y.Z` tag
   is also supported. Choose one trigger per release.
3. Run the local checks from a clean checkout with the pinned native verifier
   available at `METAMATH_KNIFE`.

   ```bash
   uv sync --locked --extra dev
   uv run --frozen ruff check .
   uv run --frozen mypy .
   uv run --frozen python -m pytest
   cargo test --release --locked --manifest-path benchmarks/project033/native/Cargo.toml
   uv run --frozen python tests/distribution/release_check.py --request .github/release-version
   uv build
   tests/distribution/check-wheel.sh dist/*.whl 3.11 "$METAMATH_KNIFE"
   ```

4. Open a PR. The release rehearsal builds and tests all five files on
   release-related PRs. Manual `workflow_dispatch` is also a dry run.
   Neither event tags, publishes or receives the publishing identity.
5. Review CI and the rehearsal before merging. On an automatic release,
   the workflow rebuilds on `main`, waits for CI on that SHA and verifies the
   branch tip before creating a fresh tag. That same run publishes the
   tested artifacts. It does not depend on a second tag-triggered run.

If a build fails before the tag exists and before any upload, include a
`#` comment describing the retry in `.github/release-version` with the fix.
This requests a fresh build on the corrected main commit with the same
unpublished version. For a temporary runner shortage, rerun the queued
job after cancellation without changing the request.

## Distribution checks

The core smoke test installs the wheel outside the checkout, verifies an
example theorem, exercises the bundled guides, `ProofWorkspace` and the
agent handoff CLI, and replays archived bytes with mmverify and Metamath
Knife. Each native builder tests Rust and installs `proof-scaffold[native]`
from the candidate wheels alone on 3.11 and 3.15. Test both proof dispatch
and review after edits, undo, a diagnostic and repair. Check the filename,
ABI, extension, metadata and complete target set before upload.

Only the publish job requests an OIDC token. It publishes the companion
first to avoid a broken core pin. A final job checks the filenames and
SHA-256 digests of both projects on PyPI against the tested artifacts and
records a GitHub release against the existing tag. If confirmation fails,
inspect the published files before retrying. Never overwrite a tag or reuse
a PyPI version after an upload. Retry only the confirmation job if both
projects already match. A partial upload requires a fresh patch version.

## Cross-package verification for 0.1.0

The wheel smoke test installs a multi-file Metamath library, removes the
original input tree and verifies a proof that crosses the Python boundary.
Check the `interop` and `knowledge` guides from the installed wheel as well.

The candidate versions of `metamath-prelude` and `metamath-logic` are
`0.0.8`. Both require `proof-scaffold==0.1.0`. Logic also requires
`metamath-prelude==0.0.8`. Before these wheels exist on PyPI, use a sibling
`../wheelhouse` directory with `uv lock --find-links ../wheelhouse` in each
downstream checkout. Test a fresh offline installation by requesting only
`metamath-logic==0.0.8`, then run `uv pip check` and verify a linked proof.

Publish the native companion and core through the workflow above. Once the
core wheel is available, regenerate Prelude's lock with
`uv lock --upgrade-package proof-scaffold` and run its release checks.
After Prelude is available, regenerate Logic's lock with
`uv lock --upgrade-package proof-scaffold --upgrade-package metamath-prelude`.
Check that neither final downstream lock refers to the local wheelhouse and
that each passes `uv sync --locked --dev` in a clean checkout before tagging.

## One-Time PyPI Trusted Publishing Setup

The release workflow uses PyPI Trusted Publishing, so it does not need a PyPI
API token or GitHub secret. Configure this once on PyPI:

- PyPI projects: `proof-scaffold` and `proof-scaffold-native` (configure each separately)
- Publisher: GitHub Actions
- Owner: `epistemic-frontier`
- Repository: `proof-scaffold`
- Workflow name: `release.yml`
- Environment name: `pypi`

PyPI requires the workflow job to request `id-token: write`; the release
workflow already does this for the publish job only.

## Repository Management Rules

- `main` is the release branch.
- Feature and fix work should land through reviewed PRs unless explicitly
  bypassed for urgent maintenance.
- CI must pass before tagging.
- Build artifacts under `dist/`, `build/`, and `target/` are transient and must
  not be committed.
- Release automation is the only supported PyPI publishing path.

## Recommended GitHub Settings

Configure `main` as a protected release branch:

- require pull requests before merging
- require the `CI` workflow to pass before merging
- require branches to be up to date before merging
- disallow force pushes and branch deletion
- restrict direct pushes to maintainers only

The GitHub CLI needs a valid login with repository administration permission to
apply these settings. Re-authenticate with:

```bash
gh auth login -h github.com
```

Select GitHub.com, HTTPS or SSH according to the local checkout, authenticate in
the browser, and grant `repo` scope when prompted. After that, branch protection
can be applied through the repository settings UI or GitHub's ruleset API.
