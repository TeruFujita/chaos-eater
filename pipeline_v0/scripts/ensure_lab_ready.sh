#!/usr/bin/env bash
# aw2022 / host-kind 向け: 実験前に「このマシンで回せる状態」へ持っていく。
# 方針: Mesh=1 固定 → claim クリア → CP 安定待ち → だめなら kind 再起動
#       → それでも CrashLoop なら kind 再作成（最も効く手段）。
#
# Usage:
#   bash pipeline_v0/scripts/ensure_lab_ready.sh
#   bash pipeline_v0/scripts/ensure_lab_ready.sh --recreate   # 強制再作成
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
export MOUNTED_HOST_PATH="$ROOT"
CLUSTER_NAME="${CLUSTER_NAME:-chaos-eater-cluster}"
# etcd on SSD (/home → NVMe); Docker root stays on HDD. Never touch other users' homes.
export ETCD_HOST_PATH="${ETCD_HOST_PATH:-${HOME}/kind-etcd/${CLUSTER_NAME}}"
CTX="kind-${CLUSTER_NAME}"
K=(kubectl --context "$CTX")
FORCE_RECREATE=0
[[ "${1:-}" == "--recreate" ]] && FORCE_RECREATE=1

log() { echo "[ensure_lab_ready $(date -u +%H:%M:%S)] $*"; }

prepare_etcd_host_path() {
  export ETCD_HOST_PATH="${ETCD_HOST_PATH:-${HOME}/kind-etcd/${CLUSTER_NAME}}"
  mkdir -p "$ETCD_HOST_PATH"
  # Fresh data dir on recreate; avoid stale member/ from previous cluster.
  if [[ "${1:-}" == "fresh" ]]; then
    rm -rf "${ETCD_HOST_PATH:?}/"*
    mkdir -p "$ETCD_HOST_PATH"
  fi
  log "etcd hostPath (SSD)=${ETCD_HOST_PATH} fs=$(df -hT "$ETCD_HOST_PATH" | awk 'NR==2{print $1,$2,$NF}')"
}

sch_status() {
  "${K[@]}" -n kube-system get pods -l component=kube-scheduler --no-headers 2>/dev/null | awk '{print $3}' | head -1
}

cp_ok() {
  "${K[@]}" get --raw /readyz >/dev/null 2>&1 || return 1
  local sch cm r
  sch=$(sch_status)
  cm=$("${K[@]}" -n kube-system get pods -l component=kube-controller-manager --no-headers 2>/dev/null | awk '{print $3}' | head -1)
  r=$("${K[@]}" -n chaos-mesh get deploy chaos-controller-manager -o jsonpath='{.status.readyReplicas}' 2>/dev/null || echo 0)
  [[ "$sch" == "Running" && "$cm" == "Running" && "${r:-0}" == "1" ]]
}

wait_stable() {
  local need=${1:-6} i=0 stable=0
  for i in $(seq 1 60); do
    if cp_ok; then
      stable=$((stable + 1))
      log "stable=$stable/$need sch=$(sch_status)"
      [[ $stable -ge $need ]] && return 0
    else
      stable=0
      log "not_ready sch=$(sch_status) (reset stable)"
    fi
    sleep 5
  done
  return 1
}

scale_mesh_1() {
  docker start chaos-eater-cluster-control-plane >/dev/null 2>&1 || true
  "${K[@]}" -n chaos-mesh scale deploy/chaos-controller-manager --replicas=1 >/dev/null 2>&1 || true
}

clear_claim() {
  docker exec chaos-eater-redis redis-cli DEL cluster_usage >/dev/null 2>&1 || true
}

restart_kind() {
  log "restart kind node"
  docker restart chaos-eater-cluster-control-plane >/dev/null
  sleep 10
}

