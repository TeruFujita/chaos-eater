"""Portable trial log bundle — export manifest and re-analysis without ChaosEater API/sandbox.

Bundle layout (ZIP or directory):
  bundle_manifest.json   … schema, trial meta, pricing, column definitions
  README_ja.txt
  runs.csv / usage.csv / cascade.csv / progress.csv
  source/                … copies of json/jsonl used to regenerate CSVs
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any, BinaryIO, Iterator

BUNDLE_FORMAT_ID = "chaos_eater_trial_bundle"
BUNDLE_FORMAT_VERSION = 1

# Column definitions for tools in other environments (no repo required).
CSV_SCHEMAS: dict[str, list[dict[str, str]]] = {
    "runs.csv": [
        {"name": "trial_id", "description": "試行識別子（照合キー）"},
        {"name": "case_id", "description": "examples/nginx-scale-* ケース名"},
        {"name": "policy_id", "description": "モデル方針ID"},
        {"name": "status", "description": "API/summary 上のステータス"},
        {"name": "completion_class", "description": "完走/失敗/未実行の区分（日本語ラベル）"},
        {"name": "cycle_linkage", "description": "cycle 解決方法（エクスポート時）"},
        {"name": "error", "description": "失敗時メッセージ。空欄=不明またはなし"},
        {"name": "job_id", "description": "公式 API job_id"},
    ],
    "usage.csv": [
        {"name": "trial_id", "description": "試行識別子"},
        {"name": "phase", "description": "CE フェーズ"},
        {"name": "agent_name", "description": "エージェント名（ログ上の文字列）"},
        {"name": "model_name", "description": "モデル。欠損は空欄（補完しない）"},
        {"name": "input_tokens", "description": "入力トークン（add_log 1行分）"},
        {"name": "output_tokens", "description": "出力トークン"},
        {"name": "estimated_cost_usd", "description": "固定単価による推定。歴史比較用"},
        {"name": "row_note", "description": "missing_token_usage 等"},
    ],
    "cascade.csv": [
        {"name": "action", "description": "cheap_ok / escalate / expensive_ok 等"},
        {"name": "agent", "description": "cascade 対象エージェント"},
        {"name": "task_id", "description": "将来の追跡用（無い場合は空欄）"},
        {"name": "attempt_id", "description": "同一タスク内の試行"},
    ],
    "progress.csv": [
        {"name": "seq", "description": "c0_job_status.jsonl 行番号"},
        {"name": "current_phase", "description": "停止・遷移時のフェーズ"},
        {"name": "current_agent", "description": "停止・遷移時のエージェント"},
    ],
}

DEFAULT_PRICING_PER_MILLION: dict[str, dict[str, Any]] = {
    "openai/gpt-4o-2024-08-06": {"input": 2.50, "output": 10.00, "source": "researcher_fixed_2026"},
    "openai/gpt-4o-mini-2024-07-18": {"input": 0.15, "output": 0.60, "source": "researcher_fixed_2026"},
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_zip_member(zf: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        return zf.read(name)
    except KeyError:
        return None


def iter_add_log_lines_from_text(text: str) -> Iterator[dict[str, Any]]:
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "add_log":
            yield ev


def estimate_cost_usd(
    model: str,
    input_tokens: Any,
    output_tokens: Any,
    pricing: dict[str, dict[str, Any]] | None = None,
) -> str:
    pricing = pricing or DEFAULT_PRICING_PER_MILLION
    if model not in pricing:
        return ""
    if input_tokens in ("", None) or output_tokens in ("", None):
        return ""
    try:
        inp = int(input_tokens)
        out = int(output_tokens)
    except (TypeError, ValueError):
        return ""
    p = pricing[model]
    est = (inp * float(p["input"]) + out * float(p["output"])) / 1_000_000
    return f"{est:.8f}"


def build_usage_rows_from_agent_log_text(
    text: str,
    trial_id: str,
    pricing: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ev in iter_add_log_lines_from_text(text):
        log = ev.get("log") or {}
        usage = log.get("token_usage") or {}
        inp = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        model = str(log.get("model_name") or "")
        row = {
            "trial_id": trial_id,
            "phase": ev.get("phase", ""),
            "agent_name": log.get("agent_name", ""),
            "model_name": model,
            "input_tokens": inp if inp is not None else "",
            "output_tokens": out_tok if out_tok is not None else "",
            "row_note": "" if inp is not None and out_tok is not None else "missing_token_usage",
            "estimated_cost_usd": "",
            "pricing_note": "historical_estimate_researcher_fixed_2026",
        }
        row["estimated_cost_usd"] = estimate_cost_usd(model, row["input_tokens"], row["output_tokens"], pricing)
        rows.append(row)
    return rows


def build_cascade_rows_from_text(text: str, trial_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        rows.append(
            {
                "trial_id": trial_id,
                "phase": ev.get("phase", ""),
                "agent": ev.get("agent", ""),
                "action": ev.get("action", ""),
                "criterion": ev.get("criterion", ""),
                "reason": ev.get("reason", ""),
                "from_model": ev.get("from_model", ""),
                "to_model": ev.get("to_model", ""),
                "ts": ev.get("ts", ""),
                "task_id": ev.get("task_id", ""),
                    "attempt_id": ev.get("attempt_id", ""),
                    "note": (
                        "cheap_ok=mini採用; escalate=上位へ; expensive_ok=上位採用; "
                        "expensive_fail=昇格後失敗（別集計）"
                    ),
            }
        )
    return rows


def build_progress_rows_from_text(text: str, trial_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i, line in enumerate(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        rows.append(
            {
                "trial_id": trial_id,
                "seq": i,
                "status": ev.get("status", ""),
                "current_phase": ev.get("current_phase", ""),
                "current_agent": ev.get("current_agent", ""),
                "ts": ev.get("ts", ""),
            }
        )
    return rows


def csv_from_dicts(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    return buf.getvalue()


def parse_csv_text(text: str) -> list[dict[str, str]]:
    if not text.strip():
        return []
    buf = io.StringIO(text)
    return list(csv.DictReader(buf))


class TrialBundle:
    """In-memory view of an exported bundle (directory or extracted)."""

    def __init__(self, root: Path, manifest: dict[str, Any]):
        self.root = root
        self.manifest = manifest

    @property
    def trial_id(self) -> str:
        return str(self.manifest.get("trial_id") or self.manifest.get("trial", {}).get("trial_id") or "")

    def read_text(self, rel: str) -> str | None:
        p = self.root / rel
        if p.is_file():
            return p.read_text(encoding="utf-8")
        return None

    @classmethod
    def open_directory(cls, path: Path) -> TrialBundle:
        path = path.resolve()
        manifest_path = path / "bundle_manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"not a bundle directory: missing {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        return cls(path, manifest)

class ZipTrialBundle(TrialBundle):
    def __init__(self, zip_path: Path, manifest: dict[str, Any]):
        super().__init__(zip_path, manifest)
        self.zip_path = zip_path

    @classmethod
    def open_zip(cls, path: Path) -> ZipTrialBundle:
        with zipfile.ZipFile(path, "r") as zf:
            raw = _read_zip_member(zf, "bundle_manifest.json")
            if raw is None:
                raise FileNotFoundError("ZIP missing bundle_manifest.json")
            manifest = json.loads(raw.decode("utf-8"))
        return cls(path, manifest)

    def read_text(self, rel: str) -> str | None:
        with zipfile.ZipFile(self.zip_path, "r") as zf:
            raw = _read_zip_member(zf, rel)
            if raw is None:
                return None
            return raw.decode("utf-8")


def make_bundle_manifest(
    *,
    trial_id: str,
    case_id: str | None,
    policy_id: str | None,
    status: str,
    completion_class: str,
    meta: dict[str, Any],
    files: list[dict[str, Any]],
    pricing: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pricing = pricing or DEFAULT_PRICING_PER_MILLION
    return {
        "format_id": BUNDLE_FORMAT_ID,
        "format_version": BUNDLE_FORMAT_VERSION,
        "exported_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "trial_id": trial_id,
        "trial": {
            "trial_id": trial_id,
            "case_id": case_id or "",
            "policy_id": policy_id or "",
            "status": status,
            "completion_class": completion_class,
            "created_ts_utc": meta.get("created_ts_utc", ""),
            "project_path": meta.get("project_path", ""),
            "policy_label_ja": meta.get("policy_label_ja", ""),
        },
        "pricing_per_million_tokens_usd": pricing,
        "pricing_note": "歴史比較用の固定単価。エクスポート後は manifest 内の表を用いて再計算可能。",
        "csv_schemas": CSV_SCHEMAS,
        "source_layout": {
            "agent_log.jsonl": "source/logs/agent_log.jsonl",
            "cascade_events.jsonl": "source/cascade_events.jsonl",
            "c0_job_status.jsonl": "source/c0_job_status.jsonl",
            "scale_trial.json": "source/scale_trial.json",
            "summary.json": "source/summary.json",
            "c0_request.json": "source/c0_request.json",
        },
        "reanalysis": {
            "command_example": "python3 analyze_trial_bundle.py --bundle <this.zip> summarize",
            "regenerate_csv": "python3 -m pipeline_v0.src.analyze_trial_bundle regenerate --bundle <this.zip>",
            "note": "別環境では ZIP のみと analyze_trial_bundle.py（stdlib のみ）で再集計可能",
        },
        "files": files,
    }


def analyze_bundle(bundle: TrialBundle) -> dict[str, Any]:
    """Portable summary for secondary analysis (no sandbox paths)."""
    trial_id = bundle.trial_id
    pricing = bundle.manifest.get("pricing_per_million_tokens_usd") or DEFAULT_PRICING_PER_MILLION

    usage_rows: list[dict[str, Any]] = []
    agent_log = bundle.read_text("source/logs/agent_log.jsonl")
    if agent_log:
        usage_rows = build_usage_rows_from_agent_log_text(agent_log, trial_id, pricing)
    elif bundle.read_text("usage.csv"):
        usage_rows = [
            {k: (v or "") for k, v in row.items()} for row in parse_csv_text(bundle.read_text("usage.csv") or "")
        ]

    cascade_rows: list[dict[str, Any]] = []
    cascade_text = bundle.read_text("source/cascade_events.jsonl")
    if cascade_text:
        cascade_rows = build_cascade_rows_from_text(cascade_text, trial_id)
    elif bundle.read_text("cascade.csv"):
        cascade_rows = [
            {k: (v or "") for k, v in row.items()} for row in parse_csv_text(bundle.read_text("cascade.csv") or "")
        ]

    total_cost = 0.0
    cost_known_rows = 0
    missing_token_rows = 0
    for r in usage_rows:
        if r.get("row_note") == "missing_token_usage":
            missing_token_rows += 1
        est = r.get("estimated_cost_usd")
        if est not in ("", None):
            try:
                total_cost += float(est)
                cost_known_rows += 1
            except ValueError:
                pass

    by_phase: dict[str, int] = {}
    by_agent: dict[str, int] = {}
    for r in usage_rows:
        by_phase[str(r.get("phase") or "")] = by_phase.get(str(r.get("phase") or ""), 0) + 1
        by_agent[str(r.get("agent_name") or "")] = by_agent.get(str(r.get("agent_name") or ""), 0) + 1

    cascade_actions: dict[str, int] = {}
    for r in cascade_rows:
        act = str(r.get("action") or "")
        cascade_actions[act] = cascade_actions.get(act, 0) + 1

    runs_csv = bundle.read_text("runs.csv")
    runs_row = parse_csv_text(runs_csv or "")[0] if runs_csv else {}

    return {
        "bundle_format": f"{BUNDLE_FORMAT_ID}_v{BUNDLE_FORMAT_VERSION}",
        "trial_id": trial_id,
        "trial_meta": bundle.manifest.get("trial", {}),
        "runs": runs_row,
        "usage": {
            "add_log_rows": len(usage_rows),
            "rows_with_cost_estimate": cost_known_rows,
            "rows_missing_tokens": missing_token_rows,
            "estimated_total_usd_historical": f"{total_cost:.8f}" if cost_known_rows else "",
            "total_cost_incomplete": cost_known_rows < len(usage_rows),
            "by_phase_row_count": by_phase,
            "by_agent_row_count": by_agent,
        },
        "cascade": {
            "event_rows": len(cascade_rows),
            "by_action": cascade_actions,
        },
        "notes": {
            "completion_vs_quality": "完走(completed)は品質合格を意味しない",
            "linearity": "複数試行の優劣は本サマリでは断定しない",
        },
    }