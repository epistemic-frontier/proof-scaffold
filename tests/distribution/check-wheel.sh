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
env/bin/skfd skill show extract > extract.md
env/bin/skfd skill show proof-cost > proof-cost.md
env/bin/skfd skill show interop > interop.md
env/bin/skfd skill show style > style.md
env/bin/skfd skill show knowledge > knowledge.md
env/bin/skfd skill show witness > witness.md
env/bin/skfd skill show coordinator > coordinator.md
env/bin/skfd skill install
env/bin/skfd skill install --host claude
for host in .agents .claude; do
  for topic in extract proof-cost knowledge interop style witness coordinator; do
    cmp "$topic.md" "$host/skills/proofscaffold-prove/references/$topic.md"
  done
done

# Check that installed sources are independent of the original include tree.
mkdir inputs
echo '$c T $. ax $a T $.' > inputs/axioms.mm
echo '$[ axioms.mm $] first $p T $= ax $.' > inputs/main.mm
export SKFD_PATH="$run/units"
env/bin/skfd install inputs/main.mm --name base
mv inputs archived
cat > lift.py <<'PY'
def build(ctx):
    b = ctx.deps["base"]
    out = ctx.mm.sym.label("lift")
    ctx.mm.p(out, tc=b["T"], expr=[], proof=[b["first"]])
    ctx.mm.export(out)
PY
env/bin/skfd lint base
env/bin/skfd lint lift.py --require base
env/bin/skfd format --check base
env/bin/skfd install lift.py --require base
echo 'finish $p T $= lift $.' > goal.mm
env/bin/skfd verify goal.mm --require lift --level 1 --compressed
"$knife" --verify target/goal_full.compressed.mm
env/bin/skfd index build goal.mm --require lift
env/bin/skfd harness doctor
unset SKFD_PATH

# Exercise the example as shipped, first at break-even, then with a net gain.
sed -n '/^```metamath$/,/^```$/ { /^```/!p; }' extract.md > sample.mm
digest=$(sha256sum sample.mm | cut -d ' ' -f1)
grep -Fq "$digest" extract.md
extract=(env/bin/skfd proof-cost extract sample.mm --sha256 "$digest" --only t1 t2 t3 t4 --shrink-bytes)
"${extract[@]}" --protect control t4 > even.json
"${extract[@]}" --protect control --knife "$knife" --output candidate.mm > extraction.json
env/bin/skfd proof-cost diff sample.mm candidate.mm --sha256 "$digest" --guard --protect control > impact.json

# Compare the installed stdio server with the independently checked CLI output.
env/bin/skfd index build sample.mm --sha256 "$digest" -o sample.sqlite > sample.json
"$python" -I - <<'CHECK'
import json
from importlib.metadata import version
import subprocess
from pathlib import Path

snapshot = json.loads(Path("sample.json").read_bytes())["snapshot"]
requests = [
    ("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name":"wheel", "version":"1"}}),
    ("notifications/initialized", {}),
    ("tools/list", {}),
    ("tools/call", {"name":"proof_extract","arguments":{
        "snapshot": snapshot, "only":["t1","t2","t3","t4"], "protect":["control"], "shrink_bytes":True
    }}),
]
lines = []
for i,(method,params) in enumerate(requests):
    request = dict(jsonrpc="2.0",method=method,params=params)
    if i != 1:
        request["id"]=i
    lines.append(json.dumps(request))
out = subprocess.check_output(["env/bin/skfd","mcp","--index","sample.sqlite"],
    input="\n".join(lines)+"\n",text=True,timeout=30)
hello, listing, answer = [json.loads(line)["result"] for line in out.splitlines()]
assert hello["serverInfo"]["version"]==version("proof-scaffold")
assert {"proof_extract","witness_design","proof_team","witness_scopes"} <= {tool["name"] for tool in listing["tools"]}
assert not answer["isError"]
result = answer["structuredContent"]
assert result["snapshot"]==snapshot
assert result["artifact"]["text"].encode()==Path("candidate.mm").read_bytes()
CHECK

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
for page in skill.rglob("*.md"):
    for link in re.findall(r"\]\(([^)]+)\)", page.read_text()):
        if not link.startswith(("http://", "https://", "#")):
            target = (page.parent / link.split("#")[0]).resolve()
            assert target.is_relative_to(skill.resolve()) and target.is_file(), link
guide = (skill / "references/authoring.md").read_text()
example = {"seed": (fixture / task["base"]).read_bytes(), "verified_digest": task["base_sha256"]}
for code in re.findall(r"```python\n(.*?)```", guide, flags=re.S):
    exec(code, example)
assert example["result"].status == "accepted_locally"

even = json.loads(Path("even.json").read_bytes())
assert even["helpers"] == [] and even["before_sha256"] == even["after_sha256"]
result = json.loads(Path("extraction.json").read_bytes())
impact = json.loads(Path("impact.json").read_bytes())
assert result["mmverify"] and result["knife"]
assert len(result["helpers"]) == 1 and result["inlined_equal"] == result["callers"] == 4
assert (result["operations_before"], result["operations_after"]) == (20, 19)
assert result["controlled_savings"] == 1 and result["bytes_saved"] > 0
assert impact["edits"] == ["t1", "t2", "t3", "t4"] and not impact["uniform_risks"]
for key in ("before_sha256", "after_sha256"):
    assert result[key] == impact[key]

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