recreate_kind_host() {
  log "RECREATE kind (host) — most effective fix on this machine"
  kind delete cluster --name "$CLUSTER_NAME" || true
  prepare_etcd_host_path fresh
  envsubst < k8s/kind_config.yaml | kind create cluster --config=- --name "$CLUSTER_NAME"
  kubectl config use-context "$CTX"
  kubectl create namespace chaos-eater --dry-run=client -o yaml | kubectl apply -f -
  kubectl apply -f k8s/pv.yaml
  kubectl apply -f k8s/pvc.yaml
  kubectl apply -f k8s/super_user_role_binding.yaml
  kubectl apply -n kube-system -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml || true
  kubectl patch deployment metrics-server -n kube-system --type='json' \
    -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' 2>/dev/null || true
  for img in chaos-eater/k8sapi:1.0 nginx:1.17.1 grafana/k6:0.43.1; do
    if docker image inspect "$img" >/dev/null 2>&1; then
      kind load docker-image "$img" --name "$CLUSTER_NAME" || true
    else
      docker pull "$img" && kind load docker-image "$img" --name "$CLUSTER_NAME" || true
    fi
  done
  helm repo add chaos-mesh https://charts.chaos-mesh.org 2>/dev/null || true
  helm repo update >/dev/null
  helm uninstall chaos-mesh -n chaos-mesh 2>/dev/null || true
  kubectl delete ns chaos-mesh --wait=false 2>/dev/null || true
  for _ in $(seq 1 30); do
    kubectl get ns chaos-mesh >/dev/null 2>&1 || break
    sleep 2
  done
  helm install chaos-mesh chaos-mesh/chaos-mesh \
    --namespace chaos-mesh --create-namespace \
    --set chaosDaemon.runtime=containerd \
    --set chaosDaemon.socketPath=/run/containerd/containerd.sock \
    --set dashboard.create=false \
    --set controllerManager.replicaCount=1 \
    --version 2.6.3 \
    --set dashboard.securityMode=false
  kubectl -n chaos-mesh scale deploy/chaos-controller-manager --replicas=1 || true
}

schedule_probe() {
  "${K[@]}" -n default delete pod example-pod --ignore-not-found --wait=false >/dev/null 2>&1 || true
  sleep 2
  "${K[@]}" -n default apply -f examples/nginx/pod.yaml
  "${K[@]}" -n default wait --for=condition=Ready pod/example-pod --timeout=120s
}

ensure_api() {
  if ! curl -sf http://127.0.0.1:8000/docs >/dev/null; then
    log "restart API"
    docker restart chaos-eater-api >/dev/null
    for _ in $(seq 1 40); do
      curl -sf http://127.0.0.1:8000/docs >/dev/null && break
      sleep 2
    done
  fi
  # soft trim if bloated
  mem=$(docker stats --no-stream --format '{{.MemUsage}}' chaos-eater-api 2>/dev/null | awk '{print $1}')
  log "api_mem=$mem"
}

OUT_JSON="sandbox/lab_ready_$(date -u +%Y%m%d_%H%M%S).json"
mkdir -p sandbox

log "start force_recreate=$FORCE_RECREATE"
ensure_api
clear_claim

if [[ "$FORCE_RECREATE" == "1" ]]; then
  recreate_kind_host
else
  # node may be exited
  docker start chaos-eater-cluster-control-plane >/dev/null 2>&1 || true
  scale_mesh_1
  if ! wait_stable 4; then
    log "unstable → restart kind"
    restart_kind
    scale_mesh_1
    if ! wait_stable 4; then
      log "still unstable → recreate"
      recreate_kind_host
    fi
  fi
fi

scale_mesh_1
wait_stable 6
schedule_probe
clear_claim
ensure_api

sch=$(sch_status)
restarts=$("${K[@]}" -n kube-system get pods -l component=kube-scheduler -o jsonpath='{.items[0].status.containerStatuses[0].restartCount}' 2>/dev/null || echo '?')
mesh=$("${K[@]}" -n chaos-mesh get deploy chaos-controller-manager -o jsonpath='{.spec.replicas}/{.status.readyReplicas}' 2>/dev/null || echo '?')
python3 - <<PY
import json, time
from pathlib import Path
Path("$OUT_JSON").write_text(json.dumps({
  "ok": True,
  "ts": time.time(),
  "scheduler": "$sch",
  "scheduler_restarts": "$restarts",
  "mesh_desired_ready": "$mesh",
  "policy": "mesh=1; escalate restart→recreate; refuse CrashLoop starts",
}, indent=2) + "\n")
print("wrote $OUT_JSON")
PY

log "READY sch=$sch restarts=$restarts mesh=$mesh"
log "Do NOT start experiments while sch!=Running. Prefer recreate if restarts climb fast."
