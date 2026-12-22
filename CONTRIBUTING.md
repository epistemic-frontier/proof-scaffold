# Contributing

## Quickstart (one command)

From a clean environment:

```bash
uv pip install -e .[dev]
python -m skfd.cli smoke
```

## Run the full test suite

```bash
pytest -q
ruff check .
mypy
```

## Review rules

Start with [Reference 018](references/018-deterministic-review.en.md)
([中文](references/018-deterministic-review.zh.md)) and
[Project 033](projects/033-deterministic-review.en.md)
([中文](projects/033-deterministic-review.zh.md)).
Before changing review behavior, include the following in the proposal or PR.

| Item | What to record |
| --- | --- |
| Claim | Stable ID, intended reader, exact predicate, applicable dialect and scope. Give the observation and the decision left to the author. |
| Evidence | Minimal queries, primary and related locations, and the outcome when a fact is unavailable. |
| Controls | One match, a near miss, a missing-evidence case and the expected output. For inherited rules include provider, merge key, conflict and local exclusion. |
| Compatibility | Previous behavior, expected differences, migration or withdrawal and cost on relevant inputs. Explain any change to the fixed report. |

Run the [review checks](benchmarks/project033/README.md) and the ordinary
project checks. Keep generated proof files in temporary directories. A review
finding alone cannot authorize changing a theorem, approving an axiom or
marking a proof verified.

## Dev mode vs. user mode

**Dev mode (multi-repo / local path deps)**
- Repos live side-by-side; dependencies are pulled via local path (`uv` sources).
- You may need to set `PYTHONPATH` so sibling packages can be imported.
- Use the dev-only helper:
  ```bash
  scripts/verify.sh <project-name>
  ```
  This script wires `PYTHONPATH` for sibling repos and runs `skfd verify`.

**User mode (installed via pyproject)**
- Dependencies are installed packages; no `PYTHONPATH` needed.
- Run verification directly:
  ```bash
  python -m skfd.cli verify <project-name>
  ```

## Repository conventions (M0.2)

- `src/skfd/` is the installable package.
- `src/skfd/linker/` hosts the linker implementation (bootstrap level).
  Only minimal public API is intended to be imported by external code.
- `examples/` are runnable scripts showing how to build IR and call the linker.
- `tests/golden/` and `tests/adversarial/` are reserved for future-proof test
  growth (determinism + failure mode regression).
- runtime artifacts (if written) must go under `build/`.
