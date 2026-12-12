#!/usr/bin/env python3
"""Write research MD for completed staged E/F runs (first 5 completed each)."""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRICING = {
    "openai/gpt-4o-2024-08-06": (2.50, 10.00),
    "openai/gpt-4o-mini-2024-07-18": (0.15, 0.60),
}
FALLBACK_MODEL = "openai/gpt-4o-2024-08-06"
PHASES = (
    "preprocessing",
    "hypothesis",
    "experiment",
    "experiment_replan",
    "analysis",
    "improvement",
    "postprocessing",
)


def usd_for(model: str | None, tin: int, tout: int, fallback: str) -> float:
    m = model or fallback
    if m not in PRICING:
        m = FALLBACK_MODEL
    pi, po = PRICING[m]
    return tin / 1_000_000 * pi + tout / 1_000_000 * po


def cycle_dir_for(out_dir: Path) -> Path | None:
    cp = out_dir / "cycle_path.txt"
    if cp.is_file():
        raw = cp.read_text(encoding="utf-8").strip()
        for cand in (
            Path(raw),
            ROOT / raw,
            ROOT / "sandbox" / raw.replace("sandbox/", ""),
        ):
            if cand.is_dir():
                return cand
    return None


def summarize_out(out_dir: Path) -> dict | None:
    summary_path = out_dir / "summary.json"
    if not summary_path.is_file():
        return None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary.get("status") != "completed":
        return None
    fallback = FALLBACK_MODEL
    req = out_dir / "c0_request.json"
    if req.is_file():
        fallback = json.loads(req.read_text(encoding="utf-8")).get("model_name") or fallback
    cycle = cycle_dir_for(out_dir)
    if not cycle:
        return None
    log = cycle / "logs" / "agent_log.jsonl"
    if not log.is_file():
        return None

    phase_tok = {p: [0, 0] for p in PHASES}
    phase_usd = {p: 0.0 for p in PHASES}
    agents_scrope = {"calls": 0, "usd": 0.0, "escalate": 0}
    agents_ut = {"calls": 0, "usd": 0.0}
    total_tok = 0
    calls = 0

    with log.open(encoding="utf-8") as f:
        for line in f:
            try:
                o = json.loads(line)
            except json.JSONDecodeError:
                continue
            if o.get("type") != "add_log":
                continue
            phase = (o.get("phase") or "unknown").lower()
            if phase == "postprocess":
                phase = "postprocessing"
            if phase == "experiment_plan":
                phase = "experiment"
            log_obj = o.get("log") or {}
            usage = log_obj.get("token_usage") or {}
            tin = int(usage.get("input_tokens") or 0)
            tout = int(usage.get("output_tokens") or 0)
            model = log_obj.get("model_name")
            cost = usd_for(model, tin, tout, fallback)
            agent = log_obj.get("agent_name") or ""
            calls += 1
            total_tok += tin + tout
            if phase in phase_tok:
                phase_tok[phase][0] += tin
                phase_tok[phase][1] += tout
                phase_usd[phase] += cost
            if "scrope_adjustment" in agent:
                agents_scrope["calls"] += 1
                agents_scrope["usd"] += cost
            if "unittest" in agent.lower():
                agents_ut["calls"] += 1
                agents_ut["usd"] += cost

    esc = cycle / "cascade_events.jsonl"
    if esc.is_file():
        with esc.open(encoding="utf-8") as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("agent") == "scrope_adjustment" and ev.get("action") == "escalate":
                    agents_scrope["escalate"] += 1

    run_s = None
    out_json = cycle / "outputs" / "output.json"
    if out_json.is_file():
        try:
            run_s = json.loads(out_json.read_text(encoding="utf-8")).get("run_time", {}).get("cycle")
        except json.JSONDecodeError:
            pass

    return {
        "out_dir": out_dir.name,
        "cycle": cycle.name,
        "total_tokens": total_tok,
        "usd": sum(phase_usd.values()),
        "phase_usd": phase_usd,
        "calls": calls,
        "cycle_s": run_s,
        "scrope": agents_scrope,
        "unittest": agents_ut,
    }


