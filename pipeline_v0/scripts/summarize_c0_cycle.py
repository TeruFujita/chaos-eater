#!/usr/bin/env python3
"""Summarize invent-heavy C0 cycle token usage from agent_log.jsonl."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def summarize(cycle_dir: Path) -> dict:
    log = cycle_dir / "logs" / "agent_log.jsonl"
    if not log.is_file():
        raise SystemExit(f"missing {log}")
    by_phase: dict[str, dict[str, int]] = defaultdict(lambda: {"input": 0, "output": 0, "calls": 0})
    by_agent: Counter[str] = Counter()
    # agent -> model -> calls / tokens (for dual-model paper records)
    by_agent_model: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: defaultdict(lambda: {"calls": 0, "input": 0, "output": 0})
    )
    by_phase_model: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: defaultdict(lambda: {"calls": 0, "input": 0, "output": 0})
    )
    total_in = total_out = calls = 0
    invent_phases = {
        "preprocessing",
        "hypothesis",
        "experiment",
        "analysis",
    }
    repair_phases = {"improvement", "reconfiguration", "reconfig"}
    invent_in = invent_out = invent_calls = 0
    repair_in = repair_out = repair_calls = 0

    with log.open(encoding="utf-8") as f:
        for line in f:
            try:
                o = json.loads(line)
            except json.JSONDecodeError:
                continue
            if o.get("type") != "add_log":
                continue
            phase = o.get("phase") or "unknown"
            log_obj = o.get("log") or {}
            usage = log_obj.get("token_usage") or {}
            tin = int(usage.get("input_tokens") or 0)
            tout = int(usage.get("output_tokens") or 0)
            agent = log_obj.get("agent_name") or "unknown"
            model = log_obj.get("model_name") or "unknown"
            by_agent[agent] += 1
            by_phase[phase]["input"] += tin
            by_phase[phase]["output"] += tout
            by_phase[phase]["calls"] += 1
            by_agent_model[agent][model]["calls"] += 1
            by_agent_model[agent][model]["input"] += tin
            by_agent_model[agent][model]["output"] += tout
            by_phase_model[phase][model]["calls"] += 1
            by_phase_model[phase][model]["input"] += tin
            by_phase_model[phase][model]["output"] += tout
            total_in += tin
            total_out += tout
            calls += 1
            pl = phase.lower()
            if any(p in pl for p in repair_phases) or "improvement" in agent:
                repair_in += tin
                repair_out += tout
                repair_calls += 1
            else:
                # Everything else in C0 cycle counts as invent/planning stack for this comparison
                invent_in += tin
                invent_out += tout
                invent_calls += 1

    job = {}
    jp = cycle_dir / "job_info.json"
    if jp.is_file():
        job = json.loads(jp.read_text(encoding="utf-8"))

    routing = {}
    rp = cycle_dir / "model_routing.json"
    if rp.is_file():
        routing = json.loads(rp.read_text(encoding="utf-8"))

    return {
        "cycle_dir": str(cycle_dir),
        "model": (job.get("request") or {}).get("model_name"),
        "phase_models": (job.get("request") or {}).get("phase_models") or routing.get("phase_models"),
        "model_routing": routing or None,
        "project_path": (job.get("request") or {}).get("project_path"),
        "total_calls": calls,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_tokens": total_in + total_out,
        "invent_stack_calls": invent_calls,
        "invent_stack_tokens": invent_in + invent_out,
        "repair_stack_calls": repair_calls,
        "repair_stack_tokens": repair_in + repair_out,
        "by_phase": dict(by_phase),
        "by_phase_model": {p: dict(m) for p, m in by_phase_model.items()},
        "by_agent_model": {a: dict(m) for a, m in by_agent_model.items()},
        "top_agents": by_agent.most_common(15),
        "note": (
            "invent_stack = non-improvement phases (hypothesis/plan/etc). "
            "repair_stack = improvement/reconfig agents. "
            "by_agent_model / by_phase_model record which model each agent/phase used."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("cycle_dir")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    summary = summarize(Path(args.cycle_dir))
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
