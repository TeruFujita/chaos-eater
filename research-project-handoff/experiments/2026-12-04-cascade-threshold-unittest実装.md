# 2026-12-04 cascade threshold / unittest 実装メモ

更新: 2026-12-04  
対象: hypothesis の `threshold_definition` と `unittest_writing` に cascade。all-mini で足りなかった枠。

## 上げ条件

| エージェント | criterion | 上げるとき |
|--------------|-----------|------------|
| threshold_definition | `threshold_nonempty_str` | threshold が非空 str でない（型崩れ・空） |
| unittest_writing | `nonempty_code_or_pod_pass` | 空 code、または cheap での pod 実行失敗 |

unittest は escalate 後、修正ループも expensive のまま。

## 回し方（全部 mini 土台）

API 再起動後:

```bash
export PATH="$HOME/.local/bin:$PATH"
python3 -m pipeline_v0.src.run_c0_official \
  --out-dir sandbox/nginx_c0_all_mini_th_ut_cascade_YYYYMMDD_HHMMSS \
  --project-path examples/nginx \
  --model openai/gpt-4o-mini-2024-07-18 \
  --cascade-threshold \
  --cascade-unittest \
  --cascade-cheap-model openai/gpt-4o-mini-2024-07-18 \
  --cascade-expensive-model openai/gpt-4o-2024-08-06
```

## 記録

- model_routing.json … cascade_threshold / cascade_unittest
- cascade_events.jsonl
- cascade_summary_threshold.json / cascade_summary_unittest.json
- agent_log の cascade_judgment

## 主指標

完走率、escalate 率（枠ごと）、全体／枠の概算 USD（完走のみ）
