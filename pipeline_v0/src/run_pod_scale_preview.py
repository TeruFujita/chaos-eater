"""Phase-1 preview: nginx-pods-3 / nginx-pods-5 × 2 model policies (offline only)."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from pipeline_v0.src.pod_scale_project import (
    EVALUATION_EXAMPLES_JA,
    POD_CASES,
    POD_PHASE1_CASE_IDS,
    project_path_for_pod_case,
    static_inspect_pod_case,
)
from pipeline_v0.src.scale_policy import POLICIES, build_c0_request_preview, build_run_c0_cli_argv
from pipeline_v0.src.manifest_inventory import build_inventory_row, write_manifest_inventory_csv
from pipeline_v0.src.trial_log_extract import write_mock_cycle_logs

ROOT = Path(__file__).resolve().parents[2]


def write_pod_trial_preview(
    *,
    trial_id: str,
    case_id: str,
    policy_id: str,
    sandbox_root: Path,
    mock_logs: bool = False,
) -> Path:
    if case_id not in POD_CASES:
        raise ValueError(f"unknown pod case: {case_id}")
    if policy_id not in POLICIES:
        raise ValueError(f"unknown policy: {policy_id}")
    policy = POLICIES[policy_id]
    project_path = project_path_for_pod_case(case_id)
    out_dir = sandbox_root / trial_id
    out_dir.mkdir(parents=True, exist_ok=True)

    inspection = static_inspect_pod_case(case_id)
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

    spec = POD_CASES[case_id]
    inv_cfg_id = {"nginx-pods-3": "nginx_pods_3", "nginx-pods-5": "nginx_pods_5"}[case_id]
    inv_row = build_inventory_row(project_path, inv_cfg_id, spec.pod_count)
    (out_dir / "manifest_inventory_row.json").write_text(
        json.dumps(inv_row, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    meta = {
        "trial_id": trial_id,
        "case_id": case_id,
        "policy_id": policy_id,
        "policy_label_ja": policy.label_ja,
        "project_path": project_path,
        "phase": "independent_pods_phase1_dec2025",
        "pod_count": spec.pod_count,
        "manifest_input_bytes": inspection.get("manifest_input_bytes"),
        "created_ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": "preview_only",
        "execute_c0": False,
        "reference_note_ja": "既存 examples/nginx 単体Pod完走系列とは初期マニフェストが異なるため参考比較",
        "manifest_inspection_ok": inspection.get("ok"),
        "compare_purpose_ja": spec.compare_purpose_ja,
    }
    (out_dir / "scale_trial.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    readme_lines = [
        f"# 第1段階（独立Pod）プレビュー: {trial_id}",
        "",
        f"- ケース: `{case_id}`（Pod {spec.pod_count} 個 + Service 1）",
        f"- モデル方針: {policy.label_ja}",
        f"- project_path: `{project_path}`",
        f"- マニフェスト静的検査: {'OK' if inspection.get('ok') else 'NG'}",
        f"- 入力YAML合計: {inspection.get('manifest_input_bytes')} bytes",
        "- 実行: **未実施（プレビューのみ）**",
        "",
        "## 観測・集計上の注意",
    ]
    readme_lines.extend(f"- {line}" for line in EVALUATION_EXAMPLES_JA)
    (out_dir / "scale_trial_README_ja.md").write_text("\n".join(readme_lines) + "\n", encoding="utf-8")

    if mock_logs:
        write_mock_cycle_logs(
            trial_dir=out_dir,
            trial_id=trial_id,
            case_id=case_id,
            policy_id=policy_id,
            succeed=True,
        )

    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Independent Pod phase-1 preview (offline)")
    parser.add_argument("--sandbox", default="sandbox")
    parser.add_argument("--case", choices=list(POD_PHASE1_CASE_IDS))
    parser.add_argument("--policy", choices=list(POLICIES.keys()))
    parser.add_argument("--trial-id")
    parser.add_argument("--matrix", action="store_true", help="4 previews: pods-3/5 × 2 policies")
    parser.add_argument("--mock-logs", action="store_true")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()

    if args.list:
        for cid in POD_PHASE1_CASE_IDS:
            for pid, pol in POLICIES.items():
                print(f"{cid}\t{pid}\t{pol.label_ja}")
        return

    sandbox = (ROOT / args.sandbox).resolve()
    if args.matrix:
        ts = time.strftime("%Y%m%d", time.gmtime())
        written = []
        for cid in POD_PHASE1_CASE_IDS:
            for pid in POLICIES:
                tid = f"pods_preview_{cid}_{pid}_{ts}"
                write_pod_trial_preview(
                    trial_id=tid,
                    case_id=cid,
                    policy_id=pid,
                    sandbox_root=sandbox,
                    mock_logs=args.mock_logs,
                )
                written.append(tid)
        inv_path = sandbox / f"manifest_inventory_{ts}.csv"
        write_manifest_inventory_csv(inv_path)
        print(
            json.dumps(
                {"written": written, "count": len(written), "manifest_inventory": str(inv_path)},
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if not args.case or not args.policy or not args.trial_id:
        parser.error("--case, --policy, --trial-id required unless --matrix or --list")

    path = write_pod_trial_preview(
        trial_id=args.trial_id,
        case_id=args.case,
        policy_id=args.policy,
        sandbox_root=sandbox,
        mock_logs=args.mock_logs,
    )
    print(json.dumps({"trial_dir": str(path)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()