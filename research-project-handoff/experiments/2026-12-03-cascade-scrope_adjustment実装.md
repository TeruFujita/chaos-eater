# 2026-12-03 cascade scrope_adjustment 実装メモ

更新: 2026-12-03  
対象: scrope_adjustment（experiment_replan の scope 調整）だけの cascade。他エージェントは触らない。

## 何をしたか

- 安いモデルで fault selector（scope）を一度出す
- selector が空／無効なら、高いモデルへ上げて出し直す
- 判定（criterion / reason / models / escalate 有無）を cycle と agent_log に残す
- unittest 調整など再計画の他枠は phase の通常モデルのまま

## 上げ条件（criterion）

`selector_nonempty_valid` … selector が None / 空文字 / 空 dict ではないこと。

## 主指標

1. 完走率（smoke PASS 後の C0 が completed になる割合）
2. escalate 率（fault 単位で安いモデルの selector が無効→高いモデルへ上げた割合）
3. token は従（agent_log の model_name 付き。scrope_adjustment の寄与）

## 条件

- Mesh=1、nginx C0、seed=42、temperature=0
- デフォルト: cheap = openai/gpt-4o-mini-2024-07-18、expensive = openai/gpt-4o-2024-08-06
- 完走のみを平均に使う。失敗は事例として残す
- fault_refiner cascade とは同時に入れない（枠を切り分ける）

## 回し方

API を再起動したうえで:

```bash
python -m pipeline_v0.src.run_c0_official \
  --out-dir sandbox/nginx_c0_cascade_scope_YYYYMMDD_HHMMSS \
  --project-path examples/nginx \
  --model openai/gpt-4o-2024-08-06 \
  --cascade-scrope-adjustment
```

安いモデルを変えたいとき: `--cascade-cheap-model openai/gpt-4o-mini-2024-07-18`

## 記録ファイル（各 cycle）

- model_routing.json … cascade_scrope_adjustment の設定
- cascade_events.jsonl … cheap_ok / escalate / expensive_ok（同一ファイルに他 cascade も追記されうる）
- cascade_summary_scrope_adjustment.json … escalate_count など要約
- logs/agent_log.jsonl … cascade_judgment と scrope_adjustment の model_name

## 言ってよい／いけない

言ってよい: agent 表で厚い scrope_adjustment に、一役割だけ cascade を入れた。fault_refiner は易しい枠の対照例。

言ってはいけない: 再計画全体を安くした。unittest 調整も cascade した。all-mini と同じ主張である。

## まだやっていないこと

- 本実装の完走 N 本の集計
- escalate 率の本数値
- all-mini との対照集計
