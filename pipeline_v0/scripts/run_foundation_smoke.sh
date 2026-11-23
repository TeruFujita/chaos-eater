#!/usr/bin/env bash
# Minimal foundation smoke → pipeline_v0/results (repo only).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT="$ROOT/pipeline_v0/results/foundation_smoke_${STAMP}"
mkdir -p "$OUT"

python3 -m pipeline_v0.src.foundation_smoke --out-dir "$OUT" | tee "$OUT/stdout.json"
ln -sfn "$OUT" "$ROOT/pipeline_v0/results/foundation_smoke_latest"
echo "artifacts: $OUT"
test "$(python3 -c "import json;print(json.load(open('$OUT/verdict.json'))['verdict'])")" = "PASS"
