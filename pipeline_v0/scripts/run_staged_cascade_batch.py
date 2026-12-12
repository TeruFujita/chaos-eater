#!/usr/bin/env python3
"""Batch C0 runs for staged cascade experiments E and F (see 2026-12-12 カスケード実験マップ).

E (段階2): hypothesis cascade + unittest 4o, scrope stays 4o (no scrope cascade).
F (段階4): E + scrope cascade.

Runs until TARGET completed cycles or MAX_ATTEMPTS tries. Heal + clear claim between attempts.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Agent / nohup shells often omit /usr/bin; heal and smoke need kubectl.
os.environ["PATH"] = os.pathsep.join(
    [
        "/home/bp23059/.local/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
        os.environ.get("PATH", ""),
    ]
)

from pipeline_v0.src.env_heal import heal_environment

SUBPROCESS_ENV = os.environ.copy()

MODEL = "openai/gpt-4o-2024-08-06"
MINI = "openai/gpt-4o-mini-2024-07-18"
PROJECT = "examples/nginx"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def log_line(batch_log: Path, msg: str) -> None:
    line = msg.strip() + "\n"
    batch_log.parent.mkdir(parents=True, exist_ok=True)
    with batch_log.open("a", encoding="utf-8") as f:
        f.write(line)
    print(line, end="")


def run_one(stage: str, attempt: int, out_dir: Path, scrope_cascade: bool) -> tuple[int, str]:
    cmd = [
        sys.executable,
        "-m",
        "pipeline_v0.src.run_c0_official",
        "--project-path",
        PROJECT,
        "--model",
        MODEL,
        "--phase-model",
        f"hypothesis={MINI}",
        "--cascade-hypothesis",
        "--cascade-cheap-model",
        MINI,
        "--cascade-expensive-model",
        MODEL,
        "--cascade-unittest-disabled",
        "--out-dir",
        str(out_dir),
    ]
    if scrope_cascade:
        cmd.append("--cascade-scrope-adjustment")
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=False, env=SUBPROCESS_ENV)
    status = "unknown"
    summary_path = out_dir / "summary.json"
    if summary_path.is_file():
        try:
            status = json.loads(summary_path.read_text(encoding="utf-8")).get("status", "unknown")
        except json.JSONDecodeError:
            status = "invalid_summary"
    return proc.returncode, str(status)


def main() -> None:
    parser = argparse.ArgumentParser(description="Staged cascade batch E or F")
    parser.add_argument(
        "stage",
        choices=("E", "F", "e", "f"),
        help="E=hyp+unittest4o, no scrope cascade; F=E+scrope cascade",
    )
    parser.add_argument("--target", type=int, default=5, help="Completed cycles to collect")
    parser.add_argument("--max-attempts", type=int, default=10, help="Max tries including failures")
    parser.add_argument(
        "--batch-dir",
        type=Path,
        default=None,
        help="Log directory under sandbox (default: sandbox/staged_EF_batch_<date>)",
    )
    args = parser.parse_args()
    stage = args.stage.upper()
    scrope = stage == "F"
    ts = datetime.now(timezone.utc).strftime("%Y%m%d")
    batch_dir = args.batch_dir or (ROOT / "sandbox" / f"staged_{stage}_batch_{ts}")
    batch_dir.mkdir(parents=True, exist_ok=True)
    batch_log = batch_dir / "batch.log"
    out_list = batch_dir / "out_dirs.txt"

    log_line(batch_log, f"BATCH_START stage={stage} scrope_cascade={scrope} {utc_now()}")
    log_line(batch_log, f"TARGET={args.target} MAX_ATTEMPTS={args.max_attempts}")

    completed = 0
    attempt = 0
    while completed < args.target and attempt < args.max_attempts:
        attempt += 1
        heal_log = batch_dir / f"heal_{attempt}.json"
        log_line(batch_log, f"HEAL attempt={attempt} completed={completed} {utc_now()}")
        heal = heal_environment(root=ROOT, project_path=PROJECT, log_path=heal_log)
        (batch_dir / f"heal_{attempt}.json").write_text(
            json.dumps(heal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        prefix = "nginx_c0_staged_e" if stage == "E" else "nginx_c0_staged_f"
        out_dir = ROOT / "sandbox" / f"{prefix}_r{attempt}_{stamp}"
        log_line(batch_log, f"START attempt={attempt} {utc_now()} {out_dir.relative_to(ROOT)}")
        code, status = run_one(stage, attempt, out_dir, scrope_cascade=scrope)
        log_line(
            batch_log,
            f"END attempt={attempt} exit={code} status={status} {utc_now()} {out_dir.relative_to(ROOT)}",
        )
        with out_list.open("a", encoding="utf-8") as f:
            f.write(f"{attempt}\t{status}\t{out_dir}\n")
        if status == "completed" and code == 0:
            completed += 1
            log_line(batch_log, f"COMPLETED_COUNT {completed} {utc_now()}")

        if completed < args.target and attempt < args.max_attempts:
            time.sleep(5)

    log_line(
        batch_log,
        f"BATCH_DONE stage={stage} completed={completed} attempts={attempt} {utc_now()}",
    )
    raise SystemExit(0 if completed >= args.target else 1)


if __name__ == "__main__":
    main()