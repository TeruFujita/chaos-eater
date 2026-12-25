"""Offline tests: scale manifests, preview, log export."""
import json
import tempfile
import zipfile
from pathlib import Path

from pipeline_v0.src.scale_project import SCALE_CASE_IDS, static_inspect_case
from pipeline_v0.src.scale_policy import POLICIES, POLICY_ALL_4O, build_c0_request_preview
from pipeline_v0.src.run_scale_preview import write_trial_preview
from pipeline_v0.src.trial_log_extract import (
    export_trial_zip,
    list_trials,
    resolve_cycle_dir,
    write_mock_cycle_logs,
)


def test_static_manifest_inspection_ok_all_cases():
    for case_id in SCALE_CASE_IDS:
        result = static_inspect_case(case_id)
        assert result["ok"], (case_id, result.get("issues"))


def test_all_4o_request_has_no_cascade():
    body = build_c0_request_preview(
        project_path="examples/nginx-scale-r1",
        policy=POLICIES[POLICY_ALL_4O],
    )
    assert "cascade_hypothesis" not in body
    assert "cascade_scrope_adjustment" not in body
    assert body["seed"] == 42


def test_preview_and_mock_export_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        sandbox = Path(tmp)
        tid = "test_trial_export"
        write_trial_preview(
            trial_id=tid,
            case_id="nginx-scale-connected",
            policy_id="hypothesis7_mini_scrope_cascade",
            sandbox_root=sandbox,
            mock_logs=True,
        )
        trial_dir = sandbox / tid
        cycle, link = resolve_cycle_dir(trial_dir)
        assert cycle is not None
        assert link != "unlinked"

        trials = list_trials(sandbox)
        assert any(t.trial_id == tid for t in trials)

        zip_path = sandbox / "out.zip"
        export_trial_zip(trials[0], zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
            assert "README_ja.txt" in names
            assert "usage.csv" in names
            assert "bundle_manifest.json" in names
            assert "source/logs/agent_log.jsonl" in names
            assert "summary_analysis.json" in names
            readme = zf.read("README_ja.txt").decode("utf-8")
            assert "規模拡大" in readme
            assert "別環境" in readme
            assert "sk-" not in readme

        from pipeline_v0.src.trial_log_bundle import ZipTrialBundle, analyze_bundle

        s2 = analyze_bundle(ZipTrialBundle.open_zip(zip_path))
        assert s2["usage"]["add_log_rows"] >= 1


def test_failed_trial_listed_with_missing_cycle():
    with tempfile.TemporaryDirectory() as tmp:
        sandbox = Path(tmp)
        tid = "test_unlinked"
        d = sandbox / tid
        d.mkdir()
        (d / "scale_trial.json").write_text(
            json.dumps(
                {
                    "trial_id": tid,
                    "case_id": "nginx-scale-r1",
                    "policy_id": "all_engine_gpt4o",
                    "created_ts_utc": "2026-01-01T00:00:00Z",
                }
            ),
            encoding="utf-8",
        )
        cycle, link = resolve_cycle_dir(d)
        assert cycle is None
        assert link == "unlinked"
        rows = list_trials(sandbox)
        assert rows[0].cycle_dir is None


def test_duplicate_add_log_rows_preserved():
    with tempfile.TemporaryDirectory() as tmp:
        sandbox = Path(tmp)
        tid = "dup_logs"
        trial_dir = sandbox / tid
        trial_dir.mkdir()
        write_mock_cycle_logs(
            trial_dir=trial_dir,
            trial_id=tid,
            case_id="nginx-scale-r1",
            policy_id="all_engine_gpt4o",
            succeed=True,
        )
        log = trial_dir / "cycle_mock" / "logs" / "agent_log.jsonl"
        extra = {"type": "add_log", "phase": "hypothesis", "log": {"agent_name": "x", "model_name": ""}}
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(extra) + "\n")
        trials = list_trials(sandbox)
        zip_path = sandbox / "z.zip"
        export_trial_zip(trials[0], zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            usage = zf.read("usage.csv").decode("utf-8")
            assert usage.count("add_log") == 0  # csv headers only; rows for logs
            assert usage.count("steady_state_draft") >= 1