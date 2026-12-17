# Release Policy

ProofScaffold releases are tag-driven. A release is published to PyPI by pushing
a version tag that matches `pyproject.toml`.

## Version Policy

- Use PEP 440 versions in `pyproject.toml`.
- Release tags must be exactly `v<version>`.
  - Example: `pyproject.toml` version `0.0.6` must be tagged `v0.0.6`.
- Do not reuse tags or PyPI versions. If a publish job fails after uploading
  files, bump to the next version before retrying.

## Release Checklist

1. Make sure `main` is clean and up to date.
2. Bump `project.version` in `pyproject.toml`.
3. Update `uv.lock` if the version appears there.
4. Run:

   ```bash
   uv run --frozen ruff check .
   uv run --frozen mypy .
   uv run --frozen python -m pytest
   uv build
   tests/distribution/check-wheel.sh dist/*.whl 3.11 "$METAMATH_KNIFE"
   ```

5. For releases with native support, set the core version, the `native` extra
   pin and the companion version in `benchmarks/project030/native/pyproject.toml`
   together. Run `uv lock`. The release workflow builds a Linux x86-64
   manylinux_2_34 wheel using the CPython 3.11 stable ABI. It tests an offline
   pip install of the extra on 3.11 and 3.15 and publishes the companion first.
   For a first release, register a pending publisher for `proof-scaffold-native`
   on PyPI using the identifiers below.
6. Commit the version bump.
7. Tag and push:

   ```bash
   git tag v0.0.6
   git push origin main
   git push origin v0.0.6
   ```

The `Release` GitHub Actions workflow validates the tag, runs the release gate
on supported Python versions, and builds the wheel from the sdist. Before upload,
the build job installs that wheel into a fresh Python 3.11 environment outside
the checkout. It generates and verifies a standalone theorem with the installed
`skfd init-proof` and `skfd verify` commands. It also exercises the bundled
agent skill, the `skfd.proof.workspace.ProofWorkspace` Python API and the
`python -m skfd.proof.agent_handoff` CLI. The two interfaces must reproduce the
archived proof bytes, and both mmverify and metamath-knife must pass. For the
local check, set `METAMATH_KNIFE` to the path of the native verifier.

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
