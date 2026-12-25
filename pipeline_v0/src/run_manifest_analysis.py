"""CLI: manifest inventory + offline token-path documentation (no LLM).

  python3 -m pipeline_v0.src.run_manifest_analysis inventory --out manifest_inventory.csv
  python3 -m pipeline_v0.src.run_manifest_analysis token-path-doc
  python3 -m pipeline_v0.src.run_manifest_analysis compare-mock --out-dir /tmp/mock_analysis
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline_v0.src.manifest_inventory import write_manifest_inventory_csv as inv_write
from pipeline_v0.src.manifest_token_analysis import (
    TOKEN_PATH_DOC,
    aggregate_phase_agent_usage,
    build_manifest_comparison,
    csv_from_dicts,
    mock_cascade_expensive_fail,
    mock_usage_scenario_a_summary_loops_only,
    mock_usage_scenario_b_input_growth,
    summarize_trial_for_comparison,
)


def cmd_inventory(args: argparse.Namespace) -> None:
    rows = inv_write(Path(args.out), phase=args.phase)
    print(json.dumps({"rows": len(rows), "out": args.out}, ensure_ascii=False, indent=2))
    for r in rows:
        print(
            f"{r['config_id']}: files={r['manifest_file_count']} resources={r['k8s_resource_count']} "
            f"bytes={r['yaml_bytes_utf8_total']} ok={r['resource_count_matches_expected']}"
        )


def cmd_token_path_doc(_: argparse.Namespace) -> None:
    print(json.dumps({"token_paths": TOKEN_PATH_DOC}, ensure_ascii=False, indent=2))


def cmd_compare_mock(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Mock trials: pods-1 vs pods-3 usage pattern (scenario A split)
    t1 = summarize_trial_for_comparison(
        trial_id="mock_pod1",
        case_id="nginx",
        policy_id="all_engine_gpt4o",
        project_path="examples/nginx",
        usage_rows=mock_usage_scenario_a_summary_loops_only()[:2],
        status="completed",
    )
    t3 = summarize_trial_for_comparison(
        trial_id="mock_pod3",
        case_id="nginx-pods-3",
        policy_id="all_engine_gpt4o",
        project_path="examples/nginx-pods-3",
        usage_rows=mock_usage_scenario_a_summary_loops_only()[2:],
        status="completed",
    )
    summaries = [t1, t3]
    (out_dir / "mock_trial_summaries.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    phase_rows = aggregate_phase_agent_usage(
        mock_usage_scenario_a_summary_loops_only() + mock_usage_scenario_b_input_growth(),
        trial_id="mock_combined",
    )
    (out_dir / "phase_agent_usage.csv").write_text(
        csv_from_dicts(phase_rows), encoding="utf-8"
    )
    (out_dir / "manifest_comparison.csv").write_text(
        csv_from_dicts(build_manifest_comparison(summaries)), encoding="utf-8"
    )

    cascade = mock_cascade_expensive_fail()
    (out_dir / "cascade_mock.jsonl").write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in cascade) + "\n",
        encoding="utf-8",
    )

    readme = """第1段階 模擬分析出力（実測ではない）

- phase_agent_usage.csv … 工程×役割×モデル集計（模擬）
- manifest_comparison.csv … 同一方針内 1→3 の差（mock_pod3 − mock_pod1）
- mock_trial_summaries.json … 比較用メタ

観測例（評価用・テスト用）:
- 3個中1個消失でHTTP継続 → サービス継続・台数未復旧
- expensive_fail は escalate とは別集計

既存1 Pod完走ログが inventory と同型でない場合は参考比較のみ（再測定理由を inventory README 参照）。
"""
    (out_dir / "README_ja.txt").write_text(readme, encoding="utf-8")
    print(json.dumps({"out_dir": str(out_dir)}, ensure_ascii=False))


def main() -> None:
    p = argparse.ArgumentParser(description="Manifest inventory & token path analysis (offline)")
    sub = p.add_subparsers(dest="cmd", required=True)
    inv = sub.add_parser("inventory", help="Write manifest_inventory.csv for 1/3/5 pod configs")
    inv.add_argument("--out", default="manifest_inventory.csv")
    inv.add_argument(
        "--phase",
        choices=("phase1", "phase2", "all"),
        default="phase1",
        help="phase1=independent pods; phase2=nginx-scale-*; all=combined",
    )
    sub.add_parser("token-path-doc", help="Print token growth path documentation JSON")
    mock = sub.add_parser("compare-mock", help="Write mock phase_agent_usage + manifest_comparison")
    mock.add_argument("--out-dir", default="/tmp/ce_manifest_analysis_mock")
    args = p.parse_args()
    if args.cmd == "inventory":
        cmd_inventory(args)
    elif args.cmd == "token-path-doc":
        cmd_token_path_doc(args)
    elif args.cmd == "compare-mock":
        cmd_compare_mock(args)


if __name__ == "__main__":
    main()