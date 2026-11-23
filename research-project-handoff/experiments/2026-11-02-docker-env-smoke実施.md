# 実験メモ — docker-env-smoke（小さなテストケース＋環境調査）

日付: 2026-11-02  
場所: aw2022 / chaos-eater-sandbox  

## 作ったもの

- ケース: `pipeline_v0/cases/docker-env-smoke.md`
- 実行: `pipeline_v0/scripts/run_docker_env_smoke.sh`（T0→T1→T2 + 監視）
- kind 再作成（gui/api 非破壊）: `pipeline_v0/scripts/recreate_kind_in_sandbox.sh`

## 事前の環境問題

- `kube-scheduler` CrashLoopBackOff（Restarts 700+）
- leader election が API timeout で失敗（長時間稼働の kind 劣化）
- → `recreate_kind_in_sandbox.sh` でクラスタ再作成。scheduler Ready を確認

## スモーク結果（`docker_env_smoke_20261102_055046`）

| stage | result | detail |
|-------|--------|--------|
| preflight_scheduler | PASS | Ready |
| T0_monitor | PASS | L-API ≈321MiB / CPU≈0.1%、kind ≈1.26GiB |
| T1_k8s_smoke | PASS | example-pod Running |
| T2_chaos_smoke | PASS | PodChaos 後に example-pod 消滅 |

→ **いまの Docker/kind 環境は、LLMなしの小さなケースとしては通る状態まで戻った。**

## 次

- 必要なら同じ環境で C3（`run_mini_case_with_monitor.sh`）や監視付き C0 を再開
- 長時間放置後は scheduler CrashLoop 再発に注意（悪化したら recreate）
