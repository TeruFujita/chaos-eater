#!/usr/bin/env bash
# Same shared pipeline for both sides:
#   foundation smoke → run_side C4 → (optional) run_side C0 → paired summarize
# C0 is official API (not reimplemented). Enable with RUN_C0=1.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT="$ROOT/pipeline_v0/results/nginx_compare_${STAMP}"
RUN_C0="${RUN_C0:-0}"
mkdir -p "$OUT"

echo "== 0) shared pipeline meta =="
cat >"$OUT/pipeline_meta.json" <<EOF
{"stamp":"$STAMP","sides":["C4"$([ "$RUN_C0" = "1" ] && echo ', "C0'")],"shared_smoke":true,"entry":"run_side.sh"}
EOF

echo "== 1) foundation smoke (shared env) =="
set +e
bash "$ROOT/pipeline_v0/scripts/run_foundation_smoke.sh" | tee "$OUT/smoke_wrapper.log"
SMOKE_RC=${PIPESTATUS[0]}
set -e
SMOKE_DIR="$(readlink -f "$ROOT/pipeline_v0/results/foundation_smoke_latest" 2>/dev/null || true)"
if [[ -n "${SMOKE_DIR:-}" && -d "$SMOKE_DIR" ]]; then
  mkdir -p "$OUT/foundation_smoke"
  echo "$SMOKE_DIR" >"$OUT/foundation_smoke/path.txt"
  cp -a "$SMOKE_DIR/verdict.json" "$SMOKE_DIR/summary.md" "$OUT/foundation_smoke/" 2>/dev/null || true
fi
echo "smoke_exit=$SMOKE_RC" | tee "$OUT/smoke_exit.txt"
if [[ "$SMOKE_RC" -ne 0 ]]; then
  echo "Smoke FAIL — abort" | tee "$OUT/aborted.txt"
  exit "$SMOKE_RC"
fi

echo "== 2) side C4 via run_side (same pipeline) =="
mkdir -p "$OUT/C4"
set +e
bash "$ROOT/pipeline_v0/scripts/run_side.sh" C4 "$OUT/C4"
C4_RC=$?
set -e
echo "c4_exit=$C4_RC" | tee "$OUT/c4_exit.txt"

C0_RC=0
if [[ "$RUN_C0" = "1" ]]; then
  echo "== 3) side C0 via run_side (official API, same pipeline) =="
  mkdir -p "$OUT/C0"
  set +e
  bash "$ROOT/pipeline_v0/scripts/run_side.sh" C0 "$OUT/C0"
  C0_RC=$?
  set -e
  echo "c0_exit=$C0_RC" | tee "$OUT/c0_exit.txt"
else
  echo "== 3) C0 skipped (set RUN_C0=1 to run official on same pipeline) =="
  echo "skipped" | tee "$OUT/c0_exit.txt"
fi

echo "== 4) comparison table =="
python3 - <<PY | tee "$OUT/comparison.md"
import json
from pathlib import Path
out = Path("$OUT")
def load_tok(side):
    p = out/side/"token_summary.json"
    return json.loads(p.read_text()) if p.is_file() else {}
c4 = load_tok("C4")
c0 = load_tok("C0")
lines = [
  "# nginx compare $STAMP (shared pipeline)",
  "",
  "| side | entry | invent calls | invent tokens | repair calls | repair tokens | total |",
  "|------|--------|--------------|---------------|--------------|---------------|-------|",
]
if c0:
  lines.append(
    f"| C0 | run_side→official /jobs | {c0.get('invent_stack_calls')} | {c0.get('invent_stack_tokens')} | "
    f"{c0.get('repair_stack_calls')} | {c0.get('repair_stack_tokens')} | {c0.get('total_tokens')} |"
  )
else:
  lines.append("| C0 | skipped (RUN_C0!=1) | — | — | — | — | — |")
lines.append(
  f"| C4 | run_side→pipeline_v0 | {c4.get('invent_stack_calls')} | {c4.get('invent_stack_tokens')} | "
  f"{c4.get('repair_stack_calls')} | {c4.get('repair_stack_tokens')} | {c4.get('total_tokens')} |"
)
text = "\\n".join(lines) + "\\n"
(out/"comparison.md").write_text(text)
print(text)
PY

ln -sfn "$OUT" "$ROOT/pipeline_v0/results/nginx_compare_latest"
echo "DONE $OUT (c4_exit=$C4_RC c0_exit=$C0_RC)"
# Prefer failing if C4 failed; C0 failure also fails when enabled
if [[ "$C4_RC" -ne 0 ]]; then exit "$C4_RC"; fi
if [[ "$RUN_C0" = "1" && "$C0_RC" -ne 0 ]]; then exit "$C0_RC"; fi
exit 0
