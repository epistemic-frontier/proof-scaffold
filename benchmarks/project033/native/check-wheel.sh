#!/usr/bin/env bash
# Project 033 experiment only. Install the exact wheel being checked. Never publish.
set -euo pipefail
mode=${1:?choose zig or host}
out=${2:?choose an output directory}
mkdir -p "$out"
out=$(cd "$out" && pwd)
py=$(command -v python3)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$(dirname "$0")"
case "$mode" in
  zig) flags=(--zig --target x86_64-unknown-linux-gnu --compatibility manylinux_2_17) ;;
  host) flags=() ;;
  *) echo 'choose zig or host' >&2; exit 2 ;;
esac
export CARGO_TARGET_DIR="$work/target"
maturin build --locked --release -i "$py" "${flags[@]}" --out "$work/dist"
wheels=("$work"/dist/skfd_analysis_baseline-*-cp311-abi3-*.whl)
test "${#wheels[@]}" -eq 1
wheel=${wheels[0]}
test -f "$wheel"
if [[ "$mode" == zig && "$wheel" != *manylinux_2_17_x86_64* ]]; then
  echo "Wheel lacks requested manylinux tag" >&2
  exit 1
fi
cd "$work"
unset PYTHONPATH VIRTUAL_ENV
uv venv --offline --python "$py" env
uv pip install --offline --no-index --no-deps --python env/bin/python "$wheel"
env/bin/python -I - <<'PY'
from pathlib import Path
import json
import sys

import skfd_analysis_baseline as kernel

assert Path(kernel.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
db = Path("sample.mm").resolve()
live = kernel.Resident()
old = "a $a T $. $c T $. $( one leading description and a proof for this sample $) b $p T $= a $."
for text, expected in [(old, 0), ("\n" + old, 0), (old, 0), (old.replace("a $a T $.", ""), 1), (old, 0)]:
    db.write_text(text)
    result = live.lint(str(db), ["b"])
    assert result[:2] == kernel.lint(str(db), ["b"])[:2]
    assert result[0] == expected and json.loads(result[1])["ok"] == (expected == 0)
print("Installed wheel passed initial, moved, undo, invalid and recovery checks.")
PY
cp "$wheel" "$out/"