def completed_outs(stage: str, limit: int = 5) -> list[Path]:
    pref = "nginx_c0_staged_e" if stage == "E" else "nginx_c0_staged_f"
    good: list[Path] = []
    for d in sorted((ROOT / "sandbox").glob(f"{pref}_r*")):
        s = d / "summary.json"
        if s.is_file() and json.loads(s.read_text(encoding="utf-8")).get("status") == "completed":
            good.append(d)
    return good[:limit]


def mean_rows(rows: list[dict]) -> dict:
    if not rows:
        return {}
    return {
        "n": len(rows),
        "total_tokens": statistics.mean(r["total_tokens"] for r in rows),
        "usd": statistics.mean(r["usd"] for r in rows),
        "phase_usd": {p: statistics.mean(r["phase_usd"][p] for r in rows) for p in PHASES},
        "scrope_calls": statistics.mean(r["scrope"]["calls"] for r in rows),
        "scrope_usd": statistics.mean(r["scrope"]["usd"] for r in rows),
        "scrope_escalate_total": sum(r["scrope"]["escalate"] for r in rows),
        "unittest_calls": statistics.mean(r["unittest"]["calls"] for r in rows),
        "unittest_usd": statistics.mean(r["unittest"]["usd"] for r in rows),
        "cycle_s": statistics.mean(r["cycle_s"] for r in rows if r["cycle_s"]) if any(r["cycle_s"] for r in rows) else None,
    }


def write_md(e_rows: list[dict], f_rows: list[dict], e_mean: dict, f_mean: dict) -> Path:
    out = ROOT / "research-project-handoff/experiments/2026-12-12-段階E-F-完走結果.md"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def fmt_runs(rows: list[dict]) -> str:
        lines = ["| out | cycle | token | USD | scrope USD | unittest USD |", "|---|---|---:|---:|---:|---:|"]
        for r in rows:
            lines.append(
                f"| `{r['out_dir']}` | `{r['cycle']}` | {r['total_tokens']} | {r['usd']:.5f} | "
                f"{r['scrope']['usd']:.5f} | {r['unittest']['usd']:.5f} |"
            )
        return "\n".join(lines)

    body = f"""# 2026-12-12 段階 E・F 完走結果

記録日: {now}（UTC）。単価は `chaos_eater/utils/llms.py` の gpt-4o / gpt-4o-mini。`agent_log.jsonl` の `add_log` から再計算。

定義は `2026-12-12-カスケード実験マップ-視点別.md` の **実験 E / F**。

## 調査の意図（段階どおり）

1. **E（段階2）**: 仮説7役 mini cascade のうち **unittest だけ 4o 固定**。**再計画 scrope は 4o のまま**（scrope cascade なし）。
2. **F（段階4）**: E と同じ土台に **scrope_adjustment だけ mini cascade** を追加。

比較の軸: 条件 A（仮説束 + scrope mini、unittest cascade あり）は **段階を経ない歴史経路**。本結果は **「直してから再計画 cascade」** の系列。

---

## E: 仮説補正（unittest 4o、scrope 4o）

完走 **{e_mean.get('n', 0)}** 本。

{fmt_runs(e_rows) if e_rows else "（完走なし）"}

**平均（{e_mean.get('n', 0)} 本）**

| 総 token | USD | replan USD | scrope USD | scrope escalate（合計） | unittest USD |
|---:|---:|---:|---:|---:|---:|
| {e_mean.get('total_tokens', 0):.1f} | {e_mean.get('usd', 0):.5f} | {e_mean.get('phase_usd', {}).get('experiment_replan', 0):.5f} | {e_mean.get('scrope_usd', 0):.5f} | {int(e_mean.get('scrope_escalate_total', 0))} | {e_mean.get('unittest_usd', 0):.5f} |

---

## F: E + scrope cascade

完走 **{f_mean.get('n', 0)}** 本。

{fmt_runs(f_rows) if f_rows else "（完走なし）"}

**平均（{f_mean.get('n', 0)} 本）**

| 総 token | USD | replan USD | scrope USD | scrope escalate（合計） | unittest USD |
|---:|---:|---:|---:|---:|---:|
| {f_mean.get('total_tokens', 0):.1f} | {f_mean.get('usd', 0):.5f} | {f_mean.get('phase_usd', {}).get('experiment_replan', 0):.5f} | {f_mean.get('scrope_usd', 0):.5f} | {int(f_mean.get('scrope_escalate_total', 0))} | {f_mean.get('unittest_usd', 0):.5f} |

---

## E → F の差（平均 USD、事実のみ）

| 項目 | E | F | F−E |
|---|---:|---:|---:|
| サイクル USD | {e_mean.get('usd', 0):.5f} | {f_mean.get('usd', 0):.5f} | {(f_mean.get('usd', 0) - e_mean.get('usd', 0)):.5f} |
| replan phase | {e_mean.get('phase_usd', {}).get('experiment_replan', 0):.5f} | {f_mean.get('phase_usd', {}).get('experiment_replan', 0):.5f} | {(f_mean.get('phase_usd', {}).get('experiment_replan', 0) - e_mean.get('phase_usd', {}).get('experiment_replan', 0)):.5f} |
| scrope 単体 | {e_mean.get('scrope_usd', 0):.5f} | {f_mean.get('scrope_usd', 0):.5f} | {(f_mean.get('scrope_usd', 0) - e_mean.get('scrope_usd', 0)):.5f} |

---

## 参照

- バッチログ: `sandbox/staged_E_batch_20261212/batch.log`, `sandbox/staged_F_batch_20261212/batch.log`
- 監督ログ: `sandbox/staged_EF_supervisor.log`
"""
    out.write_text(body, encoding="utf-8")
    return out


