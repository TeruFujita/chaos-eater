"""CLI: list trials under sandbox/ and export selected logs to CSV/ZIP (offline)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline_v0.src.trial_log_extract import (
    SANDBOX_ROOT,
    export_trial_zip,
    list_trials,
)

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(description="List/export scale experiment trial logs")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List trials")
    p_list.add_argument("--sandbox", default="sandbox")
    p_list.add_argument("--case")
    p_list.add_argument("--policy")
    p_list.add_argument("--json", action="store_true")

    p_export = sub.add_parser("export", help="Export one trial to ZIP")
    p_export.add_argument("--trial-id", required=True)
    p_export.add_argument("--sandbox", default="sandbox")
    p_export.add_argument("--out", required=True, help="Output .zip path")
    p_export.add_argument("--include-raw-prompts", action="store_true")
    p_export.add_argument(
        "--also-dir",
        metavar="DIR",
        help="Additionally unpack the same bundle to a directory (portable folder)",
    )

    args = parser.parse_args()
    sandbox = (ROOT / args.sandbox).resolve()

    if args.cmd == "list":
        trials = list_trials(sandbox, case_id=args.case, policy_id=args.policy)
        rows = [
            {
                "trial_id": t.trial_id,
                "case_id": t.case_id,
                "policy_id": t.policy_id,
                "status": t.status,
                "cycle_linkage": t.linkage,
                "has_cycle": t.cycle_dir is not None,
            }
            for t in trials
        ]
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            for r in rows:
                print(
                    f"{r['trial_id']}\t{r['status']}\t{r['case_id']}\t{r['policy_id']}\t{r['cycle_linkage']}"
                )
        return

    trials = list_trials(sandbox)
    match = [t for t in trials if t.trial_id == args.trial_id]
    if not match:
        raise SystemExit(f"trial not found: {args.trial_id}")
    out_zip = Path(args.out)
    export_trial_zip(
        match[0],
        out_zip,
        include_raw_prompts=args.include_raw_prompts,
    )
    result: dict = {"exported": str(out_zip), "trial_id": args.trial_id, "format": "chaos_eater_trial_bundle_v1"}
    if args.also_dir:
        import zipfile
        import shutil

        dir_path = Path(args.also_dir)
        if dir_path.exists():
            shutil.rmtree(dir_path)
        dir_path.mkdir(parents=True)
        with zipfile.ZipFile(out_zip, "r") as zf:
            zf.extractall(dir_path)
        result["also_dir"] = str(dir_path)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()