"""Post-repair verify: any Pod with label app=example is Running.

Used after invent-fixed + repair (Pod may become Deployment). LLM is not used.
"""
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--namespace", default="default")
    parser.add_argument("--label", default="app=example")
    parser.add_argument("--duration", type=int, default=10)
    parser.add_argument("--threshold", type=float, default=90.0)
    args = parser.parse_args()

    v1 = _load_kube()
    running = 0
    for _ in range(args.duration):
        pods = v1.list_namespaced_pod(args.namespace, label_selector=args.label)
        phases = [(p.metadata.name, (p.status.phase or "")) for p in pods.items]
        print(f"pods={phases}")
        if any(ph == "Running" for _, ph in phases):
            running += 1
        time.sleep(1)
    ratio = (running / args.duration) * 100 if args.duration else 0.0
    print(f"running_ratio={ratio:.1f}% threshold={args.threshold}%")
    if ratio < args.threshold:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
