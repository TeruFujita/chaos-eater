"""Offline tests for manifest inventory and token aggregation (synthetic only)."""
from __future__ import annotations

import json
from pathlib import Path

from pipeline_v0.src.manifest_inventory import (
    PHASE1_PROJECTS,
    build_inventory_row,
    write_manifest_inventory_csv,
)
from pipeline_v0.src.manifest_token_analysis import (
    mock_cascade_expensive_fail,
    aggregate_phase_agent_usage,
    build_manifest_comparison,
    mock_usage_scenario_a_summary_loops_only,
    mock_usage_scenario_b_input_growth,
    mock_usage_scenario_c_replan_zero,
    summarize_trial_for_comparison,
)


def test_inventory_resource_counts_phase1() -> None:
    expected = {
        "nginx_pod_1": (2, 2, 1),
        "nginx_pods_3": (4, 4, 3),
        "nginx_pods_5": (6, 6, 5),
    }
    for pp, cid, pods in PHASE1_PROJECTS:
        row = build_inventory_row(pp, cid, pods)
        mf, rc, pc = expected[cid]
        assert row["manifest_file_count"] == mf, cid
        assert row["k8s_resource_count"] == rc, cid
        assert row["pod_resource_count"] == pc, cid
        assert row["service_count"] == 1, cid
        assert row["resource_count_matches_expected"] is True, cid
        assert row["k8s_summary_agent_expected_manifest_loops"] == rc, cid


def test_aggregate_summary_loop_count_increases() -> None:
    rows = mock_usage_scenario_a_summary_loops_only()
    agg = aggregate_phase_agent_usage(rows, trial_id="t")
    k8s = [a for a in agg if a["agent_name"] == "k8s_summary"]
    assert len(k8s) == 1
    assert k8s[0]["call_rows"] == 6


def test_weakness_input_growth_per_call() -> None:
    rows = mock_usage_scenario_b_input_growth()
    agg = aggregate_phase_agent_usage(rows, trial_id="t")
    w = [a for a in agg if a["agent_name"] == "k8s_weaknesses"][0]
    assert w["call_rows"] == 2
    assert int(w["input_tokens_sum"]) == 3200


def test_manifest_comparison_direction() -> None:
    t1 = summarize_trial_for_comparison(
        trial_id="t1",
        case_id="nginx",
        policy_id="all_engine_gpt4o",
        project_path="examples/nginx",
        usage_rows=mock_usage_scenario_a_summary_loops_only()[:2],
        status="completed",
    )
    t3 = summarize_trial_for_comparison(
        trial_id="t3",
        case_id="nginx-pods-3",
        policy_id="all_engine_gpt4o",
        project_path="examples/nginx-pods-3",
        usage_rows=mock_usage_scenario_a_summary_loops_only()[2:],
        status="completed",
    )
    cmp_rows = build_manifest_comparison([t1, t3])
    one_to_three = [r for r in cmp_rows if r.get("comparison") == "1_to_3" and r.get("computable")][0]
    assert int(one_to_three["delta_input_tokens"]) > 0


def test_replan_absent_scenario_rows() -> None:
    rows = mock_usage_scenario_c_replan_zero()
    assert not any(r.get("phase") == "experiment_replan" for r in rows)


def test_cascade_expensive_fail_separate_from_escalate() -> None:
    from pipeline_v0.src.trial_log_bundle import build_cascade_rows_from_text

    text = "\n".join(
        json.dumps(ev, ensure_ascii=False) for ev in mock_cascade_expensive_fail()
    )
    rows = build_cascade_rows_from_text(text, "mock")
    actions = [r["action"] for r in rows]
    assert actions.count("escalate") == 1
    assert actions.count("expensive_fail") == 1


def test_write_inventory_csv_tmp() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "manifest_inventory.csv"
        write_manifest_inventory_csv(out)
        text = out.read_text(encoding="utf-8")
        assert "nginx_pod_1" in text
        assert text.count("\n") >= 4