"""Code backend for the research slot ``verify`` (調べる) inside official ChaosEater.

When slots.verify=code, these official LLM agents are skipped:
  SteadyStateDraftAgent, InspectionAgent, ThresholdAgent,
  UnittestAgent, SteadyStateCompletionCheckAgent

Fixture scripts (e.g. pipeline_v0/fixtures/nginx/verify/pod_running.py) are
written into the cycle hypothesis dir and returned as SteadyStates so the
rest of the official pipeline (fault invent, experiment, repair, ...) continues.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from .steady_state_definer import SteadyState, SteadyStates
from .llm_agents.utils import Inspection
from ...utils.schemas import File
from ...utils.functions import write_file, save_json


# Official agent names replaced by this code path (for logs / papers).
REPLACED_OFFICIAL_AGENTS = [
    "SteadyStateDraftAgent",
    "InspectionAgent",
    "ThresholdAgent",
    "UnittestAgent",
    "SteadyStateCompletionCheckAgent",
]

DEFAULT_NGINX_FIXTURES = [
    "pipeline_v0/fixtures/nginx/verify/pod_running.py",
]

DEFAULT_NGINX_PLUS_FIXTURES = [
    "pipeline_v0/fixtures/nginx-plus/verify/tier_running.py",
]


def _repo_root() -> Path:
    # chaos_eater/hypothesis/steady_states/this_file.py → repo root
    return Path(__file__).resolve().parents[3]


def resolve_verify_fixtures(
    project_path: Optional[str],
    verify_fixtures: Optional[List[str]] = None,
) -> List[str]:
    if verify_fixtures:
        return list(verify_fixtures)
    pp = (project_path or "").replace("\\", "/")
    if "nginx-plus" in pp:
        return list(DEFAULT_NGINX_PLUS_FIXTURES)
    if "nginx" in pp:
        return list(DEFAULT_NGINX_FIXTURES)
    raise ValueError(
        "slots.verify=code needs verify_fixtures, or project_path containing 'nginx' "
        f"(got project_path={project_path!r})"
    )


def build_steady_states_from_fixtures(
    *,
    work_dir: str,
    fixture_rels: List[str],
    repo_root: Optional[Path] = None,
) -> SteadyStates:
    """Copy fixture verify scripts into work_dir and wrap as SteadyStates."""
    root = repo_root or _repo_root()
    os.makedirs(work_dir, exist_ok=True)
    states = SteadyStates(elems=[])
    for i, rel in enumerate(fixture_rels):
        src = root / rel
        if not src.is_file():
            raise FileNotFoundError(f"verify fixture missing: {src}")
        content = src.read_text(encoding="utf-8")
        fname = f"code_verify_{i}_{src.name}"
        dest = os.path.join(work_dir, fname)
        write_file(dest, content)
        write_file(os.path.join(work_dir, f"code_verify_{i}_source.txt"), rel)

        script = File(path=dest, content=content, work_dir=work_dir, fname=fname)
        inspection = Inspection(
            tool_type="k8s",
            duration="10s",
            script=script,
            result="code_verify: inspection skipped (fixture unittest is the check)",
        )
        states.append(
            SteadyState(
                id=i,
                name=f"code_verify_{src.stem}",
                description=(
                    f"Fixed verify fixture (slots.verify=code). source={rel}. "
                    f"Replaces: {', '.join(REPLACED_OFFICIAL_AGENTS)}."
                ),
                inspection=inspection,
                threshold={
                    "threshold": "script exit code 0 (see fixture)",
                    "reason": "code backend: threshold invent skipped",
                },
                unittest=script,
            )
        )
    save_json(
        os.path.join(work_dir, "code_verify_meta.json"),
        {
            "slot": "verify",
            "backend": "code",
            "fixtures": fixture_rels,
            "replaces_official_agents": REPLACED_OFFICIAL_AGENTS,
        },
    )
    return states
