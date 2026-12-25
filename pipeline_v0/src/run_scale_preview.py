"""Offline preview: 5 scale cases × 2 model policies (no API/K8s/Docker).

Writes sandbox/<trial_id>/ metadata, CLI argv, request JSON, manifest inspection.
Optional --mock-logs creates synthetic cycle logs for export CLI tests.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from pipeline_v0.src.scale_policy import POLICIES, build_c0_request_preview, build_run_c0_cli_argv
from pipeline_v0.src.scale_project import (
    CASES,
    SCALE_CASE_IDS,
    project_path_for_case,
    static_inspect_case,
)
from pipeline_v0.src.trial_log_extract import write_mock_cycle_logs

ROOT = Path(__file__).resolve().parents[2]


def write_trial_preview(
    *,
    trial_id: str,
    case_id: str,
    policy_id: str,
    sandbox_root: Path,
    mock_logs: bool = False,
) -> Path:
    if case_id not in CASES:
        raise ValueError(f"unknown case: {case_id}")
    if policy_id not in POLICIES:
        raise ValueError(f"unknown policy: {policy_id}")
    policy = POLICIES[policy_id]
    project_path = project_path_for_case(case_id)
    out_dir = sandbox_root / trial_id
    out_dir.mkdir(parents=True, exist_ok=True)

    inspection = static_inspect_case(case_id)
    (out_dir / "manifest_inspection.json").write_text(
        json.dumps(inspection, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    rel_out = f"sandbox/{trial_id}"
    argv = build_run_c0_cli_argv(out_dir=rel_out, project_path=project_path, policy=policy)
    (out_dir / "c0_command.json").write_text(
        json.dumps({"argv": argv, "shell": " ".join(argv)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    request = build_c0_request_preview(project_path=project_path, policy=policy)
    (out_dir / "c0_request.json").write_text(
        json.dumps(request, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    meta = {
        "trial_id": trial_id,
        "case_id": case_id,
        "policy_id": policy_id,
        "policy_label_ja": policy.label_ja,
        "project_path": project_path,
        "created_ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": "preview_only",
        "execute_c0": False,
        "note": (
            "実機 C0 は run_c0_official を手動で起動すること。"
            "プレビューではクラスタ操作・有料 API を行わない。"
        ),
        "manifest_inspection_ok": inspection.get("ok"),
        "compare_purpose_ja": CASES[case_id].compare_purpose_ja,
    }
    (out_dir / "scale_trial.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (out_dir / "scale_trial_README_ja.md").write_text(
        _trial_readme_short(meta, inspection),
        encoding="utf-8",
    )

    if mock_logs:
        write_mock_cycle_logs(
            trial_dir=out_dir,
            trial_id=trial_id,
            case_id=case_id,
            policy_id=policy_id,
            succeed=True,
        )

    return out_dir


def _trial_readme_short(meta: dict, inspection: dict) -> str:
    return (
        f"# 規模拡大試行プレビュー: {meta['trial_id']}\n\n"
        f"- ケース: `{meta['case_id']}`\n"
        f"- モデル方針: {meta['policy_label_ja']}\n"
        f"- project_path: `{meta['project_path']}`\n"
        f"- マニフェスト静的検査: {'OK' if inspection.get('ok') else 'NG'}\n"
        f"- 実行: **未実施（プレビューのみ）**\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Scale expansion experiment preview (offline)")
    parser.add_argument("--sandbox", default="sandbox", help="Sandbox root (default sandbox/)")
    parser.add_argument("--case", choices=list(SCALE_CASE_IDS))
    parser.add_argument(
        "--policy",
        choices=list(POLICIES.keys()),
        help="all_engine_gpt4o | hypothesis7_mini_scrope_cascade",
    )
    parser.add_argument("--trial-id", help="Unique trial directory name under sandbox/")
    parser.add_argument(
        "--matrix",
        action="store_true",
        help="Write previews for all 5 cases × 2 policies",
    )
    parser.add_argument("--mock-logs", action="store_true", help="Synthetic logs for export tests")
    parser.add_argument("--list", action="store_true", help="Print case × policy matrix")
    args = parser.parse_args()

    if args.list:
        for cid in SCALE_CASE_IDS:
            for pid, pol in POLICIES.items():
                print(f"{cid}\t{pid}\t{pol.label_ja}")
        return

    sandbox = (ROOT / args.sandbox).resolve()
    if args.matrix:
        written = []
        ts = time.strftime("%Y%m%d", time.gmtime())
        for cid in SCALE_CASE_IDS:
            for pid in POLICIES:
                tid = f"scale_preview_{cid}_{pid}_{ts}"
                write_trial_preview(
                    trial_id=tid,
                    case_id=cid,
                    policy_id=pid,
                    sandbox_root=sandbox,
                    mock_logs=args.mock_logs,
                )
                written.append(tid)
        print(json.dumps({"written": written}, ensure_ascii=False, indent=2))
        return

    if not args.case or not args.policy or not args.trial_id:
        parser.error("--case, --policy, and --trial-id are required unless --matrix or --list")

    path = write_trial_preview(
        trial_id=args.trial_id,
        case_id=args.case,
        policy_id=args.policy,
        sandbox_root=sandbox,
        mock_logs=args.mock_logs,
    )
    print(json.dumps({"trial_dir": str(path)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()