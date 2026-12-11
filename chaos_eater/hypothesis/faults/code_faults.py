"""Code backend for the research slot ``inject`` (壊し方) inside official ChaosEater.

When slots.inject=code, these official LLM agents are skipped:
  FaultScenarioAgent, FaultRefiner (refine_fault_params)

Fixture Chaos Mesh YAML (e.g. pipeline_v0/fixtures/nginx/faults/pod-kill.yaml)
is copied into the cycle faults dir and wrapped as FaultScenario so experiment /
repair phases continue on the official path.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

import yaml

from .llm_agents.fault_refinement_agent import Fault, FaultScenario
from ...utils.functions import write_file, save_json


REPLACED_OFFICIAL_AGENTS = [
    "FaultScenarioAgent",
    "FaultRefiner",
]

DEFAULT_NGINX_FAULT_FIXTURES = [
    "pipeline_v0/fixtures/nginx/faults/pod-kill.yaml",
]


def _repo_root() -> Path:
    # chaos_eater/hypothesis/faults/this_file.py → repo root
    return Path(__file__).resolve().parents[3]


def resolve_inject_fixtures(
    project_path: Optional[str],
    inject_fixtures: Optional[List[str]] = None,
) -> List[str]:
    if inject_fixtures:
        return list(inject_fixtures)
    pp = (project_path or "").replace("\\", "/")
    # nginx-plus keeps frontend selector app=example (same pod-kill fixture as nginx).
    if "nginx-plus" in pp or "nginx" in pp:
        return list(DEFAULT_NGINX_FAULT_FIXTURES)
    raise ValueError(
        "slots.inject=code needs inject_fixtures, or project_path containing 'nginx' "
        f"(got project_path={project_path!r})"
    )


def build_fault_scenario_from_fixtures(
    *,
    work_dir: str,
    fixture_rels: List[str],
    repo_root: Optional[Path] = None,
) -> FaultScenario:
    """Copy Chaos Mesh YAML fixtures and build a FaultScenario (parallel groups)."""
    root = repo_root or _repo_root()
    os.makedirs(work_dir, exist_ok=True)
    faults: List[List[Fault]] = [[]]
    kinds: List[str] = []

    for i, rel in enumerate(fixture_rels):
        src = root / rel
        if not src.is_file():
            raise FileNotFoundError(f"inject fixture missing: {src}")
        content = src.read_text(encoding="utf-8")
        doc = yaml.safe_load(content)
        if not isinstance(doc, dict):
            raise ValueError(f"inject fixture is not a mapping: {src}")
        kind = doc.get("kind")
        if not kind:
            raise ValueError(f"inject fixture missing kind: {src}")
        spec = doc.get("spec") or {}
        if not isinstance(spec, dict):
            raise ValueError(f"inject fixture spec must be a mapping: {src}")

        # Keep Chaos Mesh CR as-is for dry-run / smoke (standalone PodChaos needs duration).
        dest = os.path.join(work_dir, f"{kind}.yaml" if i == 0 else f"{kind}_{i}.yaml")
        write_file(dest, content)
        write_file(os.path.join(work_dir, f"code_inject_{i}_source.txt"), rel)

        # Research-only: when these params are later embedded into a Chaos Mesh
        # Workflow template, admission rejects chaos.spec.duration (use Template
        # deadline instead). Do not change upstream plan2workflow / experimenter;
        # strip here so inject=code does not hang in experiment_runner.
        # https://chaos-mesh.org/docs/create-chaos-mesh-workflow/
        params = dict(spec)
        params.pop("duration", None)

        faults[0].append(
            Fault(
                name=str(kind),
                name_id=i,
                params=params,
            )
        )
        kinds.append(str(kind))

    scenario = FaultScenario(
        event=f"code_inject fixed faults: {', '.join(kinds)}",
        faults=faults,
        description=(
            f"Fixed inject fixture (slots.inject=code). sources={fixture_rels}. "
            f"Replaces: {', '.join(REPLACED_OFFICIAL_AGENTS)}."
        ),
    )
    save_json(
        os.path.join(work_dir, "code_inject_meta.json"),
        {
            "slot": "inject",
            "backend": "code",
            "fixtures": fixture_rels,
            "replaces_official_agents": REPLACED_OFFICIAL_AGENTS,
        },
    )
    return scenario
