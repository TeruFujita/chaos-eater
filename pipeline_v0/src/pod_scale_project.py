"""Phase-1 scale: independent Pods (nginx-pods-3 / nginx-pods-5).

Coexists with examples/nginx (1 Pod) and legacy nginx-scale-* (not used in this phase).
Offline-safe: static inspection and mock judgment helpers only.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]

POD_PHASE1_CASE_IDS: tuple[str, ...] = (
    "nginx-pods-3",
    "nginx-pods-5",
)


@dataclass(frozen=True)
class PodScaleCaseSpec:
    case_id: str
    description_ja: str
    compare_purpose_ja: str
    pod_count: int
    pod_names: tuple[str, ...]
    service_name: str
    skaffold_name: str


POD_CASES: dict[str, PodScaleCaseSpec] = {
    "nginx-pods-3": PodScaleCaseSpec(
        case_id="nginx-pods-3",
        description_ja="独立 Pod 3個 + Service 1個（自動補充なし）",
        compare_purpose_ja="単体Pod 1個から台数のみ増やした比較（第1段階）",
        pod_count=3,
        pod_names=("example-pod-1", "example-pod-2", "example-pod-3"),
        service_name="example-service",
        skaffold_name="nginx-pods-3",
    ),
    "nginx-pods-5": PodScaleCaseSpec(
        case_id="nginx-pods-5",
        description_ja="独立 Pod 5個 + Service 1個（自動補充なし）",
        compare_purpose_ja="独立 Pod 3個の先の台数比較（先頭3 Pod は pods-3 と同一仕様）",
        pod_count=5,
        pod_names=(
            "example-pod-1",
            "example-pod-2",
            "example-pod-3",
            "example-pod-4",
            "example-pod-5",
        ),
        service_name="example-service",
        skaffold_name="nginx-pods-5",
    ),
}

FORBIDDEN_CONTROLLER_KINDS = frozenset(
    {"Deployment", "ReplicaSet", "StatefulSet", "DaemonSet", "ReplicationController"}
)


def project_path_for_pod_case(case_id: str) -> str:
    return f"examples/{case_id}"


def is_pod_scale_project(project_path: str) -> bool:
    norm = (project_path or "").replace("\\", "/")
    return any(cid in norm for cid in POD_PHASE1_CASE_IDS)


def case_id_from_pod_project_path(project_path: str) -> str | None:
    norm = (project_path or "").replace("\\", "/")
    for cid in POD_PHASE1_CASE_IDS:
        if cid in norm:
            return cid
    return None


def example_dir(case_id: str) -> Path:
    return ROOT / "examples" / case_id


def pod_manifest_paths(case_id: str) -> list[Path]:
    spec = POD_CASES[case_id]
    return [example_dir(case_id) / f"pod-{i}.yaml" for i in range(1, spec.pod_count + 1)]


def kubectl_delete_resource_args(case_id: str) -> list[str]:
    """Explicit pod/service names only (no broad label selectors)."""
    spec = POD_CASES[case_id]
    args: list[str] = []
    for name in spec.pod_names:
        args.extend(["pod", name])
    args.extend(["service", spec.service_name])
    return args


def _load_skaffold_raw_yaml(case_id: str) -> list[str]:
    sk = example_dir(case_id) / "skaffold.yaml"
    data = yaml.safe_load(sk.read_text(encoding="utf-8"))
    return list((data.get("manifests") or {}).get("rawYaml") or [])


def static_inspect_pod_case(case_id: str) -> dict[str, Any]:
    spec = POD_CASES[case_id]
    base = example_dir(case_id)
    issues: list[str] = []
    details: dict[str, Any] = {
        "case_id": case_id,
        "phase": "independent_pods_phase1",
        "manifests": {},
        "pod_count_expected": spec.pod_count,
    }

    if not base.is_dir():
        return {"ok": False, "issues": [f"missing dir {base}"], **details}

    raw_list = _load_skaffold_raw_yaml(case_id)
    seen_in_skaffold = set(raw_list)
    expected_pods = {f"pod-{i}.yaml" for i in range(1, spec.pod_count + 1)}
    if "service.yaml" not in seen_in_skaffold:
        issues.append("skaffold: service.yaml missing from rawYaml")
    if expected_pods - seen_in_skaffold:
        issues.append(f"skaffold: missing pod files {expected_pods - seen_in_skaffold}")
    if len(raw_list) != len(set(raw_list)):
        issues.append("skaffold: duplicate rawYaml entries")
    details["skaffold_raw_yaml"] = raw_list

    pod_docs: list[dict[str, Any]] = []
    total_bytes = 0
    for rel in raw_list:
        path = base / rel
        if not path.is_file():
            issues.append(f"missing file {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        total_bytes += len(text.encode("utf-8"))
        for doc in yaml.safe_load_all(text):
            if not isinstance(doc, dict):
                continue
            kind = doc.get("kind")
            if kind in FORBIDDEN_CONTROLLER_KINDS:
                issues.append(f"{rel}: forbidden controller kind {kind}")
            if kind == "Pod":
                pod_docs.append(doc)
            if kind == "Service":
                meta = doc.get("metadata") or {}
                if meta.get("name") != spec.service_name:
                    issues.append(f"{rel}: service name {meta.get('name')} != {spec.service_name}")
                sel = (doc.get("spec") or {}).get("selector") or {}
                if sel.get("app") != "example":
                    issues.append(f"{rel}: selector.app must be example")

    names_found: list[str] = []
    for doc in pod_docs:
        meta = doc.get("metadata") or {}
        name = meta.get("name", "")
        names_found.append(name)
        spec_p = doc.get("spec") or {}
        if spec_p.get("restartPolicy") != "Never":
            issues.append(f"Pod {name}: restartPolicy must be Never")
        containers = spec_p.get("containers") or []
        for c in containers:
            if c.get("image") != "nginx:1.17.1":
                issues.append(f"Pod {name}: image must be nginx:1.17.1")
            ports = c.get("ports") or []
            if not any(p.get("containerPort") == 80 for p in ports):
                issues.append(f"Pod {name}: containerPort 80 required")
        labels = meta.get("labels") or {}
        if labels.get("app") != "example":
            issues.append(f"Pod {name}: label app=example required")

    if len(pod_docs) != spec.pod_count:
        issues.append(f"Pod count {len(pod_docs)} != expected {spec.pod_count}")
    if sorted(names_found) != sorted(spec.pod_names):
        issues.append(f"pod names {names_found} != expected {list(spec.pod_names)}")
    if len(names_found) != len(set(names_found)):
        issues.append("pod names not unique")

    # pods-5 first 3 should match pods-3 pod files byte-identical
    if case_id == "nginx-pods-5":
        other = example_dir("nginx-pods-3")
        for i in (1, 2, 3):
            a = (base / f"pod-{i}.yaml").read_text(encoding="utf-8")
            b = (other / f"pod-{i}.yaml").read_text(encoding="utf-8")
            if a != b:
                issues.append(f"pod-{i}.yaml differs from nginx-pods-3 (expected identical)")

    details["manifest_input_bytes"] = total_bytes
    details["pod_names"] = names_found
    details["ok"] = not issues
    details["issues"] = issues
    details["evaluation_notes_ja"] = EVALUATION_EXAMPLES_JA
    details["chaos_inject_in_smoke"] = True
    return details


EVALUATION_EXAMPLES_JA: list[str] = [
    "3個中1個消失・2個でHTTP継続 → サービス継続・台数未復旧（200だけではPod復帰としない）",
    "restartCount増加 vs 新UID Pod → 補充主体は所有元照合、証拠不足は不明",
    "CE改善でDeployment化 → 改善前後を別記録。試行準備での台数戻しは実験中復旧に含めない",
    "再計画0回とminiで費用低下は別集計。未観測を0で埋めない",
]


def judge_post_delete_readiness(
    *,
    initial_pod_count: int,
    delete_api_ok: bool,
    target_uid_gone: bool,
    ready_count: int,
    http_ok: bool,
    http_error: str | None = None,
) -> dict[str, Any]:
    """Mock-friendly pre-check judgment (no cluster)."""
    expected_ready = initial_pod_count - 1 if delete_api_ok and target_uid_gone else None
    service_continues = http_ok if http_error is None else False
    verdict_ok = (
        delete_api_ok
        and target_uid_gone
        and expected_ready is not None
        and ready_count == expected_ready
        and service_continues
    )
    return {
        "ok": verdict_ok,
        "initial_pod_count": initial_pod_count,
        "expected_ready_after_delete": expected_ready,
        "ready_count": ready_count,
        "delete_api_ok": delete_api_ok,
        "target_uid_gone": target_uid_gone,
        "http_ok": http_ok,
        "http_error": http_error or "",
        "interpretation_ja": (
            "サービス継続・台数未復旧"
            if service_continues and ready_count == expected_ready
            else "要再判定（APIエラーを消失成功扱いしない）"
        ),
        "auto_replenish_expected": False,
    }


def resolve_smoke_project_branch(project_path: str) -> str:
    """Which smoke workload branch applies (for offline path routing tests)."""
    if is_pod_scale_project(project_path):
        return "pod_scale"
    if "nginx-plus" in (project_path or "").replace("\\", "/"):
        return "nginx_plus"
    if "nginx-scale-" in (project_path or "").replace("\\", "/"):
        return "deployment_scale_legacy"
    if project_path.rstrip("/").endswith("examples/nginx") or "/examples/nginx" == project_path:
        return "nginx_single_pod"
    norm = (project_path or "").replace("\\", "/")
    if norm.endswith("/nginx") or norm.endswith("examples/nginx"):
        return "nginx_single_pod"
    return "unknown"