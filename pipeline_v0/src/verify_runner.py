"""Run fixed verify scripts (LLM=None).

This is the code backend for the research slot ``verify`` (調べる).
Official LLM agents replaced when slots.verify=code are listed in slots.PAPER_SLOT_MAP.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any


def run_verifies(root: Path, config: dict[str, Any]) -> dict[str, Any]:
    scripts = config.get("verify") or []
    if not scripts:
        return {
            "status": "error",
            "ok": False,
            "llm_calls": 0,
            "error": "config.verify is empty",
            "results": [],
        }
    results: list[dict[str, Any]] = []
    all_ok = True
    for rel in scripts:
        path = root / rel
        if not path.is_file():
            return {
                "status": "error",
                "ok": False,
                "llm_calls": 0,
                "error": f"verify script missing: {path}",
                "results": results,
            }
        try:
            proc = subprocess.run(
                [sys.executable, str(path)],
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired as exc:
            return {
                "status": "error",
                "ok": False,
                "llm_calls": 0,
                "error": f"verify timeout: {rel}: {exc}",
                "results": results,
            }
        except OSError as exc:
            return {
                "status": "error",
                "ok": False,
                "llm_calls": 0,
                "error": f"verify OS error: {rel}: {exc}",
                "results": results,
            }
        ok = proc.returncode == 0
        all_ok = all_ok and ok
        results.append(
            {
                "script": rel,
                "ok": ok,
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[-2000:],
                "stderr": (proc.stderr or "")[-1000:],
            }
        )
    return {
        "status": "pass" if all_ok else "fail",
        "ok": all_ok,
        "results": results,
        "llm_calls": 0,
    }
