#!/usr/bin/env bash
# Run the small nginx test case (pipeline_v0 C3) while sampling docker stats.
# Does NOT go through the GUI. LLM invent is not used on the critical path.
#
# Usage:
#   sg docker -c 'bash pipeline_v0/scripts/run_mini_case_with_monitor.sh'
#   sg docker -c 'bash pipeline_v0/scripts/run_mini_case_with_monitor.sh 5'
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
INTERVAL="${1:-5}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
RUN_DIR="$ROOT/pipeline_v0/results/mini_case_${STAMP}"
mkdir -p "$RUN_DIR"

echo "== mini case run dir: $RUN_DIR"

bash "$ROOT/pipeline_v0/scripts/monitor_docker.sh" "$RUN_DIR/monitor" "$INTERVAL" \
  >"$RUN_DIR/monitor_stdout.log" 2>&1 &
MON_PID=$!
echo "monitor_pid=$MON_PID" | tee "$RUN_DIR/pids.txt"
sleep 2

cleanup() {
  if kill -0 "$MON_PID" 2>/dev/null; then
    kill "$MON_PID" 2>/dev/null || true
    wait "$MON_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "== reset default/nginx app resources (start from weak Pod, not leftover Deployment)"
docker exec chaos-eater-sandbox bash -lc '
  kubectl --context kind-chaos-eater-cluster delete deployment example-deployment -n default --ignore-not-found
  kubectl --context kind-chaos-eater-cluster delete pod example-pod -n default --ignore-not-found
  kubectl --context kind-chaos-eater-cluster delete svc example-service -n default --ignore-not-found
  kubectl --context kind-chaos-eater-cluster delete podchaos v0-nginx-pod-kill -n chaos-eater --ignore-not-found
' || true

echo "== pipeline_v0 C3 execute (LLM invent=None)"
set +e
docker exec chaos-eater-sandbox docker exec chaos-eater-api bash -lc '
  cd /app && .venv/bin/python -m pipeline_v0 \
    --config pipeline_v0/configs/nginx.yaml \
    --mode C3 \
    --execute
' | tee "$RUN_DIR/pipeline_stdout.json"
RC=${PIPESTATUS[0]}
set -e

docker exec chaos-eater-sandbox bash -lc '
  kubectl --context kind-chaos-eater-cluster get deploy,po,svc -n default -o wide
  echo ---
  kubectl --context kind-chaos-eater-cluster get podchaos -n chaos-eater
' >"$RUN_DIR/k8s_snapshot.txt" 2>&1 || true

if [[ -f "$ROOT/pipeline_v0/cases/nginx-weak-podkill.md" ]]; then
  cp -f "$ROOT/pipeline_v0/cases/nginx-weak-podkill.md" "$RUN_DIR/case_card.md"
fi

{
  echo "finished_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "pipeline_exit_code=$RC"
  echo "note=critical_signal expects pre_verify pass and post_verify fail after pod-kill"
} | tee -a "$RUN_DIR/summary.txt"

echo "== done. artifacts: $RUN_DIR"
exit "$RC"
