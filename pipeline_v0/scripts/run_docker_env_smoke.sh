#!/usr/bin/env bash
# Small Docker-env investigation: T0 idle monitor → T1 nginx Running → T2 pod-kill.
# No GUI, no LLM. Records docker stats + kubectl evidence.
#
# Usage:
#   sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke.sh'
#   sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke.sh 90'   # T0 seconds
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
T0_SEC="${1:-60}"
INTERVAL="${2:-5}"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
RUN_DIR="$ROOT/pipeline_v0/results/docker_env_smoke_${STAMP}"
mkdir -p "$RUN_DIR/monitor" "$RUN_DIR/logs"
CTX="kind-chaos-eater-cluster"
SUMMARY="$RUN_DIR/summary.md"

k() {
  docker exec chaos-eater-sandbox kubectl --context "$CTX" "$@"
}

pass_fail() {
  local name="$1" ok="$2" detail="$3"
  if [[ "$ok" == "1" ]]; then
    echo "| $name | PASS | $detail |" | tee -a "$SUMMARY"
  else
    echo "| $name | FAIL | $detail |" | tee -a "$SUMMARY"
  fi
}

{
  echo "# docker-env-smoke $STAMP"
  echo
  echo "- started_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- host: $(hostname)"
  echo "- T0_sec: $T0_SEC / monitor_interval: ${INTERVAL}s"
  echo
  echo "## Results"
  echo
  echo "| stage | result | detail |"
  echo "|-------|--------|--------|"
} > "$SUMMARY"

cp -f "$ROOT/pipeline_v0/cases/docker-env-smoke.md" "$RUN_DIR/case_card.md"

echo "== start monitor → $RUN_DIR/monitor"
bash "$ROOT/pipeline_v0/scripts/monitor_docker.sh" "$RUN_DIR/monitor" "$INTERVAL" \
  >"$RUN_DIR/logs/monitor_stdout.log" 2>&1 &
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

# ---------- preflight ----------
echo "== preflight"
set +e
k get nodes >"$RUN_DIR/logs/preflight_nodes.txt" 2>&1
k get pods -A >"$RUN_DIR/logs/preflight_pods.txt" 2>&1
SCHED_READY=$(k get pods -n kube-system -l component=kube-scheduler -o jsonpath='{.items[0].status.containerStatuses[0].ready}' 2>/dev/null)
set -e
echo "scheduler_ready=${SCHED_READY:-unknown}" | tee "$RUN_DIR/logs/preflight_scheduler.txt"
if [[ "${SCHED_READY:-}" != "true" ]]; then
  pass_fail "preflight_scheduler" 0 "kube-scheduler not Ready (see preflight_*.txt). Recreate: bash pipeline_v0/scripts/recreate_kind_in_sandbox.sh"
else
  pass_fail "preflight_scheduler" 1 "kube-scheduler Ready"
fi

# ---------- T0 ----------
echo "== T0 idle monitor ${T0_SEC}s"
sleep "$T0_SEC"
# sample last api/kind lines if any
if [[ -f "$RUN_DIR/monitor/docker_stats_inner.csv" ]]; then
  python3 - <<PY | tee "$RUN_DIR/logs/t0_stats.txt"
import csv
from pathlib import Path
p=Path("$RUN_DIR/monitor/docker_stats_inner.csv")
rows=list(csv.DictReader(p.open())) if p.exists() else []
for name in ["chaos-eater-api","chaos-eater-cluster-control-plane"]:
    xs=[r for r in rows if r.get("name")==name]
    if not xs:
        print(name, "no samples"); continue
    def cpu(r):
        try: return float(r["cpu_perc"].rstrip("%"))
        except: return 0.0
    def mem(r):
        s=r["mem_usage"].split("/")[0].strip()
        return s
    cmax=max(xs, key=cpu)
    print(f"{name}: n={len(xs)} cpu_max={cmax['cpu_perc']} mem_last={mem(xs[-1])} mem_at_cpu_max={mem(cmax)}")
