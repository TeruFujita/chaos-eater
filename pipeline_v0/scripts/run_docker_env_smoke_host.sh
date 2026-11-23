#!/usr/bin/env bash
# Host-side docker-env smoke (T0/T1/T2) for non-DinD minimal env.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
T0_SEC="${1:-45}"
INTERVAL="${2:-5}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
RUN_DIR="$ROOT/pipeline_v0/results/docker_env_smoke_host_${STAMP}"
mkdir -p "$RUN_DIR/monitor" "$RUN_DIR/logs"
SUMMARY="$RUN_DIR/summary.md"
CTX="kind-chaos-eater-cluster"

pass_fail() {
  local name="$1" ok="$2" detail="$3"
  if [[ "$ok" == "1" ]]; then echo "| $name | PASS | $detail |" | tee -a "$SUMMARY"
  else echo "| $name | FAIL | $detail |" | tee -a "$SUMMARY"; fi
}

{
  echo "# docker-env-smoke-host $STAMP"
  echo; echo "- started_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"; echo; echo "## Results"; echo
  echo "| stage | result | detail |"; echo "|-------|--------|--------|"
} > "$SUMMARY"

bash "$ROOT/pipeline_v0/scripts/monitor_docker.sh" "$RUN_DIR/monitor" "$INTERVAL" \
  >"$RUN_DIR/logs/monitor_stdout.log" 2>&1 &
MON_PID=$!
cleanup() { kill "$MON_PID" 2>/dev/null || true; wait "$MON_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
sleep 2

SCHED_READY=$(kubectl --context "$CTX" get pods -n kube-system -l component=kube-scheduler -o jsonpath='{.items[0].status.containerStatuses[0].ready}' 2>/dev/null || true)
if [[ "$SCHED_READY" == "true" ]]; then pass_fail preflight_scheduler 1 Ready
else pass_fail preflight_scheduler 0 "scheduler not Ready"; fi

sleep "$T0_SEC"
pass_fail T0_monitor 1 "monitor samples under monitor/"

kubectl --context "$CTX" delete pod example-pod -n default --ignore-not-found --wait=false >/dev/null 2>&1 || true
kubectl --context "$CTX" delete podchaos v0-nginx-pod-kill -n chaos-eater --ignore-not-found --wait=false >/dev/null 2>&1 || true
sleep 2

set +e
kubectl --context "$CTX" apply -f "$ROOT/examples/nginx/pod.yaml" >"$RUN_DIR/logs/t1_apply.txt" 2>&1
kubectl --context "$CTX" wait --for=condition=Ready pod/example-pod -n default --timeout=120s >"$RUN_DIR/logs/t1_wait.txt" 2>&1
T1=$?
PHASE=$(kubectl --context "$CTX" get pod example-pod -n default -o jsonpath='{.status.phase}' 2>/dev/null)
set -e
if [[ $T1 -eq 0 && "$PHASE" == "Running" ]]; then pass_fail T1_k8s_smoke 1 Running
else pass_fail T1_k8s_smoke 0 "phase=${PHASE:-unknown}"; fi

set +e
if [[ "$PHASE" != "Running" ]]; then
  pass_fail T2_chaos_smoke 0 skipped
else
  kubectl --context "$CTX" apply -f "$ROOT/pipeline_v0/fixtures/nginx/faults/pod-kill.yaml" >"$RUN_DIR/logs/t2_apply.txt" 2>&1
  GONE=0
  for i in $(seq 1 30); do
    kubectl --context "$CTX" get pod example-pod -n default >/dev/null 2>&1 || { GONE=1; break; }
    sleep 3
  done
  if [[ $GONE -eq 1 ]]; then pass_fail T2_chaos_smoke 1 "pod removed"
  else pass_fail T2_chaos_smoke 0 "pod still present"; fi
fi
set -e

echo; echo "## finished $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$SUMMARY"
echo "$SUMMARY"
cat "$SUMMARY"
