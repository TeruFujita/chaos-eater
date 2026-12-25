"""Extract trial logs from on-disk artifacts (no API, no pickle).

Streaming-friendly writers; does not load full agent_log into memory for ZIP export.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from pipeline_v0.src.trial_log_bundle import (
    DEFAULT_PRICING_PER_MILLION,
    analyze_bundle,
    build_cascade_rows_from_text,
    build_progress_rows_from_text,
    build_usage_rows_from_agent_log_text,
    csv_from_dicts,
    make_bundle_manifest,
)
from pipeline_v0.src.trial_log_bundle import ZipTrialBundle

ROOT = Path(__file__).resolve().parents[2]
SANDBOX_ROOT = ROOT / "sandbox"

# Researcher-provided historical unit pricing (USD per 1M tokens) — estimate only.
PRICING_PER_MILLION = DEFAULT_PRICING_PER_MILLION

TRIAL_META_NAMES = ("scale_trial.json", "summary.json")


@dataclass
class TrialRecord:
    trial_id: str
    trial_dir: Path
    case_id: str | None
    policy_id: str | None
    status: str
    cycle_dir: Path | None
    linkage: str
    created_ts: str | None


def _safe_under_sandbox(path: Path) -> Path | None:
    try:
        resolved = path.resolve()
        root = SANDBOX_ROOT.resolve()
        if not str(resolved).startswith(str(root) + "/") and resolved != root:
            return None
        if path.is_symlink():
            return None
        return resolved
    except OSError:
        return None


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def resolve_cycle_dir(trial_dir: Path) -> tuple[Path | None, str]:
    """Resolve official cycle work_dir from trial artifacts; never follow symlinks."""
    trial_dir = _safe_under_sandbox(trial_dir) or trial_dir
    cycle_txt = trial_dir / "cycle_path.txt"
    if cycle_txt.is_file() and not cycle_txt.is_symlink():
        rel = cycle_txt.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        if rel:
            if not rel.startswith("/"):
                local = (trial_dir / rel).resolve()
                if local.is_dir() and not local.is_symlink():
                    return local, "cycle_path.txt:relative"
            cand = (ROOT / rel).resolve()
            safe = _safe_under_sandbox(cand)
            if safe and safe.is_dir():
                return safe, "cycle_path.txt"

    summary = read_json(trial_dir / "summary.json")
    if summary and summary.get("work_dir"):
        cand = (ROOT / str(summary["work_dir"])).resolve()
        safe = _safe_under_sandbox(cand)
        if safe and safe.is_dir():
            return safe, "summary.json.work_dir"

    # Nested cycle symlink/copy under trial (mock)
    mock = trial_dir / "cycle_mock"
    if mock.is_dir() and not mock.is_symlink():
        return mock, "cycle_mock"

    # Last status line
    status_path = trial_dir / "c0_job_status.jsonl"
    if status_path.is_file():
        last: dict[str, Any] | None = None
        for line in status_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                last = json.loads(line)
            except json.JSONDecodeError:
                continue
        if last and last.get("work_dir"):
            cand = (ROOT / str(last["work_dir"])).resolve()
            safe = _safe_under_sandbox(cand)
            if safe and safe.is_dir():
                return safe, "c0_job_status.jsonl"

    created = read_json(trial_dir / "c0_created.json")
    if created and created.get("work_dir"):
        cand = (ROOT / str(created["work_dir"])).resolve()
        safe = _safe_under_sandbox(cand)
        if safe and safe.is_dir():
            return safe, "c0_created.json.work_dir"

    return None, "unlinked"


def infer_trial_meta(trial_dir: Path) -> dict[str, Any]:
    scale = read_json(trial_dir / "scale_trial.json")
    if scale:
        return scale
    summary = read_json(trial_dir / "summary.json") or {}
    req = summary.get("request") or read_json(trial_dir / "c0_request.json") or {}
    return {
        "trial_id": trial_dir.name,
        "case_id": None,
        "policy_id": None,
        "project_path": req.get("project_path"),
        "summary_status": summary.get("status"),
    }


def list_trials(
    sandbox_root: Path | None = None,
    *,
    case_id: str | None = None,
    policy_id: str | None = None,
) -> list[TrialRecord]:
    root = sandbox_root or SANDBOX_ROOT
    if not root.is_dir():
        return []
    out: list[TrialRecord] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.is_symlink():
            continue
        meta = infer_trial_meta(child)
        cid = meta.get("case_id")
        pid = meta.get("policy_id")
        if case_id and cid != case_id:
            continue
        if policy_id and pid != policy_id:
            continue
        summary = read_json(child / "summary.json") or {}
        status = str(summary.get("status") or meta.get("summary_status") or "preview")
        if (child / "scale_trial.json").is_file() and status == "preview":
            status = "preview"
        cycle, link = resolve_cycle_dir(child)
        out.append(
            TrialRecord(
                trial_id=child.name,
                trial_dir=child,
                case_id=cid,
                policy_id=pid,
                status=status,
                cycle_dir=cycle,
                linkage=link,
                created_ts=meta.get("created_ts_utc"),
            )
        )
    return out


def iter_add_log_lines(log_path: Path) -> Iterator[dict[str, Any]]:
    with log_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "add_log":
                yield ev


def aggregate_usage_from_agent_log(log_path: Path) -> list[dict[str, Any]]:
    """One row per add_log line; flags rows with missing token fields."""
    rows: list[dict[str, Any]] = []
    for ev in iter_add_log_lines(log_path):
        log = ev.get("log") or {}
        usage = log.get("token_usage") or {}
        inp = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        model = log.get("model_name")
        rows.append(
            {
                "phase": ev.get("phase"),
                "agent_name": log.get("agent_name"),
                "model_name": model,
                "input_tokens": inp if inp is not None else "",
                "output_tokens": out_tok if out_tok is not None else "",
                "row_note": "" if inp is not None and out_tok is not None else "missing_token_usage",
            }
        )
    return rows


def estimate_cost_usd(model: str, input_tokens: Any, output_tokens: Any) -> str:
    if model not in PRICING_PER_MILLION:
        return ""
    if input_tokens == "" or output_tokens == "":
        return ""
    try:
        inp = int(input_tokens)
        out = int(output_tokens)
    except (TypeError, ValueError):
        return ""
    p = PRICING_PER_MILLION[model]
    est = (inp * p["input"] + out * p["output"]) / 1_000_000
    return f"{est:.8f}"


def aggregate_cascade(cascade_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not cascade_path.is_file():
        return rows
    with cascade_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows.append(
                {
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
                    "note": "escalate!=adopt; cheap_ok=mini side; expensive_ok=upper tier",
                }
            )
    return rows


def build_runs_row(trial: TrialRecord, meta: dict[str, Any], *, portable: bool = False) -> dict[str, Any]:
    summary = read_json(trial.trial_dir / "summary.json") or {}
    row = {
        "trial_id": trial.trial_id,
        "case_id": trial.case_id or "",
        "policy_id": trial.policy_id or "",
        "status": trial.status,
        "completion_class": _completion_class(trial.status),
        "cycle_linkage": trial.linkage,
        "error": summary.get("error") or "",
        "job_id": summary.get("job_id") or "",
        "created_ts_utc": meta.get("created_ts_utc", ""),
    }
    if portable:
        row["bundle_source_cycle"] = "source/" if trial.cycle_dir else ""
    else:
        row["cycle_dir"] = str(trial.cycle_dir) if trial.cycle_dir else ""
    return row


def _completion_class(status: str) -> str:
    if status in {"completed"}:
        return "完走"
    if status in {"smoke_failed", "preview"}:
        return "事前検査失敗または未実行"
    if status in {"failed", "cancelled"}:
        return "中断または失敗"
    return "不明"


def build_progress_rows(trial: TrialRecord) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    status_path = trial.trial_dir / "c0_job_status.jsonl"
    if not status_path.is_file():
        return rows
    with status_path.open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows.append(
                {
                    "trial_id": trial.trial_id,
                    "seq": i,
                    "status": ev.get("status", ""),
                    "current_phase": ev.get("current_phase", ""),
                    "current_agent": ev.get("current_agent", ""),
                    "ts": ev.get("ts", ""),
                }
            )
    return rows


def redact_secrets(text: str) -> str:
    if not text:
        return text
    text = re.sub(r"sk-[A-Za-z0-9]{20,}", "[REDACTED_KEY]", text)
    text = re.sub(r"OPENAI_API_KEY=\S+", "OPENAI_API_KEY=[REDACTED]", text)
    return text


def _bundle_add_file(
    files: list[dict[str, Any]],
    zf: zipfile.ZipFile,
    arcname: str,
    content: bytes | str,
) -> None:
    if isinstance(content, str):
        content = content.encode("utf-8")
    zf.writestr(arcname, content)
    files.append(
        {
            "path": arcname,
            "sha256": hashlib.sha256(content).hexdigest(),
            "bytes": len(content),
        }
    )


def export_trial_zip(
    trial: TrialRecord,
    out_zip: Path,
    *,
    include_raw_prompts: bool = False,
) -> None:
    meta = infer_trial_meta(trial.trial_dir)
    runs_row = build_runs_row(trial, meta, portable=True)

    agent_log_text = ""
    cascade_text = ""
    progress_text = ""
    usage_rows: list[dict[str, Any]] = []
    cascade_rows: list[dict[str, Any]] = []
    progress_rows = build_progress_rows(trial)

    if trial.cycle_dir:
        agent_log = trial.cycle_dir / "logs" / "agent_log.jsonl"
        if agent_log.is_file():
            agent_log_text = agent_log.read_text(encoding="utf-8")
            usage_rows = build_usage_rows_from_agent_log_text(
                agent_log_text, trial.trial_id, PRICING_PER_MILLION
            )
        cascade_path = trial.cycle_dir / "cascade_events.jsonl"
        if cascade_path.is_file():
            cascade_text = cascade_path.read_text(encoding="utf-8")
            cascade_rows = build_cascade_rows_from_text(cascade_text, trial.trial_id)

    status_path = trial.trial_dir / "c0_job_status.jsonl"
    if status_path.is_file():
        progress_text = status_path.read_text(encoding="utf-8")
        if not progress_rows:
            progress_rows = build_progress_rows_from_text(progress_text, trial.trial_id)

    readme = _export_readme_ja(trial, meta, runs_row, include_raw_prompts)
    manifest_files: list[dict[str, Any]] = []
    completion = _completion_class(trial.status)

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _bundle_add_file(manifest_files, zf, "README_ja.txt", readme)
        _bundle_add_file(manifest_files, zf, "runs.csv", csv_from_dicts([runs_row]))
        _bundle_add_file(manifest_files, zf, "usage.csv", csv_from_dicts(usage_rows))
        _bundle_add_file(manifest_files, zf, "cascade.csv", csv_from_dicts(cascade_rows))
        _bundle_add_file(manifest_files, zf, "progress.csv", csv_from_dicts(progress_rows))

        for src_name, trial_name in (
            ("scale_trial.json", "scale_trial.json"),
            ("summary.json", "summary.json"),
            ("c0_request.json", "c0_request.json"),
        ):
            p = trial.trial_dir / trial_name
            if p.is_file():
                body = p.read_bytes()
                body = redact_secrets(body.decode("utf-8", errors="replace")).encode("utf-8")
                _bundle_add_file(manifest_files, zf, f"source/{src_name}", body)

        if agent_log_text:
            _bundle_add_file(manifest_files, zf, "source/logs/agent_log.jsonl", agent_log_text)
        if cascade_text:
            _bundle_add_file(manifest_files, zf, "source/cascade_events.jsonl", cascade_text)
        if progress_text:
            _bundle_add_file(manifest_files, zf, "source/c0_job_status.jsonl", progress_text)

        manifest = make_bundle_manifest(
            trial_id=trial.trial_id,
            case_id=trial.case_id,
            policy_id=trial.policy_id,
            status=trial.status,
            completion_class=completion,
            meta=meta,
            files=manifest_files,
            pricing=PRICING_PER_MILLION,
        )
        manifest_json = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        zf.writestr("bundle_manifest.json", manifest_json.encode("utf-8"))
        if not include_raw_prompts:
            zf.writestr(
                "privacy_note.txt",
                "生プロンプト・生成コードは既定では同梱しない。再分析は source/*.jsonl と bundle_manifest の単価で可能。\n",
            )

    bundle = ZipTrialBundle.open_zip(out_zip)
    summary_analysis = analyze_bundle(bundle)
    with zipfile.ZipFile(out_zip, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "summary_analysis.json",
            (json.dumps(summary_analysis, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )


def _export_readme_ja(
    trial: TrialRecord,
    meta: dict[str, Any],
    runs_row: dict[str, Any],
    include_raw: bool,
) -> str:
    return redact_secrets(
        f"""規模拡大実験ログエクスポート（推定・オフライン抽出）

