#!/usr/bin/env bash
# Run from any directory with uv, the candidate wheel and a native verifier.
set -euo pipefail
if [[ $# != 3 ]]; then
  echo "Usage: $0 WHEEL PYTHON_VERSION KNIFE" >&2
  exit 2
fi
wheel=$(realpath "$1")
knife=$(realpath "$3")
fixture=$(cd "$(dirname "$0")/../../examples/agent_handoff" && pwd)
run=$(mktemp -d)
trap 'rm -rf "$run"' EXIT
cd "$run"
unset PYTHONPATH PYTHONHOME
uv venv --python "$2" env
python="$run/env/bin/python"
uv pip install --python "$python" "$wheel"
uv pip check --python "$python"

env/bin/skfd init-proof first_proof.py
env/bin/skfd verify first_proof.py | tee first-proof.log
env/bin/skfd skill install
env/bin/skfd smoke --no-write
"$python" -I -m skfd.proof.agent_handoff integrate "$fixture/task.json" \
  "$fixture/replay/mp3.json" "$fixture/replay/mp2.json" --knife "$knife" --out final

"$python" -I - "$fixture" <<'PY'
import hashlib
import json
import re
import sys
from pathlib import Path

from skfd.proof.workspace import ProofWorkspace

assert "mmverify  OK  rc=0" in Path("first-proof.log").read_text()
starter = " ".join(Path("target/first_proof_script.mm").read_text().split())
assert "even-two $p |- Even S S 0 $= nat-zero even-zero even-step $." in starter

fixture = Path(sys.argv[1])
task = json.loads((fixture / "task.json").read_bytes())
skill = Path(".agents/skills/proofscaffold-prove")
for ref in re.findall(r"\]\((references/[^)]+)\)", (skill / "SKILL.md").read_text()):
    assert (skill / ref).is_file(), ref
guide = (skill / "references/authoring.md").read_text()
example = {"seed": (fixture / task["base"]).read_bytes(), "verified_digest": task["base_sha256"]}
for code in re.findall(r"```python\n(.*?)```", guide, flags=re.S):
    exec(code, example)
assert example["result"].status == "accepted_locally"

workspace = ProofWorkspace(
    (fixture / task["base"]).read_bytes(),
    verified_sha256=task["base_sha256"],
    helpers={target: set(labels) for target, labels in task["targets"].items()},
)
for target in task["targets"]:
    session = workspace.session(target)
    attempt = session.start_attempt()
    proof = json.loads((fixture / "replay" / f"{target}.json").read_bytes())["proof"]
    revision = attempt.replace_steps(0, len(session.proof_tokens), tuple(proof), revision=0)
    assert attempt.check().status == "accepted_locally"
    attempt.commit(revision=revision)

artifact = Path("final/artifact.mm").read_bytes()
record = json.loads(Path("final/verification.json").read_bytes())
expected = json.loads((fixture / "replay/verification.json").read_bytes())
assert workspace.emit_full() == artifact
assert hashlib.sha256(artifact).hexdigest() == record["artifact_sha256"]
for field in ("artifact_sha256", "cold_rebuild_sha256", "base_sha256", "audit", "committed_edits_sha256"):
    assert record[field] == expected[field], field
assert {k: v["returncode"] for k, v in record["verifiers"].items()} == {"mmverify": 0, "knife": 0}
print("Verified installed Python API and CLI artifact", record["artifact_sha256"])
PY
