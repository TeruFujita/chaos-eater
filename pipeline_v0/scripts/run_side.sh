#!/usr/bin/env bash
# Shared experiment pipeline entry: same env smoke contract, side = C0 | C3 | C4
# Usage: run_side.sh <C0|C3|C4> <out_dir>
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"

SIDE="${1:?side required: C0|C3|C4}"
OUT="${2:?out_dir required}"
CTX="${KUBE_CONTEXT:-kind-chaos-eater-cluster}"
API="${CE_API:-http://127.0.0.1:8000}"
mkdir -p "$OUT"

meta() {
  python3 - <<PY
import json, time
from pathlib import Path
Path("$OUT/side_meta.json").write_text(json.dumps({
  "side": "$SIDE",
  "out_dir": "$OUT",
  "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
  "kube_context": "$CTX",
  "api": "$API",
  "shared_pipeline": True,
}, indent=2) + "\n")
PY
}
meta

cleanup_nginx() {
  kubectl --context "$CTX" delete deployment -l app=example -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete pod -l app=example -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete pod example-pod -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete svc example-service -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete hpa example-hpa -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete podchaos v0-nginx-pod-kill -n chaos-eater --ignore-not-found --wait=false || true
}

case "$SIDE" in
  C0)
    echo "[run_side] C0 official API → $OUT"
    cleanup_nginx
    python3 -m pipeline_v0.src.run_c0_official \
      --out-dir "$OUT" \
      --api "$API" \
      --kube-context "$CTX" \
      --project-path examples/nginx \
      --model openai/gpt-4o-2024-08-06 \
      | tee "$OUT/stdout.json"
    # summarize official cycle with same script as C4
    CYCLE="$(tr -d '\n' <"$OUT/cycle_path.txt" 2>/dev/null || true)"
    if [[ -n "${CYCLE:-}" && -d "$ROOT/$CYCLE" ]]; then
      python3 "$ROOT/pipeline_v0/scripts/summarize_c0_cycle.py" "$ROOT/$CYCLE" \
        --out "$OUT/token_summary.json" | tee "$OUT/token_summary.stdout"
    elif [[ -n "${CYCLE:-}" && -d "$CYCLE" ]]; then
      python3 "$ROOT/pipeline_v0/scripts/summarize_c0_cycle.py" "$CYCLE" \
        --out "$OUT/token_summary.json" | tee "$OUT/token_summary.stdout"
    fi
    ;;
  C3|C4)
    echo "[run_side] $SIDE pipeline_v0 → $OUT"
    cleanup_nginx
    CONT_OUT="/app/${OUT#"$ROOT"/}"
    # If OUT is under repo, map to /app; else fail clearly
    if [[ "$OUT" != "$ROOT"/* ]]; then
      echo "OUT must be under repo for API container mount: $OUT" >&2
      exit 2
    fi
    docker exec chaos-eater-api bash -lc "
      cd /app && .venv/bin/python -m pipeline_v0 \
        --config pipeline_v0/configs/nginx.yaml \
        --mode ${SIDE} \
        --execute \
        --out-dir '${CONT_OUT}'
    " | tee "$OUT/stdout.json"
    python3 "$ROOT/pipeline_v0/scripts/summarize_c0_cycle.py" "$OUT" \
      --out "$OUT/token_summary.json" | tee "$OUT/token_summary.stdout" || true
    ;;
  *)
    echo "unknown side: $SIDE (want C0|C3|C4)" >&2
    exit 2
    ;;
esac

echo "[run_side] done side=$SIDE out=$OUT"
