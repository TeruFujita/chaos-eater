# 第1段階: マニフェスト棚卸しとトークン経路（オフライン）

## 目的

独立 Pod 1・3・5 で Skaffold `rawYaml` が増えたとき、**前処理の要約ループ**と**後続工程への波及**を分けて記録する。実測は試行ログから後付け; 本ドキュメントの CLI は **LLM・クラスタを呼ばない**。

## コマンド

```bash
cd /mnt/hdd_data/bp23059/chaos-eater

# 3構成の manifest_inventory.csv（skaffold.yaml は集計対象外）
python3 -m pipeline_v0.src.run_manifest_analysis inventory --out manifest_inventory.csv

# コード上のトークン増加経路（JSON）
python3 -m pipeline_v0.src.run_manifest_analysis token-path-doc

# 4通りプレビュー + 共有棚卸し CSV
python3 -m pipeline_v0.src.run_pod_scale_preview --matrix --mock-logs \
  --sandbox /tmp/pods_phase1_preview

# 試行一覧 / エクスポート（API 不要）
python3 -m pipeline_v0.src.export_trial_logs list --sandbox sandbox --json
python3 -m pipeline_v0.src.export_trial_logs export --trial-id <ID> --out /tmp/trial.zip

# ZIP から phase_agent_usage.csv 再生成
python3 -m pipeline_v0.src.analyze_trial_bundle regenerate --bundle /tmp/trial.zip --out /tmp/regen

# 模擬比較 CSV（実測値ではない）
python3 -m pipeline_v0.src.run_manifest_analysis compare-mock --out-dir /tmp/ce_manifest_analysis_mock

# オフラインテスト一式
python3 pipeline_v0/scripts/run_offline_scale_tests.py
```

## manifest_inventory.csv の期待値（現行 examples）

| config_id | manifest files | K8s resources | Pods | Services |
| --- | ---: | ---: | ---: | ---: |
| nginx_pod_1 | 2 | 2 | 1 | 1 |
| nginx_pods_3 | 4 | 4 | 3 | 1 |
| nginx_pods_5 | 6 | 6 | 5 | 1 |

`k8s_summary_agent_expected_manifest_loops` は **要約ループ回数の設計上の下限**（YAML ファイル本数≒リソース数）。再試行は `agent_log.jsonl` で別カウント。

## 1 Pod 既存完走ログとの比較

過去の単体 `examples/nginx` 完走試行は、**試行開始時点のコミット・YAML ハッシュが記録されていなければ** 現行 `manifest_inventory` と厳密比較できない。欠損時は **再測定が必要** とし、0 や現行バイト数で補わない。

## 第2段階（Deployment / FE+BE）のオフライン検証

同じリポジトリで **既に実装済み**（実行は手動）。

```bash
python3 -m pipeline_v0.src.run_scale_preview --matrix --mock-logs --sandbox /tmp/scale_preview_<日付>
python3 -m pipeline_v0.src.run_manifest_analysis inventory --phase phase2 --out manifest_inventory_phase2.csv
python3 -m pipeline_v0.src.run_manifest_analysis inventory --phase all --out manifest_inventory_all.csv
```

Sock Shop / DB 付き Web は未実装。境界は `pipeline_v0/docs/PHASE2_WEB_SCALE_PLAN.md` を参照。