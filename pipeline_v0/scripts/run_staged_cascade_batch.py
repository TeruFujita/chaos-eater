#!/usr/bin/env python3
"""Batch C0 runs for staged cascade experiments E and F (see 2026-12-12 カスケード実験マップ).

E (段階2): hypothesis cascade + unittest 4o, scrope stays 4o (no scrope cascade).
F (段階4): E + scrope cascade.

Resumes: counts existing completed runs under sandbox/ for this stage.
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


def stage_prefix(stage: str) -> str:
    return "nginx_c0_staged_e" if stage.upper() == "E" else "nginx_c0_staged_f"


def list_out_dirs(stage: str) -> list[Path]:
    pref = stage_prefix(stage)
    return sorted((ROOT / "sandbox").glob(f"{pref}_r*"))


def count_completed(stage: str) -> int:
    n = 0
    for d in list_out_dirs(stage):
        summary = d / "summary.json"
        if not summary.is_file():
            continue
        try:
            if json.loads(summary.read_text(encoding="utf-8")).get("status") == "completed":
                n += 1
        except json.JSONDecodeError:
            pass
    return n


def next_attempt_index(stage: str) -> int:
    pref = stage_prefix(stage)
    mx = 0
    for d in list_out_dirs(stage):
        name = d.name
        if "_r" not in name:
            continue
        try:
            part = name.split("_r", 1)[1].split("_", 1)[0]
            mx = max(mx, int(part))
        except ValueError:
            pass
    return mx + 1


def log_line(batch_log: Path, msg: str) -> None:
    line = msg.strip() + "\n"
    batch_log.parent.mkdir(parents=True, exist_ok=True)
    with batch_log.open("a", encoding="utf-8") as f:
        f.write(line)
    print(line, end="")


def run_one(stage: str, out_dir: Path, scrope_cascade: bool) -> tuple[int, str]:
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
    parser.add_argument("stage", choices=("E", "F", "e", "f"))
    parser.add_argument("--target", type=int, default=5)
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=0,
        help="0 = unlimited tries until target completed (hard cap 40 new tries per invocation)",
    )
    parser.add_argument("--batch-dir", type=Path, default=None)
    args = parser.parse_args()
    stage = args.stage.upper()
    scrope = stage == "F"
    ts = datetime.now(timezone.utc).strftime("%Y%m%d")
    batch_dir = args.batch_dir or (ROOT / "sandbox" / f"staged_{stage}_batch_{ts}")
    batch_dir.mkdir(parents=True, exist_ok=True)
    batch_log = batch_dir / "batch.log"
    out_list = batch_dir / "out_dirs.txt"

    completed = count_completed(stage)
    log_line(batch_log, f"BATCH_START stage={stage} scrope_cascade={scrope} {utc_now()}")
    log_line(batch_log, f"TARGET={args.target} resumed_completed={completed}")

    new_tries = 0
    hard_cap = 40 if args.max_attempts == 0 else args.max_attempts
    while completed < args.target and new_tries < hard_cap:
        new_tries += 1
        attempt = next_attempt_index(stage)
        heal_log = batch_dir / f"heal_a{attempt}.json"
        log_line(
            batch_log,
            f"HEAL try={new_tries} attempt_id={attempt} completed={completed} {utc_now()}",
        )
        heal = heal_environment(root=ROOT, project_path=PROJECT, log_path=heal_log)
        heal_log.write_text(json.dumps(heal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        out_dir = ROOT / "sandbox" / f"{stage_prefix(stage)}_r{attempt}_{stamp}"
        log_line(batch_log, f"START attempt={attempt} {utc_now()} {out_dir.relative_to(ROOT)}")
        code, status = run_one(stage, out_dir, scrope_cascade=scrope)
        log_line(
            batch_log,
            f"END attempt={attempt} exit={code} status={status} {utc_now()} {out_dir.relative_to(ROOT)}",
        )
        with out_list.open("a", encoding="utf-8") as f:
            f.write(f"{attempt}\t{status}\t{out_dir}\n")
        if status == "completed" and code == 0:
            completed += 1
            log_line(batch_log, f"COMPLETED_COUNT {completed} {utc_now()}")

        if completed < args.target:
            time.sleep(5)

    ok = completed >= args.target
    log_line(
        batch_log,
        f"BATCH_DONE stage={stage} completed={completed} new_tries={new_tries} ok={ok} {utc_now()}",
    )
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()