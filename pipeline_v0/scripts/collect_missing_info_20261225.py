"""Collect the items missing from PHASE1_ALL4O_PODS_3_5_REPORT_JA.md (12/25).

Read-only: reads sandbox/cycle_* and writes one JSON summary.

Usage:
    python3 pipeline_v0/scripts/collect_missing_info_20261225.py [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SANDBOX = ROOT / "sandbox"

PRICE = {
    "openai/gpt-4o-2024-08-06": (2.50, 10.00),
    "openai/gpt-4o-mini-2024-07-18": (0.15, 0.60),
}

GROUPS: dict[str, list[str]] = {
    "mini3_completed": [
        "cycle_20261223_093427", "cycle_20261223_113005",
        "cycle_20261225_041800", "cycle_20261225_050924", "cycle_20261225_052917",
    ],
    "mini5_completed": [
        "cycle_20261225_044238", "cycle_20261225_051750", "cycle_20261225_053938",
        "cycle_20261225_054535", "cycle_20261225_061023",
    ],
    "mini3_failed": [
        "cycle_20261217_073802", "cycle_20261217_082539", "cycle_20261221_093151",
        "cycle_20261223_091617", "cycle_20261223_092414", "cycle_20261223_094558",
        "cycle_20261225_033612",
    ],
    "mini5_failed": ["cycle_20261225_055419"],
    "all4o3_completed": [
        "pods_live_nginx-pods-3_all4o_20261217_071114",
        "pods_live_nginx-pods-3_all4o_20261220_085335_53db3b",
        "pods_live_nginx-pods-3_all4o_20261220_120602_1ecbb0",
        "pods_live_nginx-pods-3_all4o_20261220_121703_081199",
        "pods_live_nginx-pods-3_all4o_20261220_122331_b6c6d2",
    ],
    "all4o5_completed": [
        "pods_live_nginx-pods-5_all4o_20261217_084710",
        "pods_live_nginx-pods-5_all4o_20261220_113324_b2c6d2",
        "pods_live_nginx-pods-5_all4o_20261220_123202_7001ac",
        "pods_live_nginx-pods-5_all4o_20261220_125521_24b5c4",
        "pods_live_nginx-pods-5_all4o_20261220_132111_008d68",
    ],
    "pod1_A_hyp_scrope": [
        "cycle_20261210_111933", "cycle_20261210_113200", "cycle_20261210_114630",
        "cycle_20261210_115834", "cycle_20261210_121041",
    ],
    "pod1_B_ut4o_scrope": [
        "cycle_20261211_034616", "cycle_20261211_041002", "cycle_20261211_042251",
        "cycle_20261211_043219", "cycle_20261211_045959",
    ],
    "pod1_E_ut4o_scrope4o": [
        "cycle_20261212_042757", "cycle_20261212_044623", "cycle_20261212_051338",
        "cycle_20261212_052641", "cycle_20261212_053709",
    ],
    "pod1_F_ut4o_scrope": [
        "cycle_20261212_055931", "cycle_20261212_061029", "cycle_20261212_063024",
        "cycle_20261212_064134", "cycle_20261212_065334",
    ],
    "pod1_G_fault_scenario_4o": [
        "nginx_c0_staged_g_r1_20261215_053333", "nginx_c0_staged_g_r2_20261215_054313",
        "nginx_c0_staged_g_r3_20261215_055338", "nginx_c0_staged_g_r4_20261215_060047",
        "nginx_c0_staged_g_r5_20261215_060720", "nginx_c0_staged_g_r6_20261215_061430",
        "nginx_c0_staged_g_r7_20261215_061856", "nginx_c0_staged_g_r8_20261215_062847",
    ],
}


def resolve_cycle(name: str) -> tuple[Path | None, dict[str, Any]]:
    """Return (cycle_dir, run_info). Accepts a cycle dir or a runner out dir."""
    p = SANDBOX / name
    if name.startswith("cycle_"):
        return p, {}
    info: dict[str, Any] = {}
    summary = p / "summary.json"
    if summary.exists():
        s = json.loads(summary.read_text())
        info = {"status": s.get("status"), "error": s.get("error")}
        if s.get("work_dir"):
            return ROOT / s["work_dir"], info
    cp = p / "cycle_path.txt"
    if cp.exists():
        return ROOT / cp.read_text().strip(), info
    return None, info


def usd(model: str, inp: int, out: int) -> float:
    if model not in PRICE:
        return 0.0
    pi, po = PRICE[model]
    return (inp * pi + out * po) / 1_000_000


def usage_rows(cycle: Path) -> list[dict[str, Any]]:
    """add_log rows with raw values and de-cumulated deltas.

    AggregatingCallback appends the *cumulative* LLMLog of one callback after every
    LLM call. A row is treated as a continuation of the previous row of the same
    (phase, agent, model) when its message_history extends that row's history.
    """
    path = cycle / "logs" / "agent_log.jsonl"
    rows: list[dict[str, Any]] = []
    last: dict[tuple, dict[str, Any]] = {}
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") != "add_log":
            continue
        log = ev.get("log") or {}
        if not isinstance(log, dict):
            continue
        tu = log.get("token_usage") or {}
        inp, out = int(tu.get("input_tokens") or 0), int(tu.get("output_tokens") or 0)
        model = str(log.get("model_name") or "")
        agent = str(log.get("agent_name") or "")
        mh = log.get("message_history") or []
        key = (ev.get("phase"), agent, model)
        prev = last.get(key)
        cumulative = bool(
            prev
            and len(mh) > prev["n"]
            and mh[: prev["n"]] == prev["mh"]
            and inp >= prev["inp"]
            and out >= prev["out"]
        )
        d_inp = inp - prev["inp"] if cumulative else inp
        d_out = out - prev["out"] if cumulative else out
        last[key] = {"n": len(mh), "mh": mh, "inp": inp, "out": out}
        rows.append({
            "phase": ev.get("phase"), "agent": agent, "model": model,
            "raw_in": inp, "raw_out": out, "in": d_inp, "out": d_out,
            "cumulative": cumulative,
        })
    return rows


def summarize_usage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def agg(sel):
        r = {"raw_in": 0, "raw_out": 0, "in": 0, "out": 0, "raw_usd": 0.0, "usd": 0.0, "calls": 0}
        for x in rows:
            if not sel(x):
                continue
            r["raw_in"] += x["raw_in"]; r["raw_out"] += x["raw_out"]
            r["in"] += x["in"]; r["out"] += x["out"]
            r["raw_usd"] += usd(x["model"], x["raw_in"], x["raw_out"])
            r["usd"] += usd(x["model"], x["in"], x["out"])
            r["calls"] += 1
        return r

    models = sorted({x["model"] for x in rows})
    phases = sorted({x["phase"] for x in rows})
    return {
        "total": agg(lambda x: True),
        "by_model": {m: agg(lambda x, m=m: x["model"] == m) for m in models},
        "by_phase": {p: agg(lambda x, p=p: x["phase"] == p) for p in phases},
        "unittest_writing": agg(lambda x: x["agent"].startswith("unittest_writing")),
        "unittest_adjustment": agg(lambda x: x["agent"].startswith("unittest_adjustment")),
        "unittest_any": agg(lambda x: "unittest" in x["agent"].lower()),
        "unittest_writing_by_model": {
            m: agg(lambda x, m=m: x["agent"].startswith("unittest_writing") and x["model"] == m)
            for m in models
        },
        "cumulative_rows": sum(1 for x in rows if x["cumulative"]),
        "cumulative_agents": sorted({f'{x["phase"]}/{x["agent"]}' for x in rows if x["cumulative"]}),
    }


def scope(cycle: Path) -> dict[str, Any]:
    out = cycle / "outputs" / "output.json"
    if not out.exists():
        return {"status": "no_output"}
    d = json.loads(out.read_text())
    c = d.get("ce_cycle") or {}
    plan = ((c.get("experiment") or {}).get("plan")) or {}
    faults = []
    for f in ((plan.get("fault_injection") or {}).get("fault_injection")) or []:
        action = (f.get("params") or {}).get("action")
        faults.append(f'{f.get("name")}/{action}' if action else f.get("name"))
    tests = {
        ph: len(((plan.get(k) or {}).get("unit_tests")) or [])
        for ph, k in (("pre", "pre_validation"), ("fault", "fault_injection"), ("post", "post_validation"))
    }
    passed = []
    for r in c.get("result_history") or []:
        st = r.get("pod_statuses") or {}
        passed.append([sum(1 for v in st.values() if v.get("exitcode") == 0), len(st)])
    return {
        "reconfig_count": len(c.get("reconfig_history") or []),
        "faults": faults,
        "tests_final_plan": tests,
        "passed_history": passed,
        "cycle_sec": (d.get("run_time") or {}).get("cycle"),
    }


def escalations(cycle: Path) -> int:
    p = cycle / "cascade_events.jsonl"
    if not p.exists():
        return 0
    n = 0
    for line in p.read_text().splitlines():
        try:
            n += json.loads(line).get("action") == "escalate"
        except json.JSONDecodeError:
            pass
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(SANDBOX / "missing_info_20261225.json"))
    args = ap.parse_args()
    result: dict[str, Any] = {}
    for group, names in GROUPS.items():
        items = []
        for name in names:
            cycle, info = resolve_cycle(name)
            item: dict[str, Any] = {"name": name, **info}
            if cycle and cycle.exists():
                item["cycle"] = cycle.name
                item["usage"] = summarize_usage(usage_rows(cycle))
                item["scope"] = scope(cycle)
                item["escalate"] = escalations(cycle)
            items.append(item)
        vals = [i["usage"]["total"] for i in items if "usage" in i and i["usage"]["total"]["calls"]]
        result[group] = {
            "items": items,
            "mean_usd": statistics.mean(v["usd"] for v in vals) if vals else None,
            "mean_raw_usd": statistics.mean(v["raw_usd"] for v in vals) if vals else None,
        }
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
