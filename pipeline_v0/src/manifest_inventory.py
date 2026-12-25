"""Manifest inventory for phase-1 pod count comparison (no LLM).

Resolves Skaffold rawYaml (excludes skaffold.yaml itself). Counts K8s resources.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]

PHASE1_PROJECTS: tuple[tuple[str, str, int], ...] = (
    ("examples/nginx", "nginx_pod_1", 1),
    ("examples/nginx-pods-3", "nginx_pods_3", 3),
    ("examples/nginx-pods-5", "nginx_pods_5", 5),
)

# 第2段階（Deployment / FE+BE）— 独立 Pod 第1段階とは別系列。initial_pod_count は設計上の Pod 相当台数。
PHASE2_SCALE_PROJECTS: tuple[tuple[str, str, int, str], ...] = (
    ("examples/nginx-scale-r1", "nginx_scale_r1", 1, "deployment_replicas"),
    ("examples/nginx-scale-r3", "nginx_scale_r3", 3, "deployment_replicas"),
    ("examples/nginx-scale-r5", "nginx_scale_r5", 5, "deployment_replicas"),
    ("examples/nginx-scale-split", "nginx_scale_split", 5, "deployment_multi_fe3_be2_no_call"),
    ("examples/nginx-scale-connected", "nginx_scale_connected", 5, "deployment_multi_fe3_be2_with_call"),
)

ALL_INVENTORY_PROJECTS: tuple[tuple[str, str, int, str], ...] = tuple(
    (pp, cid, n, "independent_pods") for pp, cid, n in PHASE1_PROJECTS
) + PHASE2_SCALE_PROJECTS


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_raw_yaml_paths(project_path: str) -> list[Path]:
    root = ROOT / project_path
    sk = root / "skaffold.yaml"
    if not sk.is_file():
        raise FileNotFoundError(sk)
    data = yaml.safe_load(sk.read_text(encoding="utf-8"))
    rels = list((data.get("manifests") or {}).get("rawYaml") or [])
    return [root / r for r in rels]


def build_inventory_row(
    project_path: str,
    config_id: str,
    initial_pod_count: int,
    *,
    topology_kind: str = "independent_pods",
) -> dict[str, Any]:
    paths = resolve_raw_yaml_paths(project_path)
    kinds: list[str] = []
    pod_names: list[str] = []
    total_bytes = 0
    per_file: list[dict[str, Any]] = []

    for p in paths:
        if p.name == "skaffold.yaml":
            continue
        text = p.read_text(encoding="utf-8")
        nbytes = len(text.encode("utf-8"))
        total_bytes += nbytes
        for doc in yaml.safe_load_all(text):
            if not isinstance(doc, dict):
                continue
            kind = doc.get("kind") or ""
            kinds.append(kind)
            if kind == "Pod":
                pod_names.append((doc.get("metadata") or {}).get("name", ""))
        per_file.append(
            {
                "file": str(p.relative_to(ROOT)),
                "sha256": _sha256_file(p),
                "bytes_utf8": nbytes,
            }
        )

    manifest_file_count = len(paths)
    resource_count = len(kinds)
    service_count = sum(1 for k in kinds if k == "Service")
    pod_resource_count = sum(1 for k in kinds if k == "Pod")

    deployment_count = sum(1 for k in kinds if k == "Deployment")
    row = {
        "project_path": project_path,
        "config_id": config_id,
        "topology_kind": topology_kind,
        "initial_pod_count_design": initial_pod_count,
        "manifest_file_count": manifest_file_count,
        "k8s_resource_count": resource_count,
        "pod_resource_count": pod_resource_count,
        "service_count": service_count,
        "yaml_bytes_utf8_total": total_bytes,
        "pod_names": ";".join(pod_names),
        "kinds": ";".join(kinds),
        "deployment_count": deployment_count,
        "expected_resource_count_phase1": 1 + initial_pod_count if topology_kind == "independent_pods" else "",
        "resource_count_matches_expected": (
            resource_count == 1 + initial_pod_count
            if topology_kind == "independent_pods"
            else resource_count >= 2
        ),
        "k8s_summary_agent_expected_manifest_loops": pod_resource_count + service_count,
        "note": "skaffold.yaml excluded; improvement YAML not included",
        "input_files_json": json.dumps(per_file, ensure_ascii=False),
    }
    return row


def write_manifest_inventory_csv(
    out_path: Path,
    *,
    phase: str = "phase1",
) -> list[dict[str, Any]]:
    if phase == "phase1":
        projects = [(pp, cid, n, "independent_pods") for pp, cid, n in PHASE1_PROJECTS]
    elif phase == "phase2":
        projects = list(PHASE2_SCALE_PROJECTS)
    elif phase == "all":
        projects = list(ALL_INVENTORY_PROJECTS)
    else:
        raise ValueError(f"unknown phase: {phase}")
    rows = [build_inventory_row(pp, cid, n, topology_kind=tk) for pp, cid, n, tk in projects]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return rows
    with out_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return rows


def inventory_to_csv_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()