■ 試行ID: {trial.trial_id}
■ ケース: {trial.case_id or '（scale_trial.json 未設定 — ファイル名から推定しない）'}
■ モデル方針: {trial.policy_id or '不明'}
■ ステータス: {trial.status} / 区分: {runs_row.get('completion_class')}
■ cycle 紐付け: {trial.linkage}
■ cycle パス: {trial.cycle_dir or '未解決'}

■ 調査目的
Kubernetes 構成の段階的拡大（レプリカ数・Frontend/Backend・通信）と、
モデル使い分け（全工程4o vs 仮説7役+scrope_adjustment cascade）の組合せを記録する。

■ ファイル
- runs.csv … 試行単位の成否・紐付け
- usage.csv … add_log 行ごとのトークン（1行=1ログ行、累積ではない）
- cascade.csv … cheap_ok / escalate / expensive_ok 等
- progress.csv … c0_job_status.jsonl から工程遷移

■ 費用列
usage.csv の estimated_cost_usd は研究者指定の固定単価による推定（歴史比較用）。
4o: 入力2.50/出力10.00 USD/1M tokens、mini: 0.15/0.60。現在の請求額ではない。

■ 完走と品質
status=completed でも検証目的を満たすとは限らない。品質は別途 blind 判定。

■ 欠損
空欄は不明。0 で補完していない。

