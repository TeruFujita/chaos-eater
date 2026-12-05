#!/usr/bin/env python3
"""Summarize fault_refiner cascade outcomes from cycle dirs (完走/失敗は呼び出し側で分ける)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def summarize_cycle(cycle_dir: Path) -> dict:
    summary_path = cycle_dir / "cascade_summary.json"
    events_path = cycle_dir / "cascade_events.jsonl"
    routing_path = cycle_dir / "model_routing.json"
    out: dict = {"cycle_dir": str(cycle_dir)}
    if routing_path.is_file():
        routing = json.loads(routing_path.read_text(encoding="utf-8"))
        out["cascade_config"] = routing.get("cascade_fault_refiner")
    events = []
    if events_path.is_file():
        for line in events_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            events.append(json.loads(line))
    if summary_path.is_file():
        out.update(json.loads(summary_path.read_text(encoding="utf-8")))
    else:
        out["escalate_count"] = sum(1 for e in events if e.get("action") == "escalate")
        out["cheap_ok_count"] = sum(1 for e in events if e.get("action") == "cheap_ok")
        out["expensive_ok_count"] = sum(1 for e in events if e.get("action") == "expensive_ok")
    out["events"] = events
    # Per-fault escalate rate among faults that reached a terminal ok/escalate path
    faults_touched = {e.get("fault") for e in events if e.get("fault")}
    escalated_faults = {e.get("fault") for e in events if e.get("action") == "escalate"}
    out["faults_touched"] = sorted(faults_touched)
    out["faults_escalated"] = sorted(escalated_faults)
    out["escalate_rate_among_faults"] = (
        (len(escalated_faults) / len(faults_touched)) if faults_touched else None
    )
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("cycle_dirs", nargs="+", help="sandbox/cycle_* directories")
    args = parser.parse_args()
    rows = [summarize_cycle(Path(p)) for p in args.cycle_dirs]
    n = len(rows)
    escalate_rates = [r["escalate_rate_among_faults"] for r in rows if r.get("escalate_rate_among_faults") is not None]
    agg = {
        "n_cycles": n,
        "mean_escalate_rate_among_faults": (sum(escalate_rates) / len(escalate_rates)) if escalate_rates else None,
        "total_escalate_events": sum(int(r.get("escalate_count") or 0) for r in rows),
        "total_cheap_ok": sum(int(r.get("cheap_ok_count") or 0) for r in rows),
        "cycles": rows,
        "note": "完走率は summary.json の status=completed と別集計。本スクリプトは cascade 記録のみ。",
    }
    print(json.dumps(agg, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
