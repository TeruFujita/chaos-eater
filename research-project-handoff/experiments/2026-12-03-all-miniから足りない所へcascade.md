# 2026-12-03 方針: 全部小型 → 足りない所だけ大型 cascade

## 上げ判定（前回 fault_refiner）の復習
障害パラメータ作成後の kubectl dry-run が通るか。通れば小型のまま、通らなければ大型へ。

## 今回の進め方
1. 全エージェントを gpt-4o-mini-2024-07-18 のみで回す（cascade なし）
2. 完走率と、落ちた／何度もやり直した役割を記録する
3. 「小型では足りない」場所だけ gpt-4o へ上げる cascade を設計する

fault_refiner 限定 cascade は、厚いが判定が易しく小型で足りた。全部小型は「足りない場所」を事実で探す段階。


## cascade 判定のログ（必須）

判定は次に残す（次回 cascade 実行から agent_log にも出す。API 再起動後に有効）。

1. cycle 配下の cascade_events.jsonl … 1判定1行（action / criterion / reason / from_model / to_model / dry_run_ok など）
2. cycle 配下の cascade_summary.json … 集計（escalate_count 等）
3. logs/agent_log.jsonl … type が cascade_judgment の行（同じ判定を本流ログにミラー）

criterion（fault_refiner）: kubectl_apply_dry_run_server  
action: cheap_ok | escalate | expensive_ok

全部小型 baseline では cascade 判定行は出ない。落ちた phase/agent は通常の job status と agent_log の add_log で追う。

## 試行ログ
| # | out | cycle | status | 落ちた場所 / メモ |
|---|---|---|---|---|
| 1 | nginx_c0_all_mini_20261203_045426 | cycle_20261203_045432 | failed | hypothesis / unittest。code が null／空のままファイル書き込みし write(None) 相当で落ちた。能力不足判定の前の実装落ち。unittest 生成側で空 code を拒否する修正を入れた。API 再起動後に #2 を回す |
| 2 | nginx_c0_all_mini_20261204_072015 | cycle_20261204_072023 | failed | cascade なし。再び hypothesis/unittest_agent_0 で空 code（ValueError で明示停止）。不足信号は unittest 系 |
| 3 | nginx_c0_all_mini_cascade_20261204_072135 | cycle_20261204_072142 | failed | 全 phase=mini + FR/scrope cascade。hypothesis で `SteadyState.threshold` が str 以外（validation error）。unittest 以前。FR/scrope cascade 未到達 |
| 4 | nginx_c0_all_mini_th_ut_cascade_20261204_074132 | cycle_20261204_074140 | cancelled | threshold + unittest cascade 途中でユーザ停止。完走指標には入れない |

## ログから見た「次の枠」候補（全部 4o 完走5本）

calls が平均 1 超かつ token が大きい順の要点:

1. scrope_adjustment（再計画）… 平均 token 約 9943、calls 約 1.8。総量本命候補。単位は太い。  
2. refine_fault_params … すでに cascade 済。dry-run では小型で足りたので「不足枠」探しからは外す。  
3. state_inspection / unittest_writing / unittest_adjustment / threshold / steady_state_draft … calls 約 1.6。仮説・再計画まわりのループ型。  
4. overall_summary は token 大だが calls 約 1.0 なので、今の「呼び出し多い」規準では後回し。

今日の全部 mini #1 が最初に当たったのは unittest 付近。修正後の再実行で、不足が unittest か先へ進んで再計画かで次の cascade 接続先を決める。

## 今日の一文

易しい単一 cascade では全体は下がらない。複雑で足りない枠に cascade する。その枠は全部 mini で探してから載せる。
