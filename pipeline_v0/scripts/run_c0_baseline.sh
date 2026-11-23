#!/usr/bin/env bash
# C0 on the shared experiment pipeline (official ChaosEater API — not a second CE).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT="${1:-$ROOT/pipeline_v0/results/c0_side_${STAMP}}"
mkdir -p "$OUT"
echo "C0 baseline via shared run_side → official POST /jobs"
bash "$ROOT/pipeline_v0/scripts/run_side.sh" C0 "$OUT"
echo "artifacts: $OUT"
