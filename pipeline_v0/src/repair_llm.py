"""Call a Large LLM to propose K8s YAML modifications on verify NG only.

Never load a golden patched manifest from fixtures (no cheating).
Token/message logging mirrors C0 AgentLogger / LoggingCallback shape.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from pipeline_v0.src.k8s_ops import run_kubectl


SYS = """You are a professional Kubernetes engineer.
Given manifests and a failed chaos/verify log, propose YAML modifications that improve
resiliency so the workload recovers after pod kill.
Rules:
- Output a single JSON object only.
- Schema: {"modified_k8s_yamls":[{"mod_type":"create"|"replace"|"delete","fname":"relative/path.yaml","code":"...yaml..."}]}
- Prefer create/replace over delete when possible.
- Do not invent unrelated services.
- Keep Service selectors consistent with Pod/Deployment labels.
"""


def _read_example_yamls(root: Path, example_dir: str) -> str:
    parts: list[str] = []
    d = root / example_dir
    for path in sorted(d.glob("*.yaml")):
        if path.name == "skaffold.yaml":
            continue
        parts.append(
            f"### {path.relative_to(root)}\n```yaml\n{path.read_text(encoding='utf-8')}\n```\n"
        )
    return "\n".join(parts)


def repair(
    config: dict[str, Any],
    fail_log: str,
    *,
    execute: bool = False,
    root: Path | None = None,
    work_dir: Path | None = None,
    cycle_dir: Path | None = None,
) -> dict[str, Any]:
    repair_cfg = config.get("repair") or {}
    if not repair_cfg.get("enabled", True):
        return {"status": "skipped", "reason": "repair disabled", "llm_calls": 0}
    if (repair_cfg.get("model_size") or "large").lower() != "large":
        raise ValueError("v0 main path: repair must be Large LLM only (cascade is optional later)")
    model = (
        repair_cfg.get("model_name")
        or os.getenv("PIPELINE_V0_REPAIR_MODEL")
        or "openai/gpt-4o-2024-08-06"
    )
    if not execute:
        return {
            "status": "dry-run",
            "agent": repair_cfg.get("agent"),
            "model_size": "large",
            "model_name": model,
            "fail_log_preview": fail_log[:200],
            "llm_calls": 0,
            "note": "Will call Large LLM; must not hardcode replicas/Deployment YAML.",
        }

    if root is None:
        root = Path(__file__).resolve().parents[2]
    example_dir = config.get("example_dir") or "examples/nginx"
    if work_dir is None:
        stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
        work_dir = root / "pipeline_v0" / "results" / f"repair_work_{stamp}"
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    src = root / example_dir
    for path in src.glob("*.yaml"):
        if path.name == "skaffold.yaml":
            continue
        shutil.copy2(path, work_dir / path.name)

    manifests = _read_example_yamls(root, example_dir)
    user = (
        f"# Current manifests\n{manifests}\n\n"
        f"# Verify / chaos failure log\n```\n{fail_log[:4000]}\n```\n\n"
        "Propose modified_k8s_yamls JSON to make the app resilient to pod kill."
    )

    from chaos_eater.utils.llms import AgentLogger, LoggingCallback, load_llm

    llm = load_llm(model_name=model, temperature=0.0, seed=42)
    agent_name = "improvement_0"
    cb = LoggingCallback(agent_name=agent_name, llm=llm, streaming=True)

    log_path = None
    agent_logger = None
    if cycle_dir is not None:
        log_path = str(Path(cycle_dir) / "logs" / "agent_log.jsonl")
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        agent_logger = AgentLogger(llm=llm, log_path=log_path)

    # Prefer callback-bound invoke when supported; fall back to plain invoke + tiktoken-ish via cb hooks.
    try:
        bound = llm.with_config(callbacks=[cb])
        resp = bound.invoke([("system", SYS), ("human", user)])
    except Exception:
        resp = llm.invoke([("system", SYS), ("human", user)], config={"callbacks": [cb]})

    content = resp.content if hasattr(resp, "content") else str(resp)
    if isinstance(content, list):
        content = "".join(str(x) for x in content)
    text = str(content).strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()

    usage = {
        "input_tokens": int(cb.token_usage.input_tokens or 0),
        "output_tokens": int(cb.token_usage.output_tokens or 0),
        "total_tokens": int(cb.token_usage.total_tokens or 0),
    }
    # If callback did not fill (some providers), estimate from lengths via tiktoken when possible
    if usage["total_tokens"] == 0:
        try:
            import tiktoken

            enc = tiktoken.encoding_for_model(model.split("/", 1)[-1])
        except Exception:
            try:
                import tiktoken

                enc = tiktoken.get_encoding("o200k_base")
            except Exception:
                enc = None
        if enc is not None:
            usage["input_tokens"] = len(enc.encode(SYS + "\n" + user))
            usage["output_tokens"] = len(enc.encode(text))
            usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]

    if agent_logger is not None:
        from chaos_eater.utils.llms import LLMLog, TokenUsage

        agent_logger.add_log(
            "improvement",
            LLMLog(
                agent_name=agent_name,
                token_usage=TokenUsage(
                    input_tokens=usage["input_tokens"],
                    output_tokens=usage["output_tokens"],
                    total_tokens=usage["total_tokens"],
                ),
                message_history=[
                    [f"System: {SYS}", f"Human: {user}"],
                    text,
                ],
            ),
        )

    data = json.loads(text)
    mods = data.get("modified_k8s_yamls") or data.get("modifications") or []
    if not isinstance(mods, list) or not mods:
        return {
            "status": "error",
            "reason": "LLM returned no modifications",
            "raw": text[:2000],
            "llm_calls": 1,
            "model_name": model,
            "token_usage": usage,
            "work_dir": str(work_dir),
        }

    applied: list[dict[str, Any]] = []
    for mod in mods:
        mod_type = mod.get("mod_type")
        fname = Path(mod.get("fname") or "mod.yaml").name
        target = work_dir / fname
        if mod_type in ("create", "replace"):
            target.write_text(mod.get("code") or "", encoding="utf-8")
            proc = run_kubectl(["apply", "-f", str(target)], check=False)
            applied.append(
                {
                    "mod_type": mod_type,
                    "fname": fname,
                    "rc": proc.returncode,
                    "out": ((proc.stdout or "") + (proc.stderr or ""))[:500],
                }
            )
        elif mod_type == "delete":
            proc = run_kubectl(
                ["delete", "-f", str(target), "--ignore-not-found"], check=False
            )
            applied.append({"mod_type": mod_type, "fname": fname, "rc": proc.returncode})

    time.sleep(8)
    result = {
        "status": "ok",
        "model_name": model,
        "model_size": "large",
        "llm_calls": 1,
        "token_usage": usage,
        "work_dir": str(work_dir),
        "applied": applied,
        "mod_count": len(mods),
        "raw": text,
        "parsed": data,
    }
    (work_dir / "repair_response.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if cycle_dir is not None:
        from pipeline_v0.src.c0_compat_log import write_json

        write_json(Path(cycle_dir) / "improvement" / "improvment0.json", result)
    return result
