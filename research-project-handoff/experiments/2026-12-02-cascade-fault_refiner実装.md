# 2026-12-02 cascade fault_refiner 実装メモ

更新: 2026-12-02  
対象: refine_fault_params（FaultRefiner）だけの cascade。他エージェントは触らない。

## 何をしたか

- 安いモデルで障害パラメータを一度出す
- kubectl dry-run が失敗したら、高いモデルへ上げて直す（その fault については以降も高いモデル）
- 成功／escalate を cycle 配下に記録する

## 主指標（論文・実験）

1. 完走率（smoke PASS 後の C0 が completed になる割合）
2. escalate 率（fault 単位で安いモデルの dry-run が落ち、高いモデルへ上げた割合）
3. token は従（agent_log の model_name 付き）

## 条件

- Mesh=1、nginx C0、seed=42、temperature=0
- デフォルト: cheap = openai/gpt-4o-mini-2024-07-18、expensive = openai/gpt-4o-2024-08-06
- 完走のみを平均に使う。失敗は事例として残す

## 回し方

API を再起動したうえで:

```bash
python -m pipeline_v0.src.run_c0_official \
  --out-dir sandbox/nginx_c0_cascade_fr_YYYYMMDD_HHMMSS \
  --project-path examples/nginx \
  --model openai/gpt-4o-2024-08-06 \
  --cascade-fault-refiner
```

安いモデルを変えたいとき: `--cascade-cheap-model openai/gpt-4o-mini-2024-07-18`

## 記録ファイル（各 cycle）

- model_routing.json … cascade_fault_refiner の設定
- cascade_events.jsonl … cheap_ok / escalate / expensive_ok
- cascade_summary.json … escalate_count など要約
- logs/agent_log.jsonl … refine_fault_params_* の model_name

## 言ってよい／いけない

言ってよい: agent 表で hypothesis 内が厚い refine_fault_params に、一役割だけ cascade を入れた。

言ってはいけない: one-slot の結果が cascade の根拠である。hypothesis 全体を安くした。再計画も同時に変えた。

## まだやっていないこと

- 本実装の完走 N 本の集計
- escalate 率の本数値
- 再計画 cascade
