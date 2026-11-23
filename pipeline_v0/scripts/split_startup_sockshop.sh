#!/usr/bin/env bash
# Split startup of SockShop (env test only; NOT ChaosEater C0).
# Applies manifests in stages, waits per stage, and samples control-plane health.
# Usage: bash pipeline_v0/scripts/split_startup_sockshop.sh
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
CTX="kind-chaos-eater-cluster"
K="kubectl --context $CTX"
M="examples/sock-shop-2/manifests"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT="$ROOT/pipeline_v0/results/split_startup_${STAMP}"
mkdir -p "$OUT"
SAMPLE="$OUT/control_plane_samples.csv"
STAGE_LOG="$OUT/stages.log"
echo "ts,stage,readyz_ms,cm_restarts,sched_restarts,sock_pods_running,sock_pods_total" > "$SAMPLE"

sample() {  # $1 = stage label
  local t0 t1 ms cm sc run tot
  t0=$(date +%s%3N)
  $K get --raw /readyz >/dev/null 2>&1
  t1=$(date +%s%3N)
  ms=$((t1 - t0))
  cm=$($K -n kube-system get pods -l component=kube-controller-manager --no-headers 2>/dev/null | awk '{split($4,a," "); print a[1]}' | head -1)
  sc=$($K -n kube-system get pods -l component=kube-scheduler --no-headers 2>/dev/null | awk '{print $4}' | head -1)
  run=$($K -n sock-shop get pods --no-headers 2>/dev/null | awk '$3=="Running"' | wc -l)
  tot=$($K -n sock-shop get pods --no-headers 2>/dev/null | wc -l)
  echo "$(date -u +%H:%M:%S),$1,$ms,${cm:-?},${sc:-?},$run,$tot" >> "$SAMPLE"
}

# background sampler (every 5s) writes the same CSV
( while true; do sample "bg"; sleep 5; done ) &
SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null' EXIT

stage() {  # $1 = label, rest = manifest files
  local label="$1"; shift
  echo "== stage $label start $(date -u +%H:%M:%S)" | tee -a "$STAGE_LOG"
  for f in "$@"; do
    $K apply -f "$ROOT/$M/$f" >>"$STAGE_LOG" 2>&1
  done
  sample "$label-applied"
}

wait_deploys() {  # $1 = label
  local label="$1"
  for d in $($K -n sock-shop get deploy -o name 2>/dev/null); do
    $K -n sock-shop rollout status "$d" --timeout=240s >>"$STAGE_LOG" 2>&1 \
      && echo "ok $d" >>"$STAGE_LOG" || echo "NG $d" >>"$STAGE_LOG"
  done
  sample "$label-ready"
  echo "== stage $label end $(date -u +%H:%M:%S)" | tee -a "$STAGE_LOG"
}

$K apply -f "$ROOT/$M/00-sock-shop-ns.yaml" >>"$STAGE_LOG" 2>&1
sample "ns"

stage "S1-db" 03-carts-db-dep.yaml 04-carts-db-svc.yaml 07-catalogue-db-dep.yaml 08-catalogue-db-svc.yaml \
  13-orders-db-dep.yaml 14-orders-db-svc.yaml 21-session-db-dep.yaml 22-session-db-svc.yaml \
  27-user-db-dep.yaml 28-user-db-svc.yaml 19-rabbitmq-dep.yaml 20-rabbitmq-svc.yaml
wait_deploys "S1-db"

stage "S2-mid" 15-payment-dep.yaml 16-payment-svc.yaml 17-queue-master-dep.yaml 18-queue-master-svc.yaml \
  23-shipping-dep.yaml 24-shipping-svc.yaml 25-user-dep.yaml 26-user-svc.yaml
wait_deploys "S2-mid"

stage "S3-core" 01-carts-dep.yaml 02-carts-svc.yaml 05-catalogue-dep.yaml 06-catalogue-svc.yaml \
  11-orders-dep.yaml 12-orders-svc.yaml
wait_deploys "S3-core"

stage "S4-front" 09-front-end-dep.yaml 10-front-end-svc.yaml
wait_deploys "S4-front"

sleep 10
sample "final"
echo "done: $OUT" | tee -a "$STAGE_LOG"
