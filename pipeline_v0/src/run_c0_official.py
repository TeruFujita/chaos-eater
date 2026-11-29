"""Launch official ChaosEater (C0) via the same API the GUI uses.

This does NOT reimplement CE. It only places C0 on the shared experiment pipeline:
  smoke (shared) → POST /jobs → poll → summarize agent_log.jsonl
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import requests

from pipeline_v0.src.env_heal import heal_environment

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_API = "http://127.0.0.1:8000"
DEFAULT_MODEL = "openai/gpt-4o-2024-08-06"
DEFAULT_CTX = "kind-chaos-eater-cluster"
DEFAULT_INSTRUCT = "The Chaos-Engineering experiment must be completed within 1 minute."
DEFAULT_SMOKE_ATTEMPTS = 3


def run_shared_smoke(out_dir: Path, *, attempt: int = 1) -> tuple[bool, str]:
    """Run the shared foundation smoke (includes the API memory check E1).

    The smoke writes into <out_dir>/smoke/ so the verdict always belongs to this run.
    Returns (passed, reason). A crash without verdict.json counts as FAIL.
    """
    smoke_dir = out_dir / "smoke"
    if smoke_dir.exists():
        # Keep prior failed attempts for env-vs-method labeling.
        n = 1
        while (out_dir / f"smoke_attempt_{n}").exists():
            n += 1
        smoke_dir.rename(out_dir / f"smoke_attempt_{n}")
    smoke_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["python3", "-m", "pipeline_v0.src.foundation_smoke", "--out-dir", str(smoke_dir)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    (smoke_dir / "stdout.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    verdict_path = smoke_dir / "verdict.json"
    if not verdict_path.exists():
        return False, f"smoke crashed without verdict (exit={proc.returncode}; see smoke/stdout.txt)"
    verdict = json.loads(verdict_path.read_text(encoding="utf-8")).get("verdict")
    if proc.returncode != 0 or verdict != "PASS":
        return False, f"smoke verdict={verdict} exit={proc.returncode} (see smoke/summary.md)"
    return True, "smoke PASS"


def run_shared_smoke_with_heal(
    out_dir: Path,
    *,
    kube_context: str = DEFAULT_CTX,
    smoke_attempts: int = DEFAULT_SMOKE_ATTEMPTS,
    smoke_heal: bool = True,
) -> tuple[bool, str, list[dict[str, Any]]]:
    """Smoke gate with optional env heal + retry on failure.

    Returns (passed, reason, attempt_log).
    """
    attempts = max(1, int(smoke_attempts))
    log: list[dict[str, Any]] = []
    last_reason = "smoke not run"
    for i in range(1, attempts + 1):
        ok, reason = run_shared_smoke(out_dir, attempt=i)
        entry: dict[str, Any] = {
            "attempt": i,
            "ok": ok,
            "reason": reason,
            "ts": time.time(),
        }
        print(json.dumps({"smoke": entry}, ensure_ascii=False), flush=True)
        if ok:
            log.append(entry)
            (out_dir / "smoke_attempts.json").write_text(
                json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            return True, reason, log
        last_reason = reason
        if (not smoke_heal) or i >= attempts:
            log.append(entry)
            break
        heal = heal_environment(
            root=ROOT,
            ctx=kube_context,
            log_path=out_dir / "smoke_heal.jsonl",
        )
        entry["heal"] = {"ok": heal.get("ok"), "steps": [s.get("name") for s in heal.get("steps", [])]}
        log.append(entry)
        print(
            json.dumps(
                {"smoke_heal": {"after_attempt": i, "ok": heal.get("ok")}},
                ensure_ascii=False,
            ),
            flush=True,
        )
    (out_dir / "smoke_attempts.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return False, last_reason, log


def claim_cluster(api: str, session_id: str, preferred: str) -> dict[str, Any]:
    # Best-effort: if already used by a stale session, still try the job
    # (create_job itself uses kube_context directly).
    info = requests.get(f"{api}/clusters", params={"session_id": session_id}, timeout=30).json()
    if info.get("mine") == preferred:
        return {"cluster": preferred, "already_owned": True}
    r = requests.post(
        f"{api}/clusters/claim",
        json={"session_id": session_id, "preferred": preferred},
        timeout=30,
    )
    if r.status_code == 409:
        return {"cluster": preferred, "already_owned": False, "warn": "no_available_claim", "clusters": info}
    r.raise_for_status()
    return r.json()


def create_job(api: str, body: dict[str, Any]) -> dict[str, Any]:
    r = requests.post(f"{api}/jobs", json=body, timeout=60)
    r.raise_for_status()
    return r.json()


def get_job(api: str, job_id: str) -> dict[str, Any]:
    r = requests.get(f"{api}/jobs/{job_id}", timeout=30)
    r.raise_for_status()
    return r.json()


def poll_job(
    api: str,
    job_id: str,
    *,
    out_dir: Path,
    poll_s: float = 15.0,
    timeout_s: float = 7200.0,
) -> dict[str, Any]:
    deadline = time.time() + timeout_s
    last: dict[str, Any] = {}
    status_path = out_dir / "c0_job_status.jsonl"
    while time.time() < deadline:
        last = get_job(api, job_id)
        with status_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), **last}, ensure_ascii=False, default=str) + "\n")
        st = last.get("status")
        print(
            json.dumps(
                {
                    "job_id": job_id,
                    "status": st,
                    "phase": last.get("current_phase"),
                    "agent": last.get("current_agent"),
                    "work_dir": last.get("work_dir"),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        if st in {"completed", "failed", "cancelled"}:
            return last
        time.sleep(poll_s)
    raise TimeoutError(f"C0 job {job_id} timed out after {timeout_s}s; last={last}")


def run_c0(
    *,
    api: str,
    out_dir: Path,
    project_path: str = "examples/nginx",
    model_name: str = DEFAULT_MODEL,
    kube_context: str = DEFAULT_CTX,
    ce_instructions: str = DEFAULT_INSTRUCT,
    timeout_s: float = 7200.0,
    poll_s: float = 15.0,
    session_id: str | None = None,
    slot_verify: str = "llm",
    verify_fixtures: list[str] | None = None,
    slot_inject: str = "llm",
    inject_fixtures: list[str] | None = None,
    slot_repair: str = "llm",
    repair_fixtures: list[str] | None = None,
    skip_smoke: bool = False,
    smoke_attempts: int = DEFAULT_SMOKE_ATTEMPTS,
    smoke_heal: bool = True,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    session_id = session_id or f"pipeline_v0_c0_{uuid.uuid4().hex[:8]}"
    slot_verify = (slot_verify or "llm").lower()
    slot_inject = (slot_inject or "llm").lower()
    slot_repair = (slot_repair or "llm").lower()

    # Gate: the shared smoke (incl. API memory check) must PASS before any job is created.
    # On failure, optionally heal kind/API and retry the same run (env recovery, not method).
    if not skip_smoke:
        smoke_ok, smoke_reason, smoke_log = run_shared_smoke_with_heal(
            out_dir,
            kube_context=kube_context,
            smoke_attempts=smoke_attempts,
            smoke_heal=smoke_heal,
        )
        if not smoke_ok:
            summary = {
                "side": "C0",
                "pipeline": "official_api",
                "status": "smoke_failed",
                "error": smoke_reason,
                "session_id": session_id,
                "job_id": None,
                "smoke_attempts": smoke_log,
                "class": "ENV/SMOKE",
            }
            (out_dir / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            return summary

    claim = claim_cluster(api, session_id, kube_context)
    (out_dir / "cluster_claim.json").write_text(
        json.dumps({"session_id": session_id, **claim}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    body: dict[str, Any] = {
        "model_name": model_name,
        "temperature": 0.0,
        "seed": 42,
        "project_path": project_path,
        "ce_instructions": ce_instructions,
        "kube_context": kube_context,
        "project_name": "chaos-project",
        "clean_cluster_before_run": True,
        "clean_cluster_after_run": True,
        "is_new_deployment": True,
        "max_num_steadystates": 2,
        "max_retries": 3,
        "namespace": "chaos-eater",
        "execution_mode": "full-auto",
        "approval_agents": [],
    }
    slots: dict[str, Any] = {}
    if slot_verify != "llm" or verify_fixtures:
        slots["verify"] = slot_verify
        if verify_fixtures:
            slots["verify_fixtures"] = verify_fixtures
    if slot_inject != "llm" or inject_fixtures:
        slots["inject"] = slot_inject
        if inject_fixtures:
            slots["inject_fixtures"] = inject_fixtures
    if slot_repair != "llm" or repair_fixtures:
        slots["repair"] = slot_repair
        if repair_fixtures:
            slots["repair_fixtures"] = repair_fixtures
    if slots:
        body["slots"] = slots
    (out_dir / "c0_request.json").write_text(
        json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    created = create_job(api, body)
    (out_dir / "c0_created.json").write_text(
        json.dumps(created, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    job_id = created["job_id"]
    work_dir = created.get("work_dir")

    final = poll_job(api, job_id, out_dir=out_dir, poll_s=poll_s, timeout_s=timeout_s)
    work_dir = final.get("work_dir") or work_dir
    summary = {
        "side": "C0",
        "pipeline": "official_api",
        "job_id": job_id,
        "status": final.get("status"),
        "work_dir": work_dir,
        "error": final.get("error"),
        "session_id": session_id,
        "request": body,
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # Pointer to official cycle (same host path as API container /app → repo)
    if work_dir:
        (out_dir / "cycle_path.txt").write_text(str(work_dir) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run official C0 on shared experiment pipeline")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--api", default=DEFAULT_API)
    parser.add_argument("--project-path", default="examples/nginx")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--kube-context", default=DEFAULT_CTX)
    parser.add_argument("--timeout-s", type=float, default=7200.0)
    parser.add_argument("--poll-s", type=float, default=15.0)
    parser.add_argument(
        "--slot-verify",
        choices=["llm", "code"],
        default="llm",
        help="Research slot verify backend (code skips SteadyState* LLM agents)",
    )
    parser.add_argument(
        "--verify-fixture",
        action="append",
        default=None,
        help="Fixture path relative to repo root (repeatable). Default for nginx when --slot-verify=code.",
    )
    parser.add_argument(
        "--slot-inject",
        choices=["llm", "code"],
        default="llm",
        help="Research slot inject backend (code skips FaultScenario/FaultRefiner LLM agents)",
    )
    parser.add_argument(
        "--inject-fixture",
        action="append",
        default=None,
        help="Chaos Mesh YAML relative to repo root (repeatable). Default for nginx when --slot-inject=code.",
    )
    parser.add_argument(
        "--slot-repair",
        choices=["llm", "code"],
        default="llm",
        help="Research slot repair backend (code skips ReconfigurationAgent LLM)",
    )
    parser.add_argument(
        "--repair-fixture",
        action="append",
        default=None,
        help="K8s YAML relative to repo root (repeatable). Default for nginx when --slot-repair=code.",
    )
    parser.add_argument("--skip-smoke", action="store_true", help="Skip shared smoke gate (debug only)")
    parser.add_argument(
        "--smoke-attempts",
        type=int,
        default=DEFAULT_SMOKE_ATTEMPTS,
        help="Max smoke tries including the first (default 3). On fail, heal env then retry.",
    )
    parser.add_argument(
        "--no-smoke-heal",
        action="store_true",
        help="Disable kind/API heal between smoke failures",
    )
    args = parser.parse_args()
    summary = run_c0(
        api=args.api,
        out_dir=Path(args.out_dir),
        project_path=args.project_path,
        model_name=args.model,
        kube_context=args.kube_context,
        timeout_s=args.timeout_s,
        poll_s=args.poll_s,
        slot_verify=args.slot_verify,
        verify_fixtures=args.verify_fixture,
        slot_inject=args.slot_inject,
        inject_fixtures=args.inject_fixture,
        slot_repair=args.slot_repair,
        repair_fixtures=args.repair_fixture,
        skip_smoke=args.skip_smoke,
        smoke_attempts=args.smoke_attempts,
        smoke_heal=not args.no_smoke_heal,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    raise SystemExit(0 if summary.get("status") == "completed" else 1)


if __name__ == "__main__":
    main()