■ 生データ
include_raw_prompts={include_raw}。message_log.pkl は読み込まない。

■ 別環境での再分析
1) ZIP だけを PC 等にコピーする
2) bundle_manifest.json に単価・列定義・source/ パスが入っている
3) 研究サーバー上: python3 -m pipeline_v0.src.analyze_trial_bundle summarize --bundle <ZIP>
4) CSV を出し直す: ... regenerate --bundle <ZIP> --out ./reanalysis
5) 同梱の summary_analysis.json はエクスポート時点の集計スナップショット（再計算結果と照合可能）

絶対パスは runs.csv に含めない（bundle_source_cycle のみ）。
"""
    )


def write_mock_cycle_logs(
    *,
    trial_dir: Path,
    trial_id: str,
    case_id: str,
    policy_id: str,
    succeed: bool,
) -> Path:
    """Synthetic cycle under trial_dir/cycle_mock for offline export tests."""
    cycle = trial_dir / "cycle_mock"
    logs = cycle / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    model = (
        "openai/gpt-4o-mini-2024-07-18"
        if "mini" in policy_id
        else "openai/gpt-4o-2024-08-06"
    )
    lines = [
        {
            "type": "add_log",
            "phase": "hypothesis",
            "ts": time.time(),
            "log": {
                "agent_name": "steady_state_draft",
                "model_name": model,
                "token_usage": {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200},
            },
        },
        {
            "type": "add_log",
            "phase": "experiment_replan",
            "ts": time.time() + 1,
            "log": {
                "agent_name": "scrope_adjustment",
                "model_name": "openai/gpt-4o-mini-2024-07-18",
                "token_usage": {"input_tokens": 500, "output_tokens": 50, "total_tokens": 550},
            },
        },
    ]
    with (logs / "agent_log.jsonl").open("w", encoding="utf-8") as f:
        for ev in lines:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    with (cycle / "cascade_events.jsonl").open("w", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "phase": "hypothesis",
                    "agent": "steady_state_draft",
                    "action": "cheap_ok",
                    "criterion": "nonempty_draft",
                    "reason": "mock",
                    "task_id": f"{trial_id}-t1",
                    "attempt_id": "1",
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    work_dir_str = str(cycle)
    try:
        work_dir_str = str(cycle.relative_to(ROOT))
    except ValueError:
        work_dir_str = str(cycle)
    (trial_dir / "summary.json").write_text(
        json.dumps(
            {
                "status": "completed" if succeed else "failed",
                "work_dir": work_dir_str,
                "job_id": "mock-job",
                "error": None if succeed else "mock_failure",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (trial_dir / "cycle_path.txt").write_text("cycle_mock\n", encoding="utf-8")
    return cycle