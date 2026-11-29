"""Slot backends (code | llm) and mapping to official ChaosEater / paper phases.

Our names (verify / inject / repair) are research shorthand, NOT paper terms.
Each slot lists which official LLM roles are replaced when backend=code.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from pipeline_v0.src.verify_runner import run_verifies

# Paper / official ChaosEater phase order (arXiv:2501.11107 + chaos_eater.py):
#   preprocess → hypothesis → experiment → analysis → improvement → postprocess
#
# Slot → official LLM roles replaced when backend=code
PAPER_SLOT_MAP: dict[str, dict[str, Any]] = {
    "verify": {
        "our_name": "調べる（確認の作り方・実行）",
        "paper_phases": ["hypothesis", "experiment", "analysis"],
        "official_llm_agents_replaced_by_code": [
            "SteadyStateDraftAgent",
            "InspectionAgent",
            "ThresholdAgent",
            "UnittestAgent",
            "SteadyStateCompletionCheckAgent",
        ],
        "not_included": [
            "K8sSummaryAgent",
            "K8sWeaknessSummaryAgent",
            "K8sAppAssumptionAgent",
            "K8sAnalysisAgent",
            "CEInstructAgent",
            "FaultScenarioAgent",
            "ExperimentPlanAgent",
            "ExperimentRePlanAgent",
            "AnalysisAgent",
            "ReconfigurationAgent",
            "SummaryAgent",
        ],
        "code_means": (
            "fixture verify scripts → 大本 Hypothesizer(code_verify) が SteadyStates を組み立て"
            "（SteadyState* LLM 5体スキップ、トークン0）"
        ),
        "llm_means": "公式どおり SteadyStateDefiner（draft→inspection→threshold→unittest→check）",
        "official_wiring": "chaos_eater/hypothesis/steady_states/code_steady_states.py + slots.verify in API",
    },
    "inject": {
        "our_name": "壊し方（障害の決め方・投入）",
        "paper_phases": ["hypothesis", "experiment"],
        "official_llm_agents_replaced_by_code": [
            "FaultScenarioAgent",
            "ExperimentPlanAgent",
        ],
        "not_included": [
            "K8sSummaryAgent",
            "K8sWeaknessSummaryAgent",
            "K8sAppAssumptionAgent",
            "K8sAnalysisAgent",
            "CEInstructAgent",
            "SteadyStateDraftAgent",
            "InspectionAgent",
            "ThresholdAgent",
            "UnittestAgent",
            "SteadyStateCompletionCheckAgent",
            "ExperimentRePlanAgent",
            "AnalysisAgent",
            "ReconfigurationAgent",
            "SummaryAgent",
        ],
        "code_means": (
            "fixture Chaos Mesh YAML → 大本 Hypothesizer(code_inject) が FaultScenario を組み立て"
            "（FaultScenarioAgent / FaultRefiner スキップ、トークン0）"
        ),
        "llm_means": "公式どおり FaultScenarioAgent → FaultRefiner",
        "official_wiring": "chaos_eater/hypothesis/faults/code_faults.py + slots.inject in API",
        "note": (
            "ExperimentPlanAgent は障害・時間割・事前事後確認の計画をまとめて持つ。"
            "inject=code では障害YAML固定が中心。計画エージェント自体は LLM のまま。"
        ),
    },
    "repair": {
        "our_name": "直し（マニフェスト再構成）",
        "paper_phases": ["improvement"],
        "official_llm_agents_replaced_by_code": [
            "ReconfigurationAgent",
        ],
        "not_included": [
            "K8sSummaryAgent",
            "K8sWeaknessSummaryAgent",
            "K8sAppAssumptionAgent",
            "K8sAnalysisAgent",
            "CEInstructAgent",
            "SteadyStateDraftAgent",
            "InspectionAgent",
            "ThresholdAgent",
            "UnittestAgent",
            "SteadyStateCompletionCheckAgent",
            "FaultScenarioAgent",
            "ExperimentPlanAgent",
            "ExperimentRePlanAgent",
            "AnalysisAgent",
            "SummaryAgent",
        ],
        "code_means": (
            "fixture K8s YAML → 大本 Improver(code_repair) が modified_k8s_yamls を組み立て"
            "（ReconfigurationAgent スキップ、トークン0）"
        ),
        "llm_means": "公式どおり ReconfigurationAgent",
        "official_wiring": "chaos_eater/improvement/code_repairs.py + slots.repair in API",
    },
}

DEFAULT_SLOTS = {"verify": "code", "inject": "code", "repair": "llm"}


def resolve_slots(config: dict[str, Any]) -> dict[str, str]:
    raw = dict(DEFAULT_SLOTS)
    raw.update(config.get("slots") or {})
    for k, v in raw.items():
        v = str(v).lower().strip()
        if v not in {"code", "llm"}:
            raise ValueError(f"slots.{k} must be code|llm, got {v!r}")
        raw[k] = v
    return raw


def run_verify_slot(
    root: Path,
    config: dict[str, Any],
    *,
    backend: str,
    label: str = "verify",
) -> dict[str, Any]:
    """Dispatch 調べる. backend=code uses fixtures; llm not wired yet."""
    if backend == "code":
        out = run_verifies(root, config)
        out["slot"] = "verify"
        out["backend"] = "code"
        out["label"] = label
        out["paper_map"] = PAPER_SLOT_MAP["verify"]
        return out
    if backend == "llm":
        return {
            "slot": "verify",
            "backend": "llm",
            "label": label,
            "status": "error",
            "ok": False,
            "llm_calls": 0,
            "error": "verify backend=llm is not wired yet (official unittest invent). Use code.",
            "paper_map": PAPER_SLOT_MAP["verify"],
        }
    raise ValueError(f"unknown verify backend: {backend}")


def stage_print(msg: str) -> None:
    """CUI one-liner for terminal watching."""
    print(f"[段階] {msg}", flush=True)