def patch_map(e_n: int, f_n: int) -> None:
    p = ROOT / "research-project-handoff/experiments/2026-12-12-カスケード実験マップ-視点別.md"
    if not p.is_file():
        return
    text = p.read_text(encoding="utf-8")
    note = (
        f"\n\n## 実行結果（自動追記 {datetime.now(timezone.utc).date()}）\n\n"
        f"- **E**: 完走 {e_n} 本（詳細 `2026-12-12-段階E-F-完走結果.md`）\n"
        f"- **F**: 完走 {f_n} 本（同上）\n"
    )
    if "## 実行結果（自動追記" not in text:
        p.write_text(text.rstrip() + note, encoding="utf-8")


def patch_execution_md(e_n: int, f_n: int) -> None:
    p = ROOT / "research-project-handoff/experiments/2026-12-12-段階E-F-実験実行.md"
    if not p.is_file():
        return
    text = p.read_text(encoding="utf-8")
    block = f"""## 実行状態（完了）

| 項目 | 値 |
|------|-----|
| E 完走本数 | {e_n} |
| F 完走本数 | {f_n} |
| 結果 MD | `2026-12-12-段階E-F-完走結果.md` |
"""
    if "## 実行状態（完了）" in text:
        import re

        text = re.sub(r"## 実行状態\n\n.*?(?=\n## |\Z)", "", text, flags=re.DOTALL)
    text = text.replace("（完了後に上表の「実行状態」を書き換える）", "")
    p.write_text(text.rstrip() + "\n\n" + block, encoding="utf-8")


def main() -> None:
    e_dirs = completed_outs("E", 5)
    f_dirs = completed_outs("F", 5)
    e_rows = [summarize_out(d) for d in e_dirs]
    f_rows = [summarize_out(d) for d in f_dirs]
    e_rows = [r for r in e_rows if r]
    f_rows = [r for r in f_rows if r]
    write_md(e_rows, f_rows, mean_rows(e_rows), mean_rows(f_rows))
    patch_map(len(e_rows), len(f_rows))
    patch_execution_md(len(e_rows), len(f_rows))
    print(f"E={len(e_rows)} F={len(f_rows)}")


if __name__ == "__main__":
    main()