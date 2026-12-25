"""Re-analyze an exported trial bundle (ZIP or directory) — no API, no sandbox.

別環境では次のいずれかだけ持ち運べます:
  - エクスポート ZIP 一式
  - このファイル + trial_log_bundle.py（stdlib のみ）

例:
  python3 -m pipeline_v0.src.analyze_trial_bundle summarize --bundle trial.zip
  python3 -m pipeline_v0.src.analyze_trial_bundle regenerate --bundle trial.zip --out ./out
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline_v0.src.trial_log_bundle import (
    TrialBundle,
    analyze_bundle,
    csv_from_dicts,
)


def _open_bundle(path: Path) -> TrialBundle:
    path = path.resolve()
    if path.is_dir():
        return TrialBundle.open_directory(path)
    if path.suffix.lower() == ".zip" and path.is_file():
        from pipeline_v0.src.trial_log_bundle import ZipTrialBundle

        return ZipTrialBundle.open_zip(path)
    raise FileNotFoundError(f"expected directory or .zip: {path}")


def cmd_summarize(args: argparse.Namespace) -> None:
    bundle = _open_bundle(Path(args.bundle))
    summary = analyze_bundle(bundle)
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


def cmd_regenerate(args: argparse.Namespace) -> None:
    from pipeline_v0.src.trial_log_bundle import (
        DEFAULT_PRICING_PER_MILLION,
        build_cascade_rows_from_text,
        build_progress_rows_from_text,
        build_usage_rows_from_agent_log_text,
    )

    bundle = _open_bundle(Path(args.bundle))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    tid = bundle.trial_id
    pricing = bundle.manifest.get("pricing_per_million_tokens_usd") or DEFAULT_PRICING_PER_MILLION

    agent_log = bundle.read_text("source/logs/agent_log.jsonl") or ""
    usage_rows = build_usage_rows_from_agent_log_text(agent_log, tid, pricing) if agent_log else []
    cascade_rows = build_cascade_rows_from_text(
        bundle.read_text("source/cascade_events.jsonl") or "", tid
    )
    progress_rows = build_progress_rows_from_text(
        bundle.read_text("source/c0_job_status.jsonl") or "", tid
    )

    (out_dir / "usage_regenerated.csv").write_text(csv_from_dicts(usage_rows), encoding="utf-8")
    (out_dir / "cascade_regenerated.csv").write_text(csv_from_dicts(cascade_rows), encoding="utf-8")
    (out_dir / "progress_regenerated.csv").write_text(csv_from_dicts(progress_rows), encoding="utf-8")
    try:
        from pipeline_v0.src.manifest_token_analysis import aggregate_phase_agent_usage

        phase_rows = aggregate_phase_agent_usage(usage_rows, trial_id=tid, pricing=pricing)
        (out_dir / "phase_agent_usage.csv").write_text(
            csv_from_dicts(phase_rows), encoding="utf-8"
        )
    except Exception as exc:
        (out_dir / "phase_agent_usage.error.txt").write_text(str(exc), encoding="utf-8")
    summary = analyze_bundle(bundle)
    (out_dir / "summary_analysis.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"out_dir": str(out_dir), "usage_rows": len(usage_rows)}, ensure_ascii=False))


def cmd_validate(args: argparse.Namespace) -> None:
    bundle = _open_bundle(Path(args.bundle))
    m = bundle.manifest
    ok = m.get("format_id") == "chaos_eater_trial_bundle"
    ver = m.get("format_version")
    print(
        json.dumps(
            {
                "valid_format": ok,
                "format_version": ver,
                "trial_id": bundle.trial_id,
                "files_in_manifest": len(m.get("files") or []),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if not ok:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-analyze portable trial log bundle")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sum = sub.add_parser("summarize", help="JSON summary from bundle (portable)")
    p_sum.add_argument("--bundle", required=True, help="Path to .zip or unpacked directory")
    p_sum.add_argument("--out", help="Write summary JSON to file")

    p_reg = sub.add_parser("regenerate", help="Rebuild CSV from source/*.jsonl in bundle")
    p_reg.add_argument("--bundle", required=True)
    p_reg.add_argument("--out", required=True, help="Output directory")

    p_val = sub.add_parser("validate", help="Check bundle_manifest.json format")
    p_val.add_argument("--bundle", required=True)

    args = parser.parse_args()
    if args.cmd == "summarize":
        cmd_summarize(args)
    elif args.cmd == "regenerate":
        cmd_regenerate(args)
    elif args.cmd == "validate":
        cmd_validate(args)


if __name__ == "__main__":
    main()