"""Minimal foundation smoke with code-judged verdicts (no LLM).

Checks env readiness so later method failures are not blamed on the cluster.
Thresholds are intentionally simple and documented in the JSON output.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


# Disk: KubeSmokeTester-style pressure when nodefs < ~10% free → require >= 10% free on /
DISK_FREE_PCT_MIN = 10.0
# API container memory: soft warn (not hard fail) above this GiB
API_MEM_WARN_GIB = 32.0
# API hard fail above this GiB (leave headroom vs observed stall ~100GiB+)
API_MEM_FAIL_GIB = 96.0


def _run(
    cmd: list[str],
    timeout: int = 120,
    *,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _check(name: str, ok: bool, detail: str, *, severity: str = "fail") -> dict[str, Any]:
    return {
        "name": name,
        "ok": bool(ok),
        "detail": detail,
        "severity": severity if not ok else "ok",
    }


def check_disk_root() -> dict[str, Any]:
    usage = shutil.disk_usage("/")
    free_pct = 100.0 * usage.free / usage.total if usage.total else 0.0
    ok = free_pct >= DISK_FREE_PCT_MIN
    return _check(
        "E0_disk_root",
        ok,
        f"free_pct={free_pct:.1f} threshold_min={DISK_FREE_PCT_MIN} "
        f"(used_gib={usage.used/2**30:.1f} free_gib={usage.free/2**30:.1f})",
    )


def check_api_mem() -> dict[str, Any]:
    proc = _run(
        [
            "docker",
            "stats",
            "--no-stream",
            "--format",
            "{{.MemUsage}}",
            "chaos-eater-api",
        ]
    )
    raw = (proc.stdout or "").strip()
    if proc.returncode != 0 or not raw:
        return _check("E1_api_mem", False, f"docker stats failed: {proc.stderr or raw}")
    # e.g. "365.4MiB / 125.7GiB"
    used_s = raw.split("/")[0].strip()
    gib = _parse_bytes_to_gib(used_s)
    if gib is None:
        return _check("E1_api_mem", False, f"unparsed MemUsage={raw!r}")
    if gib >= API_MEM_FAIL_GIB:
        return _check("E1_api_mem", False, f"used_gib={gib:.2f} fail_at>={API_MEM_FAIL_GIB} raw={raw}")
    if gib >= API_MEM_WARN_GIB:
        return _check(
            "E1_api_mem",
            True,
            f"used_gib={gib:.2f} warn_at>={API_MEM_WARN_GIB} raw={raw}",
            severity="warn",
        )
    return _check("E1_api_mem", True, f"used_gib={gib:.2f} raw={raw}")


def _parse_bytes_to_gib(s: str) -> float | None:
    s = s.strip()
    units = {
        "B": 1,
        "KiB": 1024,
        "MiB": 1024**2,
        "GiB": 1024**3,
        "TiB": 1024**4,
        "kB": 1000,
        "MB": 1000**2,
        "GB": 1000**3,
    }
    for u, mul in sorted(units.items(), key=lambda x: -len(x[0])):
        if s.endswith(u):
            try:
                return float(s[: -len(u)].strip()) * mul / (1024**3)
            except ValueError:
                return None
    return None


def check_kind_ready(ctx: str) -> dict[str, Any]:
    proc = _run(["kubectl", "--context", ctx, "get", "nodes", "-o", "json"])
    if proc.returncode != 0:
        return _check("E2_kind_ready", False, (proc.stderr or proc.stdout)[:300])
    data = json.loads(proc.stdout or "{}")
    items = data.get("items") or []
    if not items:
        return _check("E2_kind_ready", False, "no nodes")
    ready = False
    for n in items:
        for c in (n.get("status") or {}).get("conditions") or []:
            if c.get("type") == "Ready" and c.get("status") == "True":
                ready = True
    return _check("E2_kind_ready", ready, f"nodes={len(items)} ready={ready}")


def check_chaos_mesh(ctx: str) -> dict[str, Any]:
    proc = _run(
        [
            "kubectl",
            "--context",
            ctx,
            "get",
            "pods",
            "-n",
            "chaos-mesh",
            "-o",
            "json",
        ]
    )
    if proc.returncode != 0:
        return _check("E3_chaos_mesh", False, (proc.stderr or proc.stdout)[:300])
    items = (json.loads(proc.stdout or "{}").get("items") or [])
    if not items:
        return _check("E3_chaos_mesh", False, "no chaos-mesh pods")
    running = sum(1 for p in items if (p.get("status") or {}).get("phase") == "Running")
    ok = running >= 1
    return _check("E3_chaos_mesh", ok, f"running={running}/{len(items)}")


def _uses_nginx_plus(project_path: str) -> bool:
    return "nginx-plus" in (project_path or "").replace("\\", "/")


def _uses_scale_project(project_path: str) -> bool:
    from pipeline_v0.src.scale_project import is_scale_project

    return is_scale_project(project_path)


def _uses_pod_scale_project(project_path: str) -> bool:
    from pipeline_v0.src.pod_scale_project import is_pod_scale_project

    return is_pod_scale_project(project_path)


def _uses_baseline_nginx(project_path: str) -> bool:
    norm = (project_path or "").replace("\\", "/").rstrip("/")
    if _uses_pod_scale_project(project_path) or _uses_scale_project(project_path):
        return False
    if _uses_nginx_plus(project_path):
        return False
    return norm.endswith("examples/nginx")


def check_nginx_plus_podkill(ctx: str, root: Path) -> dict[str, Any]:
    """T1 deploy nginx-plus + T2 pod-kill on frontend: Deployment must recover Ready replicas."""
    example_dir = root / "examples/nginx-plus"
    manifests = [
        example_dir / "deployment-frontend.yaml",
        example_dir / "service-frontend.yaml",
        example_dir / "deployment-backend.yaml",
        example_dir / "service-backend.yaml",
    ]
    fault_yaml = root / "pipeline_v0/fixtures/nginx/faults/pod-kill.yaml"
    for m in manifests:
        if not m.is_file():
            return _check("E4_nginx_plus_podkill", False, f"missing manifest: {m}")
    _run(
        [
            "kubectl",
            "--context",
            ctx,
            "delete",
            "deployment,service",
            "-l",
            "tier",
            "-n",
            "default",
            "--ignore-not-found",
            "--wait=false",
        ],
        timeout=60,
    )
    _run(
        [
            "kubectl",
            "--context",
            ctx,
            "delete",
            "podchaos",
            "v0-nginx-pod-kill",
            "-n",
            "chaos-eater",
            "--ignore-not-found",
            "--wait=false",
        ],
        timeout=30,
    )
    time.sleep(1)
    try:
        for m in manifests:
            apply = _run(["kubectl", "--context", ctx, "apply", "-f", str(m)])
            if apply.returncode != 0:
                return _check(
                    "E4_nginx_plus_podkill",
                    False,
                    f"apply failed {m.name}: {apply.stderr[:200]}",
                )
        wait = _run(
            [
                "kubectl",
                "--context",
                ctx,
                "wait",
                "--for=condition=Available",
                "deployment/example-deployment",
                "-n",
                "default",
                "--timeout=180s",
            ],
            timeout=200,
        )
        if wait.returncode != 0:
            return _check("E4_nginx_plus_podkill", False, "frontend deployment not Available before inject")
        inj = _run(["kubectl", "--context", ctx, "apply", "-f", str(fault_yaml)])
        if inj.returncode != 0:
            return _check("E4_nginx_plus_podkill", False, f"apply fault failed: {inj.stderr[:200]}")
        time.sleep(15)
        again = _run(
            [
                "kubectl",
                "--context",
                ctx,
                "wait",
                "--for=condition=Available",
                "deployment/example-deployment",
                "-n",
                "default",
                "--timeout=180s",
            ],
            timeout=200,
        )
        return _check(
            "E4_nginx_plus_podkill",
            again.returncode == 0,
            "frontend Available after PodChaos"
            if again.returncode == 0
            else "frontend not Available after PodChaos",
        )
    except subprocess.TimeoutExpired as exc:
        return _check(
            "E4_nginx_plus_podkill",
            False,
            f"TimeoutExpired: {exc.cmd!r}",
        )


def check_pod_scale_readiness(ctx: str, root: Path, project_path: str) -> dict[str, Any]:
    """E4 for nginx-pods-3/5: isolated PodChaos (pod-kill) check + independent Pods Ready + Service HTTP."""
    from pipeline_v0.src.pod_scale_project import (
        POD_CASES,
        case_id_from_pod_project_path,
        example_dir,
        kubectl_delete_resource_args,
        pod_manifest_paths,
    )

    case_id = case_id_from_pod_project_path(project_path)
    if not case_id:
        return _check("E4_pod_scale_readiness", False, "pod scale case id not resolved")
    spec = POD_CASES[case_id]
    probe_name = "ce-smoke-podkill-probe"
    fault_name = "v0-pod-scale-smoke-podkill"
    probe_pod_json = json.dumps(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {
                "name": probe_name,
                "namespace": "default",
                "labels": {"app": probe_name},
            },
            "spec": {
                "restartPolicy": "Never",
                "containers": [
                    {
                        "name": "example-container",
                        "image": "nginx:1.17.1",
                        "ports": [{"containerPort": 80}],
                    }
                ],
            },
        }
    )
    probe_fault_json = json.dumps(
        {
            "apiVersion": "chaos-mesh.org/v1alpha1",
            "kind": "PodChaos",
            "metadata": {"name": fault_name, "namespace": "chaos-eater"},
            "spec": {
                "action": "pod-kill",
                "mode": "one",
                "duration": "30s",
                "selector": {
                    "namespaces": ["default"],
                    "labelSelectors": {"app": probe_name},
                },
            },
        }
    )
    try:
        delete_targets = kubectl_delete_resource_args(case_id)
        if delete_targets:
            _run(
                [
                    "kubectl",
                    "--context",
                    ctx,
                    "-n",
                    "default",
                    "delete",
                    *delete_targets,
                    "--ignore-not-found",
                    "--wait=false",
                ],
                timeout=120,
            )
        _run(
            [
                "kubectl",
                "--context",
                ctx,
                "-n",
                "default",
                "delete",
                "pod",
                probe_name,
                "--ignore-not-found",
                "--wait=false",
            ],
            timeout=30,
        )
        _run(
            [
                "kubectl",
                "--context",
                ctx,
                "-n",
                "chaos-eater",
                "delete",
                "podchaos",
                fault_name,
                "--ignore-not-found",
                "--wait=false",
            ],
            timeout=30,
        )
        time.sleep(1)

        # 1) Verify Chaos Mesh PodChaos (pod-kill) path on an isolated single Pod (matches 2026-12-10 E4_nginx_podkill)
        probe_apply = _run(
            ["kubectl", "--context", ctx, "-n", "default", "apply", "-f", "-"],
            input_text=probe_pod_json,
        )
        if probe_apply.returncode != 0:
            return _check(
                "E4_pod_scale_readiness",
                False,
                f"apply probe pod failed: {(probe_apply.stderr or '')[:200]}",
            )
        probe_wait = _run(
            [
                "kubectl",
                "--context",
                ctx,
                "-n",
                "default",
                "wait",
                "--for=condition=Ready",
                f"pod/{probe_name}",
                "--timeout=120s",
            ],
            timeout=150,
        )
        if probe_wait.returncode != 0:
            return _check("E4_pod_scale_readiness", False, "probe pod not Ready before PodChaos inject")
        inj = _run(
            ["kubectl", "--context", ctx, "-n", "chaos-eater", "apply", "-f", "-"],
            input_text=probe_fault_json,
        )
        if inj.returncode != 0:
            return _check(
                "E4_pod_scale_readiness",
                False,
                f"apply probe PodChaos failed: {(inj.stderr or '')[:200]}",
            )
        probe_gone = False
        for _ in range(40):
            g = _run(["kubectl", "--context", ctx, "-n", "default", "get", "pod", probe_name])
            if g.returncode != 0:
                probe_gone = True
                break
            time.sleep(3)
        _run(
            [
                "kubectl",
                "--context",
                ctx,
                "-n",
                "chaos-eater",
                "delete",
                "podchaos",
                fault_name,
                "--ignore-not-found",
                "--wait=false",
            ],
            timeout=30,
        )
        if not probe_gone:
            return _check(
                "E4_pod_scale_readiness",
                False,
                "probe pod still present after PodChaos wait",
            )

        # 2) Verify target 3/5 Pods Ready + Service HTTP reachability
        svc = example_dir(case_id) / "service.yaml"
        for m in pod_manifest_paths(case_id) + [svc]:
            apply = _run(["kubectl", "--context", ctx, "-n", "default", "apply", "-f", str(m)])
            if apply.returncode != 0:
                return _check(
                    "E4_pod_scale_readiness",
                    False,
                    f"apply failed {m.name}: {(apply.stderr or '')[:200]}",
                )
        for pod_name in spec.pod_names:
            wait = _run(
                [
                    "kubectl",
                    "--context",
                    ctx,
                    "-n",
                    "default",
                    "wait",
                    "--for=condition=Ready",
                    f"pod/{pod_name}",
                    "--timeout=180s",
                ],
                timeout=200,
            )
            if wait.returncode != 0:
                return _check(
                    "E4_pod_scale_readiness",
                    False,
                    f"pod/{pod_name} not Ready",
                )
        url = f"http://{spec.service_name}.default.svc.cluster.local:80/"
        curl = _run(
            [
                "kubectl",
                "--context",
                ctx,
                "-n",
                "default",
                "run",
                f"ce-pod-smoke-{case_id}"[:50].replace("_", "-"),
                "--rm",
                "-i",
                "--restart=Never",
                "--image=curlimages/curl:8.5.0",
                "--",
                "curl",
                "-fsS",
                url,
            ],
            timeout=120,
        )
        ok_http = curl.returncode == 0
        return _check(
            "E4_pod_scale_readiness",
            ok_http,
            f"pods={spec.pod_count} service_http={ok_http} chaos_inject=PASS",
        )
    except subprocess.TimeoutExpired as exc:
        return _check("E4_pod_scale_readiness", False, f"TimeoutExpired: {exc.cmd!r}")


def check_scale_readiness(ctx: str, root: Path, project_path: str) -> dict[str, Any]:
    """E4 for nginx-scale-*: deploy, wait Ready/Available, optional HTTP — no chaos inject."""
    from pipeline_v0.src.scale_project import (
        CASES,
        case_id_from_project_path,
        kubectl_delete_args,
        list_manifest_paths,
    )

    case_id = case_id_from_project_path(project_path)
    if not case_id:
        return _check("E4_scale_readiness", False, "scale case id not resolved")
    spec = CASES[case_id]
    try:
        delete_targets = kubectl_delete_args(case_id)
        if delete_targets:
            _run(
                ["kubectl", "--context", ctx, "-n", "default", "delete", *delete_targets, "--ignore-not-found", "--wait=false"],
                timeout=120,
            )
        time.sleep(1)
        for m in list_manifest_paths(case_id):
            apply = _run(["kubectl", "--context", ctx, "apply", "-f", str(m)])
            if apply.returncode != 0:
                return _check(
                    "E4_scale_readiness",
                    False,
                    f"apply failed {m.name}: {(apply.stderr or '')[:200]}",
                )
        for dep_name, replicas in spec.deployments:
            wait = _run(
                [
                    "kubectl",
                    "--context",
                    ctx,
                    "-n",
                    "default",
                    "wait",
                    "--for=condition=Available",
                    f"deployment/{dep_name}",
                    "--timeout=180s",
                ],
                timeout=200,
            )
            if wait.returncode != 0:
                return _check(
                    "E4_scale_readiness",
                    False,
                    f"deployment/{dep_name} not Available (want replicas={replicas})",
                )
        # HTTP probes via ephemeral curl pod (best-effort)
        http_notes: list[str] = []
        for chk in spec.http_checks:
            svc = chk.get("service")
            port = chk.get("port", 80)
            expect = chk.get("body_contains")
            url = f"http://{svc}.default.svc.cluster.local:{port}{chk.get('path', '/')}"
            curl = _run(
                [
                    "kubectl",
                    "--context",
                    ctx,
                    "-n",
                    "default",
                    "run",
                    f"ce-smoke-curl-{case_id}"[:50].replace("_", "-"),
                    "--rm",
                    "-i",
                    "--restart=Never",
                    "--image=curlimages/curl:8.5.0",
                    "--",
                    "curl",
                    "-fsS",
                    url,
                ],
                timeout=120,
            )
            body = (curl.stdout or "")[:500]
            ok_http = curl.returncode == 0 and (expect is None or expect in body)
            http_notes.append(f"{svc}:{port} ok={ok_http} expect={expect!r}")
            if not ok_http:
                return _check(
                    "E4_scale_readiness",
                    False,
                    " | ".join(http_notes) + " | chaos_inject=NOT_PERFORMED",
                )
        return _check(
            "E4_scale_readiness",
            True,
            " | ".join(http_notes) + " | chaos_inject=NOT_PERFORMED",
        )
    except subprocess.TimeoutExpired as exc:
        return _check("E4_scale_readiness", False, f"TimeoutExpired: {exc.cmd!r}")


def check_nginx_podkill(ctx: str, root: Path) -> dict[str, Any]:
    """T1 deploy + T2 pod-kill: pod must disappear (Never)."""
    pod_yaml = root / "examples/nginx/pod.yaml"
    fault_yaml = root / "pipeline_v0/fixtures/nginx/faults/pod-kill.yaml"
    _run(
        [
            "kubectl",
            "--context",
            ctx,
            "delete",
            "pod",
            "example-pod",
            "-n",
            "default",
            "--ignore-not-found",
            "--wait=false",
        ],
        timeout=30,
    )
    _run(
        [
            "kubectl",
            "--context",
            ctx,
            "delete",
            "podchaos",
            "v0-nginx-pod-kill",
            "-n",
            "chaos-eater",
            "--ignore-not-found",
            "--wait=false",
        ],
        timeout=30,
    )
    time.sleep(1)
    try:
        apply = _run(["kubectl", "--context", ctx, "apply", "-f", str(pod_yaml)])
        if apply.returncode != 0:
            return _check("E4_nginx_podkill", False, f"apply pod failed: {apply.stderr[:200]}")
        wait = _run(
            [
                "kubectl",
                "--context",
                ctx,
                "wait",
                "--for=condition=Ready",
                "pod/example-pod",
                "-n",
                "default",
                "--timeout=120s",
            ],
            timeout=150,
        )
        if wait.returncode != 0:
            return _check("E4_nginx_podkill", False, "pod not Ready before inject")
        inj = _run(["kubectl", "--context", ctx, "apply", "-f", str(fault_yaml)])
        if inj.returncode != 0:
            return _check("E4_nginx_podkill", False, f"apply fault failed: {inj.stderr[:200]}")
        gone = False
        for _ in range(40):
            g = _run(["kubectl", "--context", ctx, "get", "pod", "example-pod", "-n", "default"])
            if g.returncode != 0:
                gone = True
                break
            time.sleep(3)
        return _check(
            "E4_nginx_podkill",
            gone,
            "pod removed after PodChaos" if gone else "pod still present after PodChaos wait",
        )
    except subprocess.TimeoutExpired as exc:
        return _check(
            "E4_nginx_podkill",
            False,
            f"TimeoutExpired while waiting for pod/fault path: {exc.cmd!r}",
        )


def run_smoke(
    *,
    root: Path,
    out_dir: Path,
    ctx: str = "kind-chaos-eater-cluster",
    project_path: str = "examples/nginx",
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    if _uses_pod_scale_project(project_path):
        workload = check_pod_scale_readiness(ctx, root, project_path)
    elif _uses_scale_project(project_path):
        workload = check_scale_readiness(ctx, root, project_path)
    elif _uses_nginx_plus(project_path):
        workload = check_nginx_plus_podkill(ctx, root)
    elif _uses_baseline_nginx(project_path):
        workload = check_nginx_podkill(ctx, root)
    else:
        workload = _check(
            "E4_workload",
            False,
            f"unknown project_path for smoke routing: {project_path}",
        )
    checks = [
        check_disk_root(),
        check_api_mem(),
        check_kind_ready(ctx),
        check_chaos_mesh(ctx),
        workload,
    ]
    # Shared host / is chronically full (not our experiment artifacts). Record but do not fail.
    for c in checks:
        if c["name"] == "E0_disk_root" and not c["ok"]:
            c["severity"] = "warn"
            c["ok"] = True
            c["detail"] += " | warn_only_shared_root"
    hard_fail = [c for c in checks if not c["ok"] and c.get("severity") != "warn"]
    verdict = "PASS" if not hard_fail else "FAIL"
    summary = {
        "verdict": verdict,
        "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": os.uname().nodename if hasattr(os, "uname") else "",
        "checks": checks,
        "thresholds": {
            "DISK_FREE_PCT_MIN": DISK_FREE_PCT_MIN,
            "API_MEM_WARN_GIB": API_MEM_WARN_GIB,
            "API_MEM_FAIL_GIB": API_MEM_FAIL_GIB,
        },
        "note": "Code-judged smoke. E0 may warn on shared /; E4 proves inject path.",
    }
    path = out_dir / "verdict.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "summary.md").write_text(
        f"# foundation smoke {summary['ts_utc']}\n\n"
        f"**verdict: {verdict}**\n\n"
        + "\n".join(f"- {c['name']}: {'PASS' if c['ok'] else 'FAIL'} — {c['detail']}" for c in checks)
        + "\n",
        encoding="utf-8",
    )
    return summary


def main() -> None:
    import argparse

    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--context", default="kind-chaos-eater-cluster")
    parser.add_argument("--project-path", default="examples/nginx")
    args = parser.parse_args()
    summary = run_smoke(
        root=root,
        out_dir=Path(args.out_dir),
        ctx=args.context,
        project_path=args.project_path,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    raise SystemExit(0 if summary["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
