"""Scale-expansion example projects (nginx-scale-*): metadata and static checks.

No cluster/API calls in this module — safe for offline preview and tests.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]

SCALE_CASE_IDS: tuple[str, ...] = (
    "nginx-scale-r1",
    "nginx-scale-r3",
    "nginx-scale-r5",
    "nginx-scale-split",
    "nginx-scale-connected",
)

POLICY_ALL_4O = "all_engine_gpt4o"
POLICY_HYP7_SCROPE = "hypothesis7_mini_scrope_cascade"


@dataclass(frozen=True)
class ScaleCaseSpec:
    case_id: str
    description_ja: str
    compare_purpose_ja: str
    manifest_files: tuple[str, ...]
    deployments: tuple[tuple[str, int], ...]  # (name, replicas)
    services: tuple[str, ...]
    http_checks: tuple[dict[str, Any], ...]
    chaos_inject_in_smoke: bool = False


CASES: dict[str, ScaleCaseSpec] = {
    "nginx-scale-r1": ScaleCaseSpec(
        case_id="nginx-scale-r1",
        description_ja="Deployment 1個・レプリカ1",
        compare_purpose_ja="単体Pod(nginx)と管理方式を分離し、Deployment 1 Podの影響を見る",
        manifest_files=("deployment.yaml", "service.yaml", "skaffold.yaml"),
        deployments=(("example-deployment", 1),),
        services=("example-service",),
        http_checks=(
            {
                "via": "service",
                "service": "example-service",
                "port": 80,
                "path": "/",
                "body_contains": None,
                "note": "HTTP 200。障害注入は事前検査では行わない",
            },
        ),
    ),
    "nginx-scale-r3": ScaleCaseSpec(
        case_id="nginx-scale-r3",
        description_ja="同一Deployment・レプリカ3",
        compare_purpose_ja="レプリカ数3の影響",
        manifest_files=("deployment.yaml", "service.yaml", "skaffold.yaml"),
        deployments=(("example-deployment", 3),),
        services=("example-service",),
        http_checks=(
            {"via": "service", "service": "example-service", "port": 80, "path": "/"},
        ),
    ),
    "nginx-scale-r5": ScaleCaseSpec(
        case_id="nginx-scale-r5",
        description_ja="同一Deployment・レプリカ5",
        compare_purpose_ja="レプリカ数5の影響",
        manifest_files=("deployment.yaml", "service.yaml", "skaffold.yaml"),
        deployments=(("example-deployment", 5),),
        services=("example-service",),
        http_checks=(
            {"via": "service", "service": "example-service", "port": 80, "path": "/"},
        ),
    ),
    "nginx-scale-split": ScaleCaseSpec(
        case_id="nginx-scale-split",
        description_ja="Frontend 3 + Backend 2（通信なし・独立到達）",
        compare_purpose_ja="合計5 Podで構成要素を増やす（依存なし）",
        manifest_files=(
            "deployment-frontend.yaml",
            "deployment-backend.yaml",
            "service-frontend.yaml",
            "service-backend.yaml",
            "skaffold.yaml",
        ),
        deployments=(
            ("example-deployment", 3),
            ("example-backend", 2),
        ),
        services=("example-service", "example-backend"),
        http_checks=(
            {
                "via": "service",
                "service": "example-service",
                "port": 80,
                "body_contains": "frontend-scale-split",
            },
            {
                "via": "service",
                "service": "example-backend",
                "port": 8080,
                "body_contains": "backend-scale-split",
            },
        ),
    ),
    "nginx-scale-connected": ScaleCaseSpec(
        case_id="nginx-scale-connected",
        description_ja="Frontend 3 + Backend 2（Frontend が Backend へプロキシ）",
        compare_purpose_ja="同じ5 Pod構成でサービス間通信を追加",
        manifest_files=(
            "deployment-frontend.yaml",
            "deployment-backend.yaml",
            "service-frontend.yaml",
            "service-backend.yaml",
            "skaffold.yaml",
        ),
        deployments=(
            ("example-deployment", 3),
            ("example-backend", 2),
        ),
        services=("example-service", "example-backend"),
        http_checks=(
            {
                "via": "service",
                "service": "example-service",
                "port": 80,
                "body_contains": "backend-scale-connected",
                "note": "Frontend 経由で Backend 固有応答を確認（Frontend 単体200のみは成功としない）",
            },
        ),
    ),
}


def project_path_for_case(case_id: str) -> str:
    return f"examples/{case_id}"


def is_scale_project(project_path: str) -> bool:
    norm = (project_path or "").replace("\\", "/").rstrip("/")
    for cid in SCALE_CASE_IDS:
        if norm.endswith(cid) or f"/{cid}" in norm:
            return True
    return False


def case_id_from_project_path(project_path: str) -> str | None:
    norm = (project_path or "").replace("\\", "/")
    for cid in SCALE_CASE_IDS:
        if cid in norm:
            return cid
    return None


def example_dir(case_id: str) -> Path:
    return ROOT / "examples" / case_id


def list_manifest_paths(case_id: str) -> list[Path]:
    spec = CASES[case_id]
    base = example_dir(case_id)
    return [base / name for name in spec.manifest_files if name != "skaffold.yaml"]


def static_inspect_case(case_id: str) -> dict[str, Any]:
    """Parse YAML and verify replicas, ports, proxy hints — no cluster."""
    spec = CASES[case_id]
    base = example_dir(case_id)
    issues: list[str] = []
    details: dict[str, Any] = {"case_id": case_id, "manifests": {}}

    for rel in spec.manifest_files:
        path = base / rel
        if not path.is_file():
            issues.append(f"missing: {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        details["manifests"][rel] = {"bytes": len(text.encode("utf-8"))}
        if rel.endswith((".yaml", ".yml")) and rel != "skaffold.yaml":
            try:
                docs = list(yaml.safe_load_all(text))
            except yaml.YAMLError as exc:
                issues.append(f"yaml parse error {rel}: {exc}")
                continue
            for doc in docs:
                if not isinstance(doc, dict):
                    continue
                kind = doc.get("kind")
                meta = doc.get("metadata") or {}
                if kind == "Deployment":
                    name = meta.get("name", "")
                    replicas = (doc.get("spec") or {}).get("replicas")
                    expected = next((r for n, r in spec.deployments if n == name), None)
                    if expected is not None and replicas != expected:
                        issues.append(
                            f"{rel}: deployment {name} replicas={replicas} expected={expected}"
                        )
                    containers = ((doc.get("spec") or {}).get("template") or {}).get("spec") or {}
                    containers = containers.get("containers") or []
                    for c in containers:
                        ports = c.get("ports") or []
                        details["manifests"][rel].setdefault("container_ports", []).extend(
                            [p.get("containerPort") for p in ports]
                        )
                if kind == "Service":
                    name = meta.get("name", "")
                    ports = (doc.get("spec") or {}).get("ports") or []
                    details["manifests"][rel]["service_ports"] = [
                        (p.get("port"), p.get("targetPort")) for p in ports
                    ]
                    if name == "example-backend":
                        tp = ports[0].get("targetPort") if ports else None
                        if tp != 8080:
                            issues.append(f"{rel}: backend targetPort expected 8080 got {tp}")

    if case_id == "nginx-scale-connected":
        fe = (base / "deployment-frontend.yaml").read_text(encoding="utf-8")
        if "proxy_pass" not in fe and "example-backend" not in fe:
            issues.append("connected: frontend missing proxy_pass to example-backend")
        be = (base / "deployment-backend.yaml").read_text(encoding="utf-8")
        if "8080" not in be:
            issues.append("connected: backend should listen on 8080")

    if case_id == "nginx-scale-split":
        fe = (base / "deployment-frontend.yaml").read_text(encoding="utf-8")
        be = (base / "deployment-backend.yaml").read_text(encoding="utf-8")
        if "proxy_pass" in fe:
            issues.append("split: frontend must not proxy to backend")
        if "frontend-scale-split" not in fe:
            issues.append("split: frontend missing distinct body marker")
        if "backend-scale-split" not in be:
            issues.append("split: backend missing distinct body marker")

    details["ok"] = not issues
    details["issues"] = issues
    details["chaos_inject_in_smoke"] = spec.chaos_inject_in_smoke
    return details


# kubectl delete targets — explicit names only (avoid broad tier labels).
def kubectl_delete_args(case_id: str) -> list[str]:
    spec = CASES[case_id]
    args: list[str] = []
    for name, _ in spec.deployments:
        args.extend(["deployment", name])
    for svc in spec.services:
        args.extend(["service", svc])
    return args