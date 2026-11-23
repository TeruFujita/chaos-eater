#!/usr/bin/env bash
# 調べる (slots.verify=code) の通し確認。壊す前 PASS / 壊したあと FAIL を期待（直しなし）。
# Usage: bash pipeline_v0/scripts/run_verify_code.sh [out_dir]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
CTX="${KUBE_CONTEXT:-kind-chaos-eater-cluster}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT="${1:-$ROOT/sandbox/nginx_verify_code_${STAMP}}"
mkdir -p "$OUT"
# API container can write under /app/sandbox (not HDD results symlink)
case "$OUT" in
  "$ROOT"/*) CONT_OUT="/app/${OUT#"$ROOT"/}" ;;
  *) echo "OUT must be under repo: $OUT" >&2; exit 2 ;;
esac

cleanup() {
  kubectl --context "$CTX" delete deploy,rs,pod,svc -l app=example -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete pod example-pod -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete svc example-service -n default --ignore-not-found --wait=false || true
  kubectl --context "$CTX" delete podchaos v0-nginx-pod-kill -n chaos-eater --ignore-not-found --wait=false || true
}

{
  echo "############################################"
  echo "# VERIFY=code  $STAMP"
  echo "# replaces: SteadyStateDraftAgent InspectionAgent ThresholdAgent UnittestAgent SteadyStateCompletionCheckAgent"
  echo "# out: $OUT"
  echo "############################################"
  cleanup
  sleep 2
  set +e
  docker exec chaos-eater-api bash -lc "
    cd /app && .venv/bin/python -m pipeline_v0 \
      --config pipeline_v0/configs/nginx.yaml \
      --mode C3 \
      --execute \
      --out-dir '$CONT_OUT'
  "
  RC=$?
  set -e
  echo "exit=$RC"
  python3 - <<PY
import json
from pathlib import Path
out = Path("$OUT")
p = out / "summary.json"
print("summary", p.exists())
if p.exists():
    d = json.load(open(p))
    print("slots", d.get("slots"))
    pre, post = d.get("pre_verify") or {}, d.get("post_verify") or {}
    print("pre_verify", pre.get("status"), "ok=", pre.get("ok"), "backend=", pre.get("backend"))
    print("post_verify", post.get("status"), "ok=", post.get("ok"), "backend=", post.get("backend"))
    print("expected: pre ok=True, post ok=False (weak nginx)")
    ok = bool(pre.get("ok")) and (post.get("ok") is False)
    print("unit_gate", "PASS" if ok else "FAIL")
PY
  exit "$RC"
} 2>&1 | tee "$OUT/cui.log"

echo "CUI: $OUT/cui.log"
