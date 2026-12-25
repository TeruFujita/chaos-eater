"""Model policies for scale-expansion experiments (preview / command building)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pipeline_v0.src.run_c0_official import (
    DEFAULT_CASCADE_CHEAP,
    DEFAULT_CTX,
    DEFAULT_INSTRUCT,
    DEFAULT_MODEL,
    expand_phase_models,
)
from pipeline_v0.src.scale_project import POLICY_ALL_4O, POLICY_HYP7_SCROPE

HYPOTHESIS_SEVEN_AGENTS = (
    "steady_state_draft",
    "state_inspection",
    "threshold_definition",
    "unittest_writing",
    "steady_state_completion_check",
    "fault_scenario_assumption",
    "fault_refiner",
)


@dataclass(frozen=True)
class ModelPolicy:
    policy_id: str
    label_ja: str
    model_name: str
    phase_models: dict[str, str] | None
    cascade_flags: tuple[str, ...]
    cascade_cheap: str
    cascade_expensive: str


POLICIES: dict[str, ModelPolicy] = {
    POLICY_ALL_4O: ModelPolicy(
        policy_id=POLICY_ALL_4O,
        label_ja="全工程 GPT-4o 固定（openai/gpt-4o-2024-08-06）",
        model_name=DEFAULT_MODEL,
        phase_models=None,
        cascade_flags=(),
        cascade_cheap=DEFAULT_CASCADE_CHEAP,
        cascade_expensive=DEFAULT_MODEL,
    ),
    POLICY_HYP7_SCROPE: ModelPolicy(
        policy_id=POLICY_HYP7_SCROPE,
        label_ja=(
            "仮説7役＋再計画の scrope_adjustment のみ mini 優先 cascade、他工程は 4o"
        ),
        model_name=DEFAULT_MODEL,
        phase_models={"hypothesis": DEFAULT_CASCADE_CHEAP},
        cascade_flags=("cascade_hypothesis", "cascade_scrope_adjustment"),
        cascade_cheap=DEFAULT_CASCADE_CHEAP,
        cascade_expensive=DEFAULT_MODEL,
    ),
}


def build_c0_request_preview(
    *,
    project_path: str,
    policy: ModelPolicy,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model_name": policy.model_name,
        "temperature": 0.0,
        "seed": 42,
        "project_path": project_path,
        "ce_instructions": DEFAULT_INSTRUCT,
        "kube_context": DEFAULT_CTX,
        "project_name": "chaos-project",
        "clean_cluster_before_run": True,
        "clean_cluster_after_run": True,
        "is_new_deployment": True,
        "max_num_steadystates": 2,
        "max_retries": 3,
        "namespace": "chaos-eater",
        "execution_mode": "full-auto",
        "approval_agents": [],
        "slots": {
            "verify": "llm",
            "inject": "llm",
            "repair": "llm",
        },
    }
    body["phase_models"] = expand_phase_models(policy.model_name, policy.phase_models)
    if "cascade_hypothesis" in policy.cascade_flags:
        body["cascade_hypothesis"] = {
            "cheap_model": policy.cascade_cheap,
            "expensive_model": policy.cascade_expensive,
        }
    if "cascade_scrope_adjustment" in policy.cascade_flags:
        body["cascade_scrope_adjustment"] = {
            "cheap_model": policy.cascade_cheap,
            "expensive_model": policy.cascade_expensive,
        }
    return body


def build_run_c0_cli_argv(
    *,
    out_dir: str,
    project_path: str,
    policy: ModelPolicy,
) -> list[str]:
    argv = [
        "python3",
        "-m",
        "pipeline_v0.src.run_c0_official",
        "--out-dir",
        out_dir,
        "--project-path",
        project_path,
        "--model",
        policy.model_name,
        "--slot-verify",
        "llm",
        "--slot-inject",
        "llm",
        "--slot-repair",
        "llm",
        "--heal-before-run",
    ]
    if policy.phase_models:
        for phase, model in policy.phase_models.items():
            argv.extend(["--phase-model", f"{phase}={model}"])
    _CLI_FLAGS = {
        "cascade_hypothesis": "--cascade-hypothesis",
        "cascade_scrope_adjustment": "--cascade-scrope-adjustment",
    }
    for flag in policy.cascade_flags:
        argv.append(_CLI_FLAGS.get(flag, f"--{flag.replace('_', '-')}"))
    if policy.cascade_flags:
        argv.extend(["--cascade-cheap-model", policy.cascade_cheap])
        argv.extend(["--cascade-expensive-model", policy.cascade_expensive])
    return argv