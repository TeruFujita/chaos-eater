"""Offline token-path analysis and CSV aggregation (phase-1 manifest scaling).

Does not call LLM. Uses agent_log exports + inventory metadata.
Code references (verified in repo):
  - k8s_summary_agent.summarize_manifests: for k8s_yaml in k8s_yamls: agent.stream(...)
  - k8s_weakness_summary_agent: single stream with all manifests in one prompt
  - ProcessedData.to_k8s_overview_str: repeats full YAML+summary per manifest for downstream phases
"""
from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from pipeline_v0.src.manifest_inventory import PHASE1_PROJECTS, build_inventory_row
from pipeline_v0.src.trial_log_bundle import DEFAULT_PRICING_PER_MILLION, estimate_cost_usd

TOKEN_PATH_DOC: dict[str, str] = {
    "direct_k8s_summary": (
        "preprocessing/k8s_summary_agent.py summarize_manifests: 1 agent.stream loop "
        "per File in k8s_yamls (≈ manifest files in skaffold rawYaml). "
        "Stream chunks are UI only; count add_log rows / iterations separately."
    ),
    "direct_k8s_weakness": (
        "preprocessing/k8s_weakness_summary_agent.py: 1 combined stream over all manifests "
        "(input size grows with total YAML)."
    ),
    "propagation_overview": (
        "preprocessor ProcessedData.to_k8s_overview_str embeds each manifest content + summary "
        "for hypothesis / experiment_plan / etc. Larger pod count → larger per-phase prompts."
    ),
    "experiment_path_variability": (
        "Fault count, cascade escalate, replan scrope_adjustment, improvement are not caused by "
        "YAML length alone; attribute via phase_agent_usage + cascade.csv, not inventory only."
    ),
}

PHASE1_CONFIG_IDS = {cid for _, cid, _ in PHASE1_PROJECTS}


def aggregate_phase_agent_usage(
    usage_rows: list[dict[str, Any]],
    *,
    trial_id: str = "",
    pricing: dict | None = None,
) -> list[dict[str, Any]]:
    """Group by phase + agent_name + model_name."""
    pricing = pricing or DEFAULT_PRICING_PER_MILLION
    buckets: dict[tuple, dict[str, Any]] = {}
    for r in usage_rows:
        key = (r.get("phase", ""), r.get("agent_name", ""), r.get("model_name", ""))
        b = buckets.setdefault(
            key,
            {
                "trial_id": trial_id or r.get("trial_id", ""),
                "phase": key[0],
                "agent_name": key[1],
                "model_name": key[2],
                "call_rows": 0,
                "input_tokens_sum": 0,
                "output_tokens_sum": 0,
                "input_tokens_missing": 0,
                "estimated_usd_sum": 0.0,
                "usd_rows_with_estimate": 0,
            },
        )
        b["call_rows"] += 1
        inp, out = r.get("input_tokens"), r.get("output_tokens")
        if inp in ("", None) or out in ("", None):
            b["input_tokens_missing"] += 1
            continue
        try:
            inp_i, out_i = int(inp), int(out)
        except (TypeError, ValueError):
            b["input_tokens_missing"] += 1
            continue
        b["input_tokens_sum"] += inp_i
        b["output_tokens_sum"] += out_i
        est = estimate_cost_usd(str(key[2]), inp_i, out_i, pricing)
        if est:
            b["estimated_usd_sum"] += float(est)
            b["usd_rows_with_estimate"] += 1

    out: list[dict[str, Any]] = []
    for b in buckets.values():
        cr = b["call_rows"]
        b["avg_input_tokens_per_log_row"] = (
            round(b["input_tokens_sum"] / cr, 2) if cr and b["input_tokens_sum"] else ""
        )
        b["estimated_usd_sum"] = f"{b['estimated_usd_sum']:.8f}" if b["usd_rows_with_estimate"] else ""
        b["pricing_note"] = "historical_estimate_researcher_fixed_2026"
        out.append(b)
    return sorted(out, key=lambda x: (x["phase"], x["agent_name"], x["model_name"]))