PY
  pass_fail "T0_monitor" 1 "samples written under monitor/"
else
  pass_fail "T0_monitor" 0 "no docker_stats_inner.csv"
fi

# ---------- cleanup leftovers ----------
echo "== cleanup leftovers"
k delete pod example-pod -n default --ignore-not-found --wait=false >/dev/null 2>&1 || true
k delete svc example-service -n default --ignore-not-found --wait=false >/dev/null 2>&1 || true
k delete podchaos v0-nginx-pod-kill -n chaos-eater --ignore-not-found --wait=false >/dev/null 2>&1 || true
sleep 2

# ---------- T1 ----------
echo "== T1 deploy nginx pod → wait Running"
set +e
k apply -f /app/examples/nginx/pod.yaml >"$RUN_DIR/logs/t1_apply.txt" 2>&1
# also apply from host mount if path differs — sandbox /app is project root
if [[ $? -ne 0 ]]; then
  # fallback: pipe host file
  docker exec -i chaos-eater-sandbox kubectl --context "$CTX" apply -f - \
    <"$ROOT/examples/nginx/pod.yaml" >"$RUN_DIR/logs/t1_apply.txt" 2>&1
fi
k wait --for=condition=Ready pod/example-pod -n default --timeout=120s >"$RUN_DIR/logs/t1_wait.txt" 2>&1
T1_RC=$?
k get pod example-pod -n default -o wide >"$RUN_DIR/logs/t1_pod.txt" 2>&1
PHASE=$(k get pod example-pod -n default -o jsonpath='{.status.phase}' 2>/dev/null)
set -e
if [[ $T1_RC -eq 0 && "$PHASE" == "Running" ]]; then
  pass_fail "T1_k8s_smoke" 1 "example-pod Running"
else
  pass_fail "T1_k8s_smoke" 0 "phase=${PHASE:-unknown}; see logs/t1_*.txt (scheduler/Pending?)"
fi

# ---------- T2 ----------
echo "== T2 pod-kill"
set +e
if [[ "$PHASE" != "Running" ]]; then
  pass_fail "T2_chaos_smoke" 0 "skipped (T1 did not leave Running pod)"
else
  docker exec -i chaos-eater-sandbox kubectl --context "$CTX" apply -f - \
    <"$ROOT/pipeline_v0/fixtures/nginx/faults/pod-kill.yaml" >"$RUN_DIR/logs/t2_apply_chaos.txt" 2>&1
  # wait up to 90s for pod to disappear
  GONE=0
  for i in $(seq 1 30); do
    if ! k get pod example-pod -n default >/dev/null 2>&1; then
      GONE=1
      break
    fi
    sleep 3
  done
  k get podchaos -n chaos-eater >"$RUN_DIR/logs/t2_podchaos.txt" 2>&1
  k get pods -n default >"$RUN_DIR/logs/t2_pods.txt" 2>&1
  if [[ $GONE -eq 1 ]]; then
    pass_fail "T2_chaos_smoke" 1 "example-pod removed after PodChaos"
  else
    pass_fail "T2_chaos_smoke" 0 "pod still present after wait; see logs/t2_*.txt"
  fi
fi
set -e

# ---------- final snapshot ----------
k get pods -A >"$RUN_DIR/logs/final_pods.txt" 2>&1 || true
sg docker -c "docker exec chaos-eater-sandbox docker stats --no-stream" \
  >"$RUN_DIR/logs/final_docker_stats.txt" 2>&1 || true

{
  echo
  echo "## Artifacts"
  echo "- run_dir: \`$RUN_DIR\`"
  echo "- monitor: \`monitor/docker_stats.csv\`, \`monitor/docker_stats_inner.csv\`"
  echo "- finished_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} >> "$SUMMARY"

echo "== done"
echo "$SUMMARY"
cat "$SUMMARY"
