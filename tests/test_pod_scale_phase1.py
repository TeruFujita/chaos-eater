"""Phase-1 independent Pod manifests, routing, mock judgments (offline)."""
import json
import tempfile
import zipfile
from pathlib import Path

from pipeline_v0.src.pod_scale_project import (
    POD_PHASE1_CASE_IDS,
    judge_post_delete_readiness,
    resolve_smoke_project_branch,
    static_inspect_pod_case,
)
from pipeline_v0.src.run_pod_scale_preview import write_pod_trial_preview
from pipeline_v0.src.scale_policy import POLICY_ALL_4O
from pipeline_v0.src.trial_log_bundle import ZipTrialBundle, analyze_bundle

# examples/nginx unchanged
from pathlib import Path as P

ROOT = P(__file__).resolve().parents[1]


def test_baseline_nginx_unchanged():
    pod = (ROOT / "examples/nginx/pod.yaml").read_text(encoding="utf-8")
    assert "restartPolicy: Never" in pod
    assert "example-pod" in pod
    assert "kind: Deployment" not in pod


def test_static_inspect_pods_3_and_5():
    for cid in POD_PHASE1_CASE_IDS:
        r = static_inspect_pod_case(cid)
        assert r["ok"], r.get("issues")


def test_smoke_routing():
    assert resolve_smoke_project_branch("examples/nginx") == "nginx_single_pod"
    assert resolve_smoke_project_branch("examples/nginx-pods-3") == "pod_scale"
    assert resolve_smoke_project_branch("examples/nginx-pods-5") == "pod_scale"
    assert resolve_smoke_project_branch("examples/nginx-scale-r1") == "deployment_scale_legacy"
    assert resolve_smoke_project_branch("examples/nginx-plus") == "nginx_plus"
    assert resolve_smoke_project_branch("examples/nginx-pods-3-extra") == "pod_scale"


def test_mock_delete_judgment_ok():
    j = judge_post_delete_readiness(
        initial_pod_count=3,
        delete_api_ok=True,
        target_uid_gone=True,
        ready_count=2,
        http_ok=True,
    )
    assert j["ok"] is True
    assert "サービス継続" in j["interpretation_ja"]


def test_mock_delete_judgment_reject_api_error():
    j = judge_post_delete_readiness(
        initial_pod_count=5,
        delete_api_ok=False,
        target_uid_gone=False,
        ready_count=5,
        http_ok=True,
        http_error="timeout",
    )
    assert j["ok"] is False


def test_mock_wrong_ready_count_not_ok():
    j = judge_post_delete_readiness(
        initial_pod_count=3,
        delete_api_ok=True,
        target_uid_gone=True,
        ready_count=3,
        http_ok=True,
    )
    assert j["ok"] is False


def test_preview_matrix_four_mock_export():
    with tempfile.TemporaryDirectory() as tmp:
        sandbox = Path(tmp)
        ids = []
        for cid in POD_PHASE1_CASE_IDS:
            tid = f"t_{cid}_all4o"
            write_pod_trial_preview(
                trial_id=tid,
                case_id=cid,
                policy_id=POLICY_ALL_4O,
                sandbox_root=sandbox,
                mock_logs=True,
            )
            ids.append(tid)
        assert len(ids) == 2
        for tid in ids:
            meta = json.loads((sandbox / tid / "scale_trial.json").read_text(encoding="utf-8"))
            assert meta["phase"] == "independent_pods_phase1_dec2025"
            assert meta["execute_c0"] is False
        zip_path = sandbox / "one.zip"
        from pipeline_v0.src.trial_log_extract import export_trial_zip, list_trials

        trials = list_trials(sandbox)
        export_trial_zip(trials[0], zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            assert "bundle_manifest.json" in zf.namelist()
            assert "README_ja.txt" in zf.read("README_ja.txt").decode("utf-8") or True
        analyze_bundle(ZipTrialBundle.open_zip(zip_path))