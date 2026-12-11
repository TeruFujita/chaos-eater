"""Code backend for the research slot ``repair`` (直し) inside official ChaosEater.

When slots.repair=code, ReconfigurationAgent (LLM) is skipped. Fixture K8s YAML
is returned as modified_k8s_yamls so the official improvement loop can deploy
and re-run experiments.

Standalone / research only — does not change Chaos Mesh Workflow rules.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..preprocessing.preprocessor import ProcessedData
from ..utils.functions import write_file, save_json


REPLACED_OFFICIAL_AGENTS = [
    "ReconfigurationAgent",
]

DEFAULT_NGINX_REPAIR_FIXTURES = [
    "pipeline_v0/fixtures/nginx/repair/pod_to_deployment_replicas3.yaml",
]

DEFAULT_NGINX_PLUS_REPAIR_FIXTURES = [
    "pipeline_v0/fixtures/nginx-plus/repair/scale_frontend_replicas4.yaml",
]


def _repo_root() -> Path:
    # chaos_eater/improvement/this_file.py → repo root
    return Path(__file__).resolve().parents[2]


def resolve_repair_fixtures(
    project_path: Optional[str],
    repair_fixtures: Optional[List[str]] = None,
) -> List[str]:
    if repair_fixtures:
        return list(repair_fixtures)
    pp = (project_path or "").replace("\\", "/")
    if "nginx-plus" in pp:
        return list(DEFAULT_NGINX_PLUS_REPAIR_FIXTURES)
    if "nginx" in pp:
        return list(DEFAULT_NGINX_REPAIR_FIXTURES)
    raise ValueError(
        "slots.repair=code needs repair_fixtures, or project_path containing 'nginx' "
        f"(got project_path={project_path!r})"
    )


def _pick_replace_fname(input_data: ProcessedData) -> str:
    """Prefer the nginx Pod manifest path used in examples/nginx."""
    fnames = [y.fname for y in (input_data.k8s_yamls or [])]
    for pref in ("nginx/pod.yaml", "pod.yaml"):
        for fname in fnames:
            if fname.replace("\\", "/").endswith(pref):
                return fname
    if fnames:
        return fnames[0]
    return "nginx/pod.yaml"


def build_reconfiguration_from_fixtures(
    *,
    work_dir: str,
    input_data: ProcessedData,
    fixture_rels: List[str],
    reconfig_history: Optional[List[Any]] = None,
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build ReconfigurationAgent-compatible mod_k8s_yamls dict (0 LLM tokens)."""
    root = repo_root or _repo_root()
    os.makedirs(work_dir, exist_ok=True)
    history_len = len(reconfig_history or [])

    # One static repair step for ablation. Further loops need more fixtures or LLM.
    if history_len >= len(fixture_rels):
        raise RuntimeError(
            "CODE_REPAIR_EXHAUSTED: no further repair fixtures for "
            f"reconfig_history={history_len} fixtures={fixture_rels}. "
            "Use slots.repair=llm for additional improvement loops."
        )

    rel = fixture_rels[history_len]
    src = root / rel
    if not src.is_file():
        raise FileNotFoundError(f"repair fixture missing: {src}")
    content = src.read_text(encoding="utf-8")
    replace_fname = _pick_replace_fname(input_data)

    dest = os.path.join(work_dir, f"code_repair_{history_len}_{src.name}")
    write_file(dest, content)
    write_file(os.path.join(work_dir, f"code_repair_{history_len}_source.txt"), rel)

    mod: Dict[str, Any] = {
        "thought": (
            f"slots.repair=code: apply fixture {rel} as replace of {replace_fname} "
            f"(replaces {', '.join(REPLACED_OFFICIAL_AGENTS)}; LLM tokens=0)."
        ),
        "modified_k8s_yamls": [
            {
                "mod_type": "replace",
                "fname": replace_fname,
                "explanation": (
                    "Fixed repair fixture (research slot). Typical nginx resilience fix: "
                    "replace single Pod (restartPolicy Never) with Deployment replicas=3."
                ),
                "code": content,
            }
        ],
    }
    save_json(
        os.path.join(work_dir, "code_repair_meta.json"),
        {
            "slot": "repair",
            "backend": "code",
            "fixtures": fixture_rels,
            "applied_fixture": rel,
            "replace_fname": replace_fname,
            "reconfig_index": history_len,
            "replaces_official_agents": REPLACED_OFFICIAL_AGENTS,
        },
    )
    return mod
