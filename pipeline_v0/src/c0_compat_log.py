"""Write C4 run artifacts in a shape that pairs with official C0 cycle logs.

C0 baseline writes:
  job_info.json
  logs/agent_log.jsonl   # {type, ts, phase, log:{agent_name, token_usage, message_history}}
  hypothesis/ experiment/ improvement/ analysis/ outputs/

C4 invent is fixture-fixed, so invent phases get token_usage=0 entries (explicit absence),
while repair uses the same LoggingCallback path as ChaosEater when possible.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Optional


def ensure_cycle_dirs(out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    dirs = {
        "root": out_dir,
        "logs": out_dir / "logs",
        "inputs": out_dir / "inputs",
        "hypothesis": out_dir / "hypothesis",
        "experiment": out_dir / "experiment",
        "improvement": out_dir / "improvement",
        "analysis": out_dir / "analysis",
        "outputs": out_dir / "outputs",
        "checkpoints": out_dir / "checkpoints",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def write_job_info(
    out_dir: Path,
    *,
    mode: str,
    config: dict[str, Any],
    model_name: str,
) -> Path:
    ensure_cycle_dirs(out_dir)
    payload = {
        "job_id": str(uuid.uuid4()),
        "created_at": time.time(),
        "pipeline": "pipeline_v0",
        "mode": mode,
        "pairs_with": "C0 official cycle (sandbox/cycle_*)",
        "request": {
            "model_name": model_name,
            "temperature": 0.0,
            "seed": 42,
            "project_path": config.get("example_dir"),
            "example": config.get("example"),
            "kube_context": "kind-chaos-eater-cluster",
            "namespace": config.get("chaos_ns") or "chaos-eater",
            "app_ns": config.get("app_ns") or config.get("namespace") or "default",
            "invent": "fixture_fixed",
            "repair": "llm_large" if mode in {"C4", "C5"} else "skipped",
            "verify_fixtures": config.get("verify"),
            "fault_fixtures": config.get("faults"),
            "plan_fixture": config.get("plan"),
        },
    }
    path = Path(out_dir) / "job_info.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def append_agent_log(
    out_dir: Path,
    phase: str,
    *,
    agent_name: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    message_history: Optional[list] = None,
    extra: Optional[dict[str, Any]] = None,
) -> None:
    """Same event shape as chaos_eater AgentLogger.add_log → agent_log.jsonl."""
    logs = Path(out_dir) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / "agent_log.jsonl"
    total = int(input_tokens) + int(output_tokens)
    log_obj: dict[str, Any] = {
        "agent_name": agent_name,
        "token_usage": {
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "total_tokens": total,
        },
        "message_history": message_history or [],
    }
    if extra:
        log_obj["extra"] = extra
    event = {
        "type": "add_log",
        "ts": time.time(),
        "phase": phase,
        "log": log_obj,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def summarize_agent_log(out_dir: Path) -> dict[str, Any]:
    path = Path(out_dir) / "logs" / "agent_log.jsonl"
    if not path.is_file():
        return {"total_calls": 0, "total_tokens": 0}
    by_phase: dict[str, dict[str, int]] = {}
    total_in = total_out = calls = 0
    invent_phases = {
        "preprocessing",
        "hypothesis",
        "experiment",
        "analysis",
        "experiment_replan",
        "postprocessing",
        "fixed_invent",
    }
    invent_tok = repair_tok = invent_calls = repair_calls = 0
    with path.open(encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            if o.get("type") != "add_log":
                continue
            phase = o.get("phase") or "unknown"
            usage = (o.get("log") or {}).get("token_usage") or {}
            tin = int(usage.get("input_tokens") or 0)
            tout = int(usage.get("output_tokens") or 0)
            by_phase.setdefault(phase, {"input": 0, "output": 0, "calls": 0})
            by_phase[phase]["input"] += tin
            by_phase[phase]["output"] += tout
            by_phase[phase]["calls"] += 1
            total_in += tin
            total_out += tout
            calls += 1
            if phase in {"improvement", "reconfiguration"} or "improvement" in (
                (o.get("log") or {}).get("agent_name") or ""
            ):
                repair_tok += tin + tout
                repair_calls += 1
            else:
                invent_tok += tin + tout
                invent_calls += 1
    return {
        "total_calls": calls,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_tokens": total_in + total_out,
        "invent_stack_calls": invent_calls,
        "invent_stack_tokens": invent_tok,
        "repair_stack_calls": repair_calls,
        "repair_stack_tokens": repair_tok,
        "by_phase": by_phase,
    }
