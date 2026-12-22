# Project 033 · Review controls

[Principles](../../references/018-deterministic-review.en.md) · [Engineering record](../../projects/033-deterministic-review.en.md) · [中文](../../projects/033-deterministic-review.zh.md)

## Required inputs for the small controls

Use the repository and its locked development dependencies. No external
proof corpus, downloaded package or native verifier is needed. Run from
the repository root. The normal pytest suite discovers these tests too.

```sh
uv sync --locked --extra dev
uv run --frozen python -m pytest -q --no-cov \
  tests/feature/test_analysis.py tests/feature/test_lint_review.py \
  tests/feature/test_lint_packages.py tests/feature/test_interop.py \
  tests/feature/test_style.py tests/golden/test_project033_review.py
PYTHONHASHSEED=7 uv run --frozen python -m pytest -q --no-cov tests/golden/test_project033_review.py
PYTHONHASHSEED=37 uv run --frozen python -m pytest -q --no-cov tests/golden/test_project033_review.py
```

| Control | Evidence to inspect |
| --- | --- |
| [Valid input and fixed report](../../tests/golden/test_project033_review.py) | The bundled verifier accepts three proofs. RV001–RV008 each appear once. The goal reaches six of seven assertions. `step` has one caller and two invocations. `spare` is present in the table and never called. |
| [Review boundaries](../../tests/feature/test_lint_review.py) | A proof with the wrong conclusion gets zero findings and fails verification. An out-of-range slot prevents RV005, RV006 and RV008 from reporting a partial graph. A second caller removes RV005. |
| [Query contract](../../tests/feature/test_analysis.py) | Compare slot choice and disjoint pairs with linker results. Cross-check direct edges against a verified index. A comment-only rule must survive a decoder that raises on use. |
| [Policy](../../tests/feature/test_lint_packages.py) | Reverse import order in a diamond, contradict one incoming pin, combine opposite preferences with an independent API warning, exclude one participant and reject executable fields. |

The [fixed JSON](../../tests/golden/project033-review.json) comes from the R2
CLI with `lint --review-target backup review.mm --json`. Only the exact quoted
absolute entry path becomes `"review.mm"`. The test renders the readable fixture
with the CLI's JSON spacing and compares the complete line, including ordering.
The two R2 and two R3 runs agreed before normalization in the same directory.
Review changes against the old expectation. Explain changed evidence before
updating it. Never regenerate the expected result as part of a passing test.

## Historical R2 to R3 comparison · 22 December 2026

The source checkpoints were local prototypes. The release version remained
0.2.1. The following SHA-256 values identify the particular wheels used.

| Source | Wheel | SHA-256 |
| --- | --- | --- |
| `05375da3` | `0.2.1+review.2` | `66169bab68bcc792a793a31461fdc95605eeb80e0b6defe55f07f0766fba93ca` |
| `4bfdb451` | `0.2.1+review.3` | `774db2cedd9d9752312ebc380e3d02438892636c33b6e5bfb34be5fb1131dc88` |

Six paired invocations produced byte-identical JSON at identical paths. These
are observations on the specified inputs. The corpus participated in design,
so these measurements cannot estimate a false-positive rate.

| Input | Local proofs | Observations shared by R2 and R3 |
| --- | ---: | --- |
| Tree proofs, earlier foundation, four targets | 251 | 14 cross-mathbox pairs and 15 assertions outside the union |
| Same extension, later foundation, four targets | 251 | 2 pairs and 15 outside |
| Later foundation, five targets | 251 | 2 pairs and 10 outside |
| Four entries across 256 source files | 2,302 | 252 findings |
| set.mm before #5436 | 47,673 | RV004 × 924, RV005 × 9, RV007 × 1 |
| set.mm after #5436 | 47,673 | RV004 × 924, RV005 × 8, RV007 × 1 |

The first four rows are historical comparisons on external workspaces. They
are outside the repository test suite. For the two public inputs below, the
only dropped RV005 concerned `f1resrcmplf1dlem`. One timed process per version
on Linux with CPython 3.12.16, using GNU time, gave 16.91 s / 164264 KiB and
24.28 s / 307320 KiB before the change, 17.59 s / 164240 KiB and
28.83 s / 307300 KiB after it, in R2 then R3 order. CPU load was not isolated.
Retain the increased cost as an open issue. These are neither a speed target
nor an acceptance threshold.

## Optional whole-database replay

Use an unmodified copy of either linked file. The script reads the input and
compares the full report digest after replacing the quoted input path with
`"set.mm"`. Use a standalone input without a project descriptor or imports.
No network access is needed once the input is available.

Pinned inputs for set.mm #5436 · [Before](https://github.com/metamath/set.mm/blob/9eb2c7bd3bb273eb4754006881948d4621492258/set.mm) · [After](https://github.com/metamath/set.mm/blob/83661b14b4e482bc243976aa5aa08a19313bbd9d/set.mm)

```sh
uv run --frozen python - /path/to/set.mm <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

# SHA-256 of input bytes mapped to SHA-256 of normalized stdout on Linux.
expected = {
    # Before
    "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668":
        "d588e82ffdfb19d1f6c89da668304cffc6ecc484a49452d09bf0191e578c33da",
    # After
    "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002":
        "15911fb535baa2df7f906340c1181665e7b715801a42f93c3b8553397e817693",
}
entry = Path(sys.argv[1]).resolve()
digest = sha256(entry.read_bytes()).hexdigest()
if digest not in expected:
    raise SystemExit("Unknown input digest")
out = subprocess.check_output(
    [sys.executable, "-m", "skfd.cli", "lint", "--review", "--json", str(entry)]
)
normalized = out.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
if sha256(normalized).hexdigest() != expected[digest]:
    raise SystemExit("Unexpected review output")
print("Matched", digest)
PY
```

This checks the review output only. [Project 030](../../projects/030-incremental-proof-checking.en.md)
defines the separate procedures for proof acceptance.
