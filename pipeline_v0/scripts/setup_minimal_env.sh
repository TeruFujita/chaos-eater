#!/usr/bin/env bash
# Build the minimum non-DinD ChaosEater environment on aw2022 (user install, no sudo).
# Goal: one environment that can finish a small conventional + proposed run.
#
# Usage:
#   sg docker -c 'bash pipeline_v0/scripts/setup_minimal_env.sh'
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export PATH="${HOME}/.local/bin:${PATH}"
export MOUNTED_HOST_PATH="$ROOT"
CLUSTER_NAME="${CLUSTER_NAME:-chaos-eater-cluster}"
# etcd on SSD (/home → NVMe); Docker root stays on HDD.
export ETCD_HOST_PATH="${ETCD_HOST_PATH:-${HOME}/kind-etcd/${CLUSTER_NAME}}"
COMPOSE=(docker compose -f docker/docker-compose.minimal-standalone.yaml --env-file docker/.env)

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing tool: $1 (install to ~/.local/bin)"; exit 1; }; }
need kind
need kubectl
need helm
need skaffold
need docker

echo "== mode file → standard-minimal"
echo "standard-minimal" > "$ROOT/.chaoseater-mode"

echo "== ensure kube config dir"
mkdir -p "${HOME}/.kube"

echo "== delete old kind cluster if any"
kind delete cluster --name "$CLUSTER_NAME" 2>/dev/null || true

echo "== etcd hostPath on SSD: $ETCD_HOST_PATH"
mkdir -p "$ETCD_HOST_PATH"
rm -rf "${ETCD_HOST_PATH:?}/"*
mkdir -p "$ETCD_HOST_PATH"

echo "== create kind cluster"
envsubst < k8s/kind_config.yaml | kind create cluster --config=- --name "$CLUSTER_NAME"
kubectl config use-context "kind-${CLUSTER_NAME}"

echo "== rbac / pv"
kubectl create namespace chaos-eater --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f k8s/pv.yaml
kubectl apply -f k8s/pvc.yaml
kubectl apply -f k8s/super_user_role_binding.yaml

echo "== metrics-server (best-effort)"
kubectl apply -n kube-system -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml || true
# kind often needs insecure TLS skip for metrics-server
kubectl patch deployment metrics-server -n kube-system --type='json' \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' 2>/dev/null || true

echo "== build/load k8sapi image"
if ! docker image inspect chaos-eater/k8sapi:1.0 >/dev/null 2>&1; then
  docker build -t chaos-eater/k8sapi:1.0 -f docker/Dockerfile_k8sapi .
fi
kind load docker-image chaos-eater/k8sapi:1.0 --name "$CLUSTER_NAME"

echo "== Chaos Mesh"
helm repo add chaos-mesh https://charts.chaos-mesh.org 2>/dev/null || true
helm repo update
helm uninstall chaos-mesh -n chaos-mesh 2>/dev/null || true
kubectl delete ns chaos-mesh --wait=false 2>/dev/null || true
for i in $(seq 1 30); do
  kubectl get ns chaos-mesh >/dev/null 2>&1 || break
  sleep 2
done
helm install chaos-mesh chaos-mesh/chaos-mesh \
  --namespace chaos-mesh --create-namespace \
  --set chaosDaemon.runtime=containerd \
  --set chaosDaemon.socketPath=/run/containerd/containerd.sock \
  --set dashboard.create=true \
  --version 2.6.3 \
  --set dashboard.securityMode=false

echo "== wait control-plane / chaos-dashboard"
kubectl wait --for=condition=Ready pod -l component=kube-scheduler -n kube-system --timeout=180s
for i in $(seq 1 60); do
  phase=$(kubectl get pods -n chaos-mesh -l app.kubernetes.io/component=chaos-dashboard -o jsonpath='{.items[0].status.phase}' 2>/dev/null || true)
  [[ "$phase" == "Running" ]] && break
  sleep 5
done

echo "== start API / GUI / redis (minimal compose)"
"${COMPOSE[@]}" down 2>/dev/null || true
"${COMPOSE[@]}" up -d --build

echo "== wait HTTP"
for i in $(seq 1 60); do
  api=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/docs || true)
  gui=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:3000/ || true)
  echo "try $i api=$api gui=$gui"
  if [[ "$api" == "200" && "$gui" == "200" ]]; then
    break
  fi
  sleep 5
done

echo "== snapshot"
kubectl get nodes
kubectl get pods -A
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
curl -s -o /dev/null -w "api=%{http_code} gui=%{http_code}\n" http://127.0.0.1:8000/docs http://127.0.0.1:3000/

cat <<EOF

== minimal env ready ==
- kind: kind-${CLUSTER_NAME}  (no DinD sandbox)
- GUI:  http://127.0.0.1:3000
- API:  http://127.0.0.1:8000
- docs: pipeline_v0/cases/comparison-env-one-docker.md
- smoke: sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke_host.sh'
- proposed C3: see pipeline_v0/scripts/run_mini_case_host.sh (after smoke)
EOF
