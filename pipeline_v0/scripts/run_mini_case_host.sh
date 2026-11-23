#!/usr/bin/env bash
# Run proposed C3 nginx-weak-podkill on host minimal env (API container).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
RUN_DIR="$ROOT/pipeline_v0/results/mini_case_host_${STAMP}"
mkdir -p "$RUN_DIR"

bash "$ROOT/pipeline_v0/scripts/monitor_docker.sh" "$RUN_DIR/monitor" 5 \
  >"$RUN_DIR/monitor_stdout.log" 2>&1 &
MON_PID=$!
cleanup() { kill "$MON_PID" 2>/dev/null || true; wait "$MON_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
sleep 2

kubectl --context kind-chaos-eater-cluster delete deployment example-deployment -n default --ignore-not-found || true
kubectl --context kind-chaos-eater-cluster delete pod example-pod -n default --ignore-not-found || true
kubectl --context kind-chaos-eater-cluster delete svc example-service -n default --ignore-not-found || true
kubectl --context kind-chaos-eater-cluster delete podchaos v0-nginx-pod-kill -n chaos-eater --ignore-not-found || true

set +e
docker exec chaos-eater-api bash -lc '
  cd /app && .venv/bin/python -m pipeline_v0 \
    --config pipeline_v0/configs/nginx.yaml \
    --mode C3 \
    --execute
' | tee "$RUN_DIR/pipeline_stdout.json"
RC=${PIPESTATUS[0]}
set -e

kubectl --context kind-chaos-eater-cluster get deploy,po,svc -n default -o wide >"$RUN_DIR/k8s_snapshot.txt" 2>&1 || true
echo "pipeline_exit_code=$RC" | tee "$RUN_DIR/summary.txt"
echo "artifacts: $RUN_DIR"
exit "$RC"
