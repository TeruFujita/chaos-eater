#!/usr/bin/env python3
"""Run staged E then F until each has 5 completed cycles; then summarize and git push MD."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BATCH = ROOT / "pipeline_v0/scripts/run_staged_cascade_batch.py"
FINALIZE = ROOT / "pipeline_v0/scripts/finalize_staged_ef_results.py"
LOG = ROOT / "sandbox/staged_EF_supervisor.log"
E_BATCH = ROOT / "sandbox/staged_E_batch_20261212"
F_BATCH = ROOT / "sandbox/staged_F_batch_20261212"

os.environ["PATH"] = os.pathsep.join(
    ["/home/bp23059/.local/bin", "/usr/local/bin", "/usr/bin", "/bin", os.environ.get("PATH", "")]
)
ENV = os.environ.copy()


def _load_batch_module():
    spec = importlib.util.spec_from_file_location("staged_batch", BATCH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def slog(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line)
    print(line, end="")


def pgrep_batch() -> bool:
    r = subprocess.run(
        ["pgrep", "-f", "run_staged_cascade_batch.py"],
        capture_output=True,
        text=True,
    )
    return r.returncode == 0


def wait_other_batch_idle() -> None:
    while pgrep_batch():
        slog("WAIT existing run_staged_cascade_batch.py")
        time.sleep(45)


def run_stage(stage: str, batch_dir: Path, batch_mod) -> None:
    while batch_mod.count_completed(stage) < 5:
        wait_other_batch_idle()
        c = batch_mod.count_completed(stage)
        slog(f"STAGE_{stage} completed={c}/5 starting batch")
        proc = subprocess.run(
            [sys.executable, str(BATCH), stage, "--batch-dir", str(batch_dir), "--max-attempts", "0"],
            cwd=str(ROOT),
            env=ENV,
        )
        c2 = batch_mod.count_completed(stage)
        slog(f"STAGE_{stage} batch exit={proc.returncode} completed={c2}")
        if c2 < 5:
            time.sleep(60)


def main() -> None:
    slog("SUPERVISOR_START")
    batch_mod = _load_batch_module()
    run_stage("E", E_BATCH, batch_mod)
    run_stage("F", F_BATCH, batch_mod)
    slog("FINALIZE")
    subprocess.run([sys.executable, str(FINALIZE)], cwd=str(ROOT), env=ENV, check=False)
    slog("GIT_COMMIT")
    subprocess.run(["git", "add", "research-project-handoff/experiments/"], cwd=str(ROOT), env=ENV)
    r = subprocess.run(
        ["git", "commit", "-m", "docs: 段階E・F完走結果とカスケード調査を追記"],
        cwd=str(ROOT),
        env=ENV,
    )
    if r.returncode == 0:
        subprocess.run(["git", "push", "origin", "HEAD"], cwd=str(ROOT), env=ENV)
        slog("GIT_PUSH_OK")
    else:
        slog("GIT_COMMIT_SKIP nothing to commit or failed")
    slog("SUPERVISOR_DONE")


if __name__ == "__main__":
    main()