def _trial_manifest_meta(trial_row: dict[str, Any]) -> dict[str, Any]:
    """Resolve inventory from trial meta; does not invent past trial bytes."""
    case = (trial_row.get("case_id") or "").replace("\\", "/")
    project = (trial_row.get("project_path") or "").replace("\\", "/").rstrip("/")
    case_aliases = {
        "nginx": "examples/nginx",
        "nginx-pods-3": "examples/nginx-pods-3",
        "nginx-pods-5": "examples/nginx-pods-5",
    }
    if case in case_aliases:
        project = case_aliases[case]
    for pp, cid, pods in PHASE1_PROJECTS:
        if project == pp or project.endswith("/" + pp.split("/", 1)[-1]):
            return build_inventory_row(pp, cid, pods)
        if case == cid:
            return build_inventory_row(pp, cid, pods)
    return {}


def build_manifest_comparison(
    trial_summaries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compare within same policy_id: deltas 1→3, 3→5, 1→5 on total input tokens & USD."""
    by_policy: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in trial_summaries:
        pid = t.get("policy_id") or "unknown"
        by_policy[pid].append(t)

    rows: list[dict[str, Any]] = []
    for policy_id, items in by_policy.items():
        by_cfg: dict[str, dict[str, Any]] = {}
        for it in items:
            cfg = it.get("config_id") or ""
            if not cfg:
                inv = _trial_manifest_meta(it)
                cfg = inv.get("config_id", "")
            by_cfg[cfg] = it

        def _metric(cfg: str, key: str) -> Any:
            if cfg not in by_cfg:
                return None
            return by_cfg[cfg].get(key)

        pairs = (
            ("nginx_pod_1", "nginx_pods_3", "1_to_3"),
            ("nginx_pods_3", "nginx_pods_5", "3_to_5"),
            ("nginx_pod_1", "nginx_pods_5", "1_to_5"),
        )
        for a, b, label in pairs:
            if a not in by_cfg or b not in by_cfg:
                rows.append(
                    {
                        "policy_id": policy_id,
                        "comparison": label,
                        "computable": False,
                        "reason": "missing_trial_for_endpoint",
                        "delta_input_tokens": "",
                        "delta_estimated_usd": "",
                    }
                )
                continue
            ta, tb = by_cfg[a], by_cfg[b]
            if not ta.get("comparable_complete") or not tb.get("comparable_complete"):
                rows.append(
                    {
                        "policy_id": policy_id,
                        "comparison": label,
                        "computable": False,
                        "reason": "incomplete_trial_or_missing_usage",
                        "delta_input_tokens": "",
                        "delta_estimated_usd": "",
                    }
                )
                continue
            din = int(tb.get("total_input_tokens") or 0) - int(ta.get("total_input_tokens") or 0)
            dus = float(tb.get("total_estimated_usd") or 0) - float(ta.get("total_estimated_usd") or 0)
            rows.append(
                {
                    "policy_id": policy_id,
                    "comparison": label,
                    "computable": True,
                    "direction": f"{b}_minus_{a}",
                    "delta_input_tokens": din,
                    "delta_estimated_usd": f"{dus:.8f}",
                    "trial_a": ta.get("trial_id", ""),
                    "trial_b": tb.get("trial_id", ""),
                    "trial_count_in_policy": len(items),
                    "note": "後者−前者。全試行平均ではなく完了試行の差。",
                }
            )
    return rows


def summarize_trial_for_comparison(
    *,
    trial_id: str,
    case_id: str,
    policy_id: str,
    project_path: str,
    usage_rows: list[dict[str, Any]],
    status: str,
) -> dict[str, Any]:
    inv = _trial_manifest_meta(
        {"case_id": case_id, "project_path": project_path}
    )
    total_in = 0
    total_out = 0
    total_usd = 0.0
    usd_ok = 0
    for r in usage_rows:
        if r.get("input_tokens") in ("", None):
            continue
        try:
            total_in += int(r["input_tokens"])
            total_out += int(r["output_tokens"])
        except (TypeError, ValueError, KeyError):
            continue
        est = r.get("estimated_cost_usd")
        if est not in ("", None):
            try:
                total_usd += float(est)
                usd_ok += 1
            except ValueError:
                pass
    complete = status == "completed"
    return {
        "trial_id": trial_id,
        "case_id": case_id,
        "config_id": inv.get("config_id", ""),
        "policy_id": policy_id,
        "project_path": project_path,
        "status": status,
        "comparable_complete": complete and len(usage_rows) > 0,
        "manifest_file_count": inv.get("manifest_file_count", ""),
        "yaml_bytes_utf8_total": inv.get("yaml_bytes_utf8_total", ""),
        "k8s_summary_expected_iterations": inv.get("k8s_summary_agent_expected_manifest_loops", ""),
        "total_input_tokens": total_in if usage_rows else "",
        "total_output_tokens": total_out if usage_rows else "",
        "total_estimated_usd": f"{total_usd:.8f}" if usd_ok else "",
        "usage_log_rows": len(usage_rows),
    }


def csv_from_dicts(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


# --- Mock fixtures for unit tests (not real measurements) ---

def mock_usage_scenario_a_summary_loops_only() -> list[dict[str, Any]]:
    """① Summary iterations increase (4 vs 2 manifest files); per-call input similar."""
    rows = []
    for i in range(2):
        rows.append(
            {
                "phase": "preprocess",
                "agent_name": "k8s_summary",
                "model_name": "openai/gpt-4o-2024-08-06",
                "input_tokens": 500,
                "output_tokens": 100,
                "estimated_cost_usd": estimate_cost_usd("openai/gpt-4o-2024-08-06", 500, 100),
            }
        )
    for i in range(4):
        rows.append(
            {
                "phase": "preprocess",
                "agent_name": "k8s_summary",
                "model_name": "openai/gpt-4o-2024-08-06",
                "input_tokens": 520,
                "output_tokens": 100,
                "estimated_cost_usd": estimate_cost_usd("openai/gpt-4o-2024-08-06", 520, 100),
            }
        )
    return rows


def mock_usage_scenario_b_input_growth() -> list[dict[str, Any]]:
    """② Same call count, larger input (weakness / overview path)."""
    return [
        {
            "phase": "preprocess",
            "agent_name": "k8s_weaknesses",
            "model_name": "openai/gpt-4o-2024-08-06",
            "input_tokens": 800,
            "output_tokens": 200,
            "estimated_cost_usd": estimate_cost_usd("openai/gpt-4o-2024-08-06", 800, 200),
        },
        {
            "phase": "preprocess",
            "agent_name": "k8s_weaknesses",
            "model_name": "openai/gpt-4o-2024-08-06",
            "input_tokens": 2400,
            "output_tokens": 200,
            "estimated_cost_usd": estimate_cost_usd("openai/gpt-4o-2024-08-06", 2400, 200),
        },
    ]


def mock_usage_scenario_c_replan_zero() -> list[dict[str, Any]]:
    """③ Preprocess grows; experiment_replan rows = 0."""
    return [
        {"phase": "preprocess", "agent_name": "k8s_summary", "model_name": "openai/gpt-4o-2024-08-06",
         "input_tokens": 2000, "output_tokens": 400, "estimated_cost_usd": "0.01"},
        {"phase": "hypothesis", "agent_name": "steady_state_draft", "model_name": "openai/gpt-4o-2024-08-06",
         "input_tokens": 9000, "output_tokens": 500, "estimated_cost_usd": "0.0275"},
    ]


def mock_cascade_expensive_fail() -> list[dict[str, Any]]:
    return [
        {"phase": "hypothesis", "agent": "steady_state_draft", "action": "escalate", "trial_id": "mock"},
        {"phase": "hypothesis", "agent": "steady_state_draft", "action": "expensive_fail", "trial_id": "mock"},
    ]