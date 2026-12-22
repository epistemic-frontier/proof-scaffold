#!/usr/bin/env bash
# Resolve platform and universal wheels offline, outside the checkout.
set -euo pipefail
wheels=$(realpath "${1:?expected wheel directory}")
version=${2:?expected Python version}
fixture=$(cd "$(dirname "$0")/../../examples/agent_handoff" && pwd)
run=$(mktemp -d)
trap 'rm -rf "$run"' EXIT
cd "$run"
unset PYTHONPATH PYTHONHOME
uv venv --seed --python "$version" env
python=env/bin/python
if [[ -f env/Scripts/python.exe ]]; then python=env/Scripts/python.exe; fi
"$python" -I -m pip install --no-index --only-binary=:all: --find-links "$wheels" proof-scaffold
"$python" -I - "$fixture" <<'PY'
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys

from skfd.kernel import FEATURES, negotiate, using_kernel
from skfd.proof.agent_handoff import Handoff
from skfd.proof.session import Hole, ProofStepLimit

assert find_spec("proof_scaffold_native") is None
assert negotiate(*FEATURES, backend="native").source == "bundled"
session = Handoff.load(Path(sys.argv[1]) / "task.json").workspace.session("mp2")
with using_kernel("native"):
    attempt = session.start_attempt()
attempt.replace_steps(0, len(session.proof_tokens), (Hole("g", 0, None),), revision=0)
try:
    attempt.check(max_checked_steps=0)
except ProofStepLimit:
    pass
else:
    raise AssertionError("Ignored budget")
assert (attempt.check().status, attempt.last_check_backend) == ("open", "native")

db = Path("probe.mm").resolve()
command = [sys.executable, "-I", "-m", "skfd.cli", "lint", "--review", "--json", "--show-backend", str(db)]
source = "$c T $. a $a T $. t $p T $= a $."
Path("defs.mm").write_text(source, encoding="utf-8")
for text, backend in [(source, b"native"), ("$[ defs.mm $]", b"python")]:
    db.write_text(text, encoding="utf-8")
    actual = subprocess.run(command, capture_output=True, check=True)
    reference = subprocess.run([*command, "--review-backend", "python"], capture_output=True, check=True)
    assert b"backend=" + backend in actual.stderr and actual.stdout == reference.stdout, actual.stderr
print("Verified bundled kernel, budgets, default CLI and includes on", sys.version.split()[0])
PY
"$python" -I -m pip install --no-index --only-binary=:all: --find-links "$wheels" 'proof-scaffold[native]'
"$python" -I -m pip check
"$python" -I - "$fixture" <<'PY'
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from skfd.proof.agent_handoff import Handoff
from skfd.proof.session import Hole
from skfd.kernel import negotiate

assert negotiate("packed").source == "bundled"

fixture = Path(sys.argv[1])
assert version("proof-scaffold") == version("proof-scaffold-native")
task = fixture / "task.json"
session = Handoff.load(task).workspace.session("mp2")
attempt = session.start_attempt()
attempt.replace_steps(0, len(session.proof_tokens), (Hole("goal", 0, session.environment.conclusion),), revision=0)
assert (attempt.check().status, attempt.last_check_backend) == ("open", "python")

good = json.loads((fixture / "replay/mp2.json").read_bytes())
bad = dict(good, proof=["unknown", *good["proof"]])
lines = "\n".join(map(json.dumps, [bad, good])) + "\n"
for options, backend in (([], "native"), (["--max-checked-steps", "128"], "python")):
    reply = subprocess.run(
        [sys.executable, "-I", "-m", "skfd.proof.agent_handoff", "check-stream",
         str(task), "mp2", "--show-backend", *options],
        input=lines, text=True, capture_output=True, check=True,
    )
    reject, accept = map(json.loads, reply.stdout.splitlines())
    assert (reject["backend"], reject["status"], reject["diagnostic"]["code"], reject["diagnostic"]["offset"]) == (
        backend, "rejected", "invisible_reference", 0)
    assert (accept["backend"], accept["status"]) == (backend, "accepted_locally")
print("Verified native and budgeted stream dispatch on", sys.version.split()[0])
PY

# Cross-check the installed analysis binding against the installed Python CLI.
"$python" -I - <<'PY'
import json
import subprocess
import sys
from pathlib import Path

from proof_scaffold_native import Resident, lint

db = Path("版本.mm").resolve()
live = Resident()
before = "a $a T $. $c T $. $( A sufficiently long description for block reuse. $) b $p T $= a $."
for source, expected in [(before, 0), ("\n" + before, 0), (before, 0), (before.replace("a $a T $.", ""), 1), (before, 0)]:
    db.write_text(source, encoding="utf-8")
    cmd = subprocess.run(
        [sys.executable, "-I", "-m", "skfd.cli", "lint", "--review-backend", "python", "--review-target", "b", "--json", str(db)],
        capture_output=True,
    )
    assert cmd.returncode == expected, cmd.stderr
    for status, report, stages in [lint(str(db), ["b"]), live.lint(str(db), ["b"])]:
        assert (status, report) == (cmd.returncode, cmd.stdout.replace(b"\r\n", b"\n")), (report, cmd.stdout)
        assert len(stages) == 5 and all(t >= 0 for t in stages)
        assert json.loads(report)["ok"] == (expected == 0)
db.write_text("$[ other.mm $]", encoding="utf-8")
try:
    live.lint(str(db), [])
except ValueError as exc:
    assert "resolver" in str(exc)
else:
    raise AssertionError("Active includes require the Python resolver")
print("Verified installed one-shot and resident review on", sys.version.split()[0])
PY

# Removing a legacy companion cannot unlink the platform wheel's extension.
"$python" -I -m pip uninstall -y proof-scaffold-native
"$python" -I -c 'from skfd.kernel import negotiate; assert negotiate("packed").source == "bundled"'
"$python" -I -m pip install --force-reinstall --no-index --no-deps "$wheels"/proof_scaffold-*-py3-none-any.whl
"$python" -I -m pip check
"$python" -I - <<'PY'
from importlib.util import find_spec
from skfd.kernel import negotiate
assert find_spec("skfd.skfd_rpn_experiment") is None
assert negotiate("packed").reason == "absent"
print("Verified companion removal and rollback to the pure wheel")
PY
