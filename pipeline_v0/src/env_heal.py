"""Best-effort heal for shared kind + ChaosEater API before/after smoke failures.

This is operational recovery for lab experiments (not part of the CE method itself).
Steps are intentionally simple and logged so env failures can be separated from method failures.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any

DEFAULT_CTX = "kind-chaos-eater-cluster"
DEFAULT_KIND_NODE = "chaos-eater-cluster-control-plane"
DEFAULT_API_CONTAINER = "chaos-eater-api"
DEFAULT_REDIS_CONTAINER = "chaos-eater-redis"


def _run(cmd: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _kubectl(ctx: str, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return _run(["kubectl", "--context", ctx, *args], timeout=timeout)


def clear_cluster_claim(*, redis_container: str = DEFAULT_REDIS_CONTAINER) -> dict[str, Any]:
    proc = _run(["docker", "exec", redis_container, "redis-cli", "DEL", "cluster_usage"], timeout=30)
    return {
        "ok": proc.returncode == 0,
        "stdout": (proc.stdout or "").strip(),
        "stderr": (proc.stderr or "").strip()[:300],
    }


def restart_api(*, container: str = DEFAULT_API_CONTAINER, wait_s: int = 90) -> dict[str, Any]:
    proc = _run(["docker", "restart", container], timeout=120)
    detail: dict[str, Any] = {
        "restart_ok": proc.returncode == 0,
        "stderr": (proc.stderr or "").strip()[:300],
    }
    deadline = time.time() + wait_s
    ready = False
    while time.time() < deadline:
        try:
            import urllib.request

            with urllib.request.urlopen("http://127.0.0.1:8000/docs", timeout=3) as resp:
                if getattr(resp, "status", 200) == 200:
                    ready = True
                    break
        except Exception:
            pass
        time.sleep(3)
    detail["docs_ready"] = ready
    return detail


def restart_kind_node(*, node: str = DEFAULT_KIND_NODE) -> dict[str, Any]:
    proc = _run(["docker", "restart", node], timeout=180)
    return {
        "ok": proc.returncode == 0,
        "stderr": (proc.stderr or "").strip()[:300],
    }


def wait_control_plane(
    *,
    ctx: str = DEFAULT_CTX,
    timeout_s: int = 300,
    stable_needed: int = 3,
) -> dict[str, Any]:
    """Wait until apiserver responds and scheduler+controller-manager are Running."""
    deadline = time.time() + timeout_s
    stable = 0
    samples: list[dict[str, Any]] = []
    while time.time() < deadline:
        ready = _kubectl(ctx, "get", "--raw", "/readyz", timeout=20)
        if ready.returncode != 0:
            samples.append({"ts": time.time(), "api": "down"})
            stable = 0
            time.sleep(5)
            continue
        sch = _kubectl(
            ctx,
            "-n",
            "kube-system",
            "get",
            "pods",
            "-l",
            "component=kube-scheduler",
            "--no-headers",
            timeout=30,
        )
        cm = _kubectl(
            ctx,
            "-n",
            "kube-system",
            "get",
            "pods",
            "-l",
            "component=kube-controller-manager",
            "--no-headers",
            timeout=30,
        )
        sch_st = (sch.stdout or "").split()[2] if sch.returncode == 0 and sch.stdout.strip() else "missing"
        cm_st = (cm.stdout or "").split()[2] if cm.returncode == 0 and cm.stdout.strip() else "missing"
        samples.append({"ts": time.time(), "api": "up", "scheduler": sch_st, "controller": cm_st})
        if sch_st == "Running" and cm_st == "Running":
            stable += 1
            if stable >= stable_needed:
                return {"ok": True, "stable": stable, "samples_tail": samples[-8:]}
        else:
            stable = 0
        time.sleep(5)
    return {"ok": False, "stable": stable, "samples_tail": samples[-12:]}


def ensure_chaos_mesh_ready(
    *,
    ctx: str = DEFAULT_CTX,
    min_ready: int | None = None,
    timeout_s: int = 180,
) -> dict[str, Any]:
    # Wait for readyReplicas >= desired (or explicit min_ready). Do not change replicas here.
    desired_proc = _kubectl(
        ctx,
        "-n",
        "chaos-mesh",
        "get",
        "deploy",
        "chaos-controller-manager",
        "-o",
        "jsonpath={.spec.replicas}",
        timeout=30,
    )
    try:
        desired = int((desired_proc.stdout or "").strip() or "1")
    except ValueError:
        desired = 1
    need = max(1, int(min_ready) if min_ready is not None else desired)

    deadline = time.time() + timeout_s
    last = "0"
    while time.time() < deadline:
        proc = _kubectl(
            ctx,
            "-n",
            "chaos-mesh",
            "get",
            "deploy",
            "chaos-controller-manager",
            "-o",
            "jsonpath={.status.readyReplicas}",
            timeout=30,
        )
        last = (proc.stdout or "").strip() or "0"
        try:
            ready = int(last)
        except ValueError:
            ready = 0
        if ready >= need:
            return {"ok": True, "readyReplicas": ready, "desiredReplicas": desired, "min_ready": need}
        time.sleep(5)
    return {"ok": False, "readyReplicas": last, "desiredReplicas": desired, "min_ready": need}


def schedule_probe(
    *,
    ctx: str = DEFAULT_CTX,
    root: Path,
    timeout_s: int = 90,
    project_path: str = "examples/nginx",
) -> dict[str, Any]:
    """Apply workload and wait Ready/Available (aligned with foundation smoke E4)."""
    pp = (project_path or "").replace("\\", "/")
    if "nginx-pods-" in pp:
        from pipeline_v0.src.pod_scale_project import (
            POD_CASES,
            case_id_from_pod_project_path,
            example_dir,
            kubectl_delete_resource_args,
            pod_manifest_paths,
        )

        case_id = case_id_from_pod_project_path(pp)
        if not case_id:
            return {"ok": False, "step": "pod_scale_case", "stderr": "unknown pod scale case"}
        spec = POD_CASES[case_id]
        delete_targets = kubectl_delete_resource_args(case_id)
        if delete_targets:
            _kubectl(
                ctx,
                "-n",
                "default",
                "delete",
                *delete_targets,
                "--ignore-not-found",
                "--wait=false",
            )
        time.sleep(2)
        svc = example_dir(case_id) / "service.yaml"
        for m in pod_manifest_paths(case_id) + [svc]:
            apply = _kubectl(ctx, "-n", "default", "apply", "-f", str(m))
            if apply.returncode != 0:
                return {"ok": False, "step": f"apply_{m.name}", "stderr": (apply.stderr or "")[:300]}
        last_ok = True
        for pod_name in spec.pod_names:
            wait = _kubectl(
                ctx,
                "-n",
                "default",
                "wait",
                "--for=condition=Ready",
                f"pod/{pod_name}",
                f"--timeout={timeout_s}s",
                timeout=timeout_s + 30,
            )
            last_ok = wait.returncode == 0
        return {
            "ok": last_ok,
            "step": "wait_pod_scale_ready",
            "stderr": "" if last_ok else (wait.stderr or "")[:300],
        }

    if "nginx-scale-" in pp:
        from pipeline_v0.src.scale_project import (
            CASES,
            case_id_from_project_path,
            kubectl_delete_args,
            list_manifest_paths,
        )

        case_id = case_id_from_project_path(pp)
        if not case_id:
            return {"ok": False, "step": "scale_case", "stderr": "unknown scale case"}
        delete_targets = kubectl_delete_args(case_id)
        if delete_targets:
            _kubectl(
                ctx,
                "-n",
                "default",
                "delete",
                *delete_targets,
                "--ignore-not-found",
                "--wait=false",
            )
        time.sleep(2)
        for m in list_manifest_paths(case_id):
            apply = _kubectl(ctx, "-n", "default", "apply", "-f", str(m))
            if apply.returncode != 0:
                return {"ok": False, "step": f"apply_{m.name}", "stderr": (apply.stderr or "")[:300]}
        last_ok = True
        for dep_name, _ in CASES[case_id].deployments:
            wait = _kubectl(
                ctx,
                "-n",
                "default",
                "wait",
                "--for=condition=Available",
                f"deployment/{dep_name}",
                f"--timeout={timeout_s}s",
                timeout=timeout_s + 30,
            )
            last_ok = wait.returncode == 0
        return {
            "ok": last_ok,
            "step": "wait_scale_deployments",
            "stderr": "" if last_ok else (wait.stderr or "")[:300],
        }

    if "nginx-plus" in pp:
        example_dir = root / "examples/nginx-plus"
        manifests = [
            example_dir / "deployment-frontend.yaml",
            example_dir / "service-frontend.yaml",
            example_dir / "deployment-backend.yaml",
            example_dir / "service-backend.yaml",
        ]
        _kubectl(
            ctx,
            "-n",
            "default",
            "delete",
            "deployment,service",
            "-l",
            "tier",
            "--ignore-not-found",
            "--wait=false",
        )
        time.sleep(2)
        for m in manifests:
            apply = _kubectl(ctx, "-n", "default", "apply", "-f", str(m))
            if apply.returncode != 0:
                return {"ok": False, "step": f"apply_{m.name}", "stderr": (apply.stderr or "")[:300]}
        wait = _kubectl(
            ctx,
            "-n",
            "default",
            "wait",
            "--for=condition=Available",
            "deployment/example-deployment",
            f"--timeout={timeout_s}s",
            timeout=timeout_s + 30,
        )
        return {
            "ok": wait.returncode == 0,
            "step": "wait_frontend_available",
            "stderr": (wait.stderr or "")[:300],
        }

    norm = pp.rstrip("/")
    if not norm.endswith("examples/nginx"):
        return {"ok": False, "step": "schedule_probe", "stderr": f"unrouted project_path={pp}"}
    pod_yaml = root / "examples/nginx/pod.yaml"
    _kubectl(ctx, "-n", "default", "delete", "pod", "example-pod", "--ignore-not-found", "--wait=false")
    time.sleep(2)
    apply = _kubectl(ctx, "-n", "default", "apply", "-f", str(pod_yaml))
    if apply.returncode != 0:
        return {"ok": False, "step": "apply", "stderr": (apply.stderr or "")[:300]}
    wait = _kubectl(
        ctx,
        "-n",
        "default",
        "wait",
        "--for=condition=Ready",
        "pod/example-pod",
        f"--timeout={timeout_s}s",
        timeout=timeout_s + 30,
    )
    return {
        "ok": wait.returncode == 0,
        "step": "wait_ready",
        "stderr": (wait.stderr or "")[:300],
    }


def heal_environment(
    *,
    root: Path,
    ctx: str = DEFAULT_CTX,
    restart_kind: bool = True,
    restart_api_container: bool = True,
    log_path: Path | None = None,
    project_path: str = "examples/nginx",
) -> dict[str, Any]:
    """Run a recovery sequence and return a structured report."""
    report: dict[str, Any] = {"ts": time.time(), "ctx": ctx, "steps": []}

    def add(name: str, detail: dict[str, Any]) -> None:
        report["steps"].append({"name": name, **detail})

    add("clear_cluster_claim", clear_cluster_claim())
    if restart_api_container:
        add("restart_api", restart_api())
    if restart_kind:
        add("restart_kind_node", restart_kind_node())
    add("wait_control_plane", wait_control_plane(ctx=ctx))
    add("chaos_mesh_ready", ensure_chaos_mesh_ready(ctx=ctx))
    add("schedule_probe", schedule_probe(ctx=ctx, root=root, project_path=project_path))

    report["ok"] = all(
        s.get("ok", s.get("docs_ready", s.get("restart_ok", True)))
        for s in report["steps"]
        if "ok" in s or "docs_ready" in s or "restart_ok" in s
    )
    # More precise: require CP + schedule probe
    cp = next((s for s in report["steps"] if s.get("name") == "wait_control_plane"), {})
    probe = next((s for s in report["steps"] if s.get("name") == "schedule_probe"), {})
    report["ok"] = bool(cp.get("ok")) and bool(probe.get("ok"))

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(report, ensure_ascii=False, default=str) + "\n")
    return report
