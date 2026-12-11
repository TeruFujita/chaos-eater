"""Fixed verify for examples/nginx-plus: frontend + backend Deployments stay mostly Running."""
from __future__ import annotations

import argparse
import os
import time

from kubernetes import client, config


def _load_kube() -> client.CoreV1Api:
    if os.getenv("KUBERNETES_SERVICE_HOST"):
        config.load_incluster_config()
    else:
        config.load_kube_config()
    return client.CoreV1Api()


def label_running_ratio(v1: client.CoreV1Api, namespace: str, label: str, duration: int) -> float:
    running = 0
    for _ in range(duration):
        pods = v1.list_namespaced_pod(
            namespace=namespace,
            label_selector=f"app={label}",
        ).items
        phases = [p.status.phase or "" for p in pods]
        print(f"app={label} pods={len(pods)} phases={phases}")
        if pods and all(p == "Running" for p in phases):
            running += 1
        time.sleep(1)
    return (running / duration) * 100 if duration else 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--namespace", default="default")
    parser.add_argument("--duration", type=int, default=10)
    parser.add_argument("--threshold", type=float, default=90.0)
    args = parser.parse_args()
    v1 = _load_kube()
    front = label_running_ratio(v1, args.namespace, "example", args.duration)
    back = label_running_ratio(v1, args.namespace, "backend", args.duration)
    score = min(front, back)
    print(f"frontend_ratio={front:.1f} backend_ratio={back:.1f} score={score:.1f}")
    if score < args.threshold:
        raise SystemExit(1)


if __name__ == "__main__":
    main()