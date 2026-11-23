#!/usr/bin/env bash
# Recreate only the kind cluster + Chaos Mesh inside chaos-eater-sandbox.
# Does NOT rebuild gui/api/redis (avoids create_kind_cluster.sh's final compose up).
#
# Usage:
#   sg docker -c 'bash pipeline_v0/scripts/recreate_kind_in_sandbox.sh'
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CLUSTER_NAME="${CLUSTER_NAME:-chaos-eater-cluster}"

echo "== recreate kind in sandbox: cluster=${CLUSTER_NAME}"

docker exec chaos-eater-sandbox bash -lc "
set -euo pipefail
cd /app
export CLUSTER_NAME='${CLUSTER_NAME}'

echo '-- delete old cluster (ignore if missing)'
kind delete cluster --name \"\$CLUSTER_NAME\" || true

echo '-- create kind cluster'
envsubst < k8s/kind_config.yaml | kind create cluster --config=- --name \"\$CLUSTER_NAME\"
kubectl config use-context kind-\$CLUSTER_NAME

echo '-- namespace / rbac / pv'
kubectl create namespace chaos-eater --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f k8s/pv.yaml
kubectl apply -f k8s/pvc.yaml
kubectl apply -f k8s/super_user_role_binding.yaml

echo '-- metrics-server'
kubectl apply -n kube-system -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml || true

echo '-- load k8sapi image if present locally; else build'
if ! docker image inspect chaos-eater/k8sapi:1.0 >/dev/null 2>&1; then
  docker build -t chaos-eater/k8sapi:1.0 -f docker/Dockerfile_k8sapi .
fi
kind load docker-image chaos-eater/k8sapi:1.0 --name \"\$CLUSTER_NAME\" || true

echo '-- Chaos Mesh'
if ! command -v helm >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/helm/helm/master/scripts/get-helm-3 | bash
fi
helm repo add chaos-mesh https://charts.chaos-mesh.org || true
helm repo update
helm uninstall chaos-mesh -n chaos-mesh 2>/dev/null || true
kubectl delete ns chaos-mesh --ignore-not-found --wait=false 2>/dev/null || true
# wait a bit if ns terminating
for i in 1 2 3 4 5 6 7 8 9 10; do
  kubectl get ns chaos-mesh >/dev/null 2>&1 || break
  sleep 3
done
helm install chaos-mesh chaos-mesh/chaos-mesh \
  --namespace chaos-mesh --create-namespace \
  --set chaosDaemon.runtime=containerd \
  --set chaosDaemon.socketPath=/run/containerd/containerd.sock \
  --set dashboard.create=true \
  --version 2.6.3 \
  --set dashboard.securityMode=false

echo '-- wait for scheduler Ready and chaos-dashboard Running'
kubectl wait --for=condition=Ready pod -l component=kube-scheduler -n kube-system --timeout=180s || true
for i in \$(seq 1 60); do
  phase=\$(kubectl get pods -n chaos-mesh -l app.kubernetes.io/component=chaos-dashboard -o jsonpath='{.items[0].status.phase}' 2>/dev/null || true)
  if [[ \"\$phase\" == Running ]]; then
    echo \"chaos-dashboard Running\"
    break
  fi
  sleep 5
done

echo '-- snapshot'
kubectl get nodes
kubectl get pods -A
"

echo "== recreate finished"
echo "Next: sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke.sh'"
