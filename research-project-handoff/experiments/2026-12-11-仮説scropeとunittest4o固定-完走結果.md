# 2026-12-11 仮説 cascade + scrope cascade、および unittest 4o 固定の完走結果

記録日: 2026-12-11。料金は `chaos_eater/utils/llms.py` の単価で、`agent_log.jsonl` の `type=add_log` から再計算（USD）。

共通設定（いずれも `examples/nginx`）:

- `--model openai/gpt-4o-2024-08-06`
- `--phase-model hypothesis=openai/gpt-4o-mini-2024-07-18`
- `--cascade-hypothesis`（cheap/expensive は mini → 4o）
- 本ごとに `env_heal` + smoke 後に C0（バッチ脚本）

---

## いま完走が揃っている条件（この MD の対象）

| 条件名 | 完走本数 | 期間（UTC） | 状態 |
|---|---:|---|---|
| **A. 仮説 cascade + scrope cascade** | 5 | 2026-12-10 11:19–12:21 | 完了 |
| **B. A + unittest 4o 固定**（`--cascade-unittest-disabled`） | 5 | 2026-12-11 03:46–05:09 | 完了（試行8、失敗3） |

### まだ完走5本を取っていないもの（参考）

| 内容 | 状態 |
|---|---|
| 仮説 cascade のみ（scrope なし）5本 | 2026-12-06 済（別 MD） |
| `examples/nginx-plus` での C0 | 実装・smoke 対応のみ。C0 未完走 |
| sockshop | 未着手（過去 Phase0 失敗記録のみ） |
| 障害固定を外す実験 | 未着手 |

---

## 条件 A: 仮説 cascade + `--cascade-scrope-adjustment`

追加したのは **再計画の `scrope_adjustment` のみ**（仮説 cascade は前回と同系統）。

| out ディレクトリ | cycle | 総 token | USD | サイクル時間(s) |
|---|---|---:|---:|---:|
| `nginx_c0_hyp_cascade_plus_scrope_r1_20261210_111927` | `cycle_20261210_111933` | 111571 | 0.19672 | 650.71 |
| `nginx_c0_hyp_cascade_plus_scrope_r2_20261210_113154` | `cycle_20261210_113200` | 112505 | 0.16810 | 719.92 |
| `nginx_c0_hyp_cascade_plus_scrope_r3_20261210_114624` | `cycle_20261210_114630` | 99980 | 0.16194 | 604.56 |
| `nginx_c0_hyp_cascade_plus_scrope_r4_20261210_115828` | `cycle_20261210_115834` | 92687 | 0.14677 | 598.68 |
| `nginx_c0_hyp_cascade_plus_scrope_r5_20261210_121034` | `cycle_20261210_121041` | 109103 | 0.18996 | 618.69 |

**5本平均**

| 総 token | 入力 | 出力 | USD | 呼び出し | サイクル時間(s) |
|---:|---:|---:|---:|---:|---:|
| 105169.2 | 96191.0 | 8978.2 | 0.17270 | 34.2 | 638.51 |

| phase | token | USD |
|---|---:|---:|
| preprocessing | 3606.2 | 0.01425 |
| hypothesis | 45505.8 | 0.03364 |
| experiment | 15620.6 | 0.04856 |
| experiment_replan | 21452.2 | 0.01885 |
| analysis | 4936.4 | 0.01651 |
| improvement | 5686.8 | 0.01645 |
| postprocessing | 8361.2 | 0.02443 |

**scrope / unittest（平均）**

| エージェント | 呼び出し | USD | cascade escalate（5本合計） |
|---|---:|---:|---|
| scrope_adjustment | 3.0 | 0.00284 | 0（すべて `cheap_ok` / mini） |
| unittest_writing_0 系 | 3.6 | 0.01487 | unittest escalate 合計 8 |

障害（5本とも）: `NetworkChaos.yaml`, `PodChaos.yaml`, `StressChaos.yaml`（各3種）

**朝の単発失敗（平均に含めない）**: `nginx_c0_hyp_cascade_plus_scrope_20261210_060805` → `MAX_MOD_COUNT_EXCEEDED: improvement exceeds the max_retries 3`

---

## 条件 B: 条件 A + `--cascade-unittest-disabled`

仮説の他エージェントは mini cascade のまま。**unittest_writing だけ `model_name`（4o）のみ**。mini→4o の unittest escalate を切る。

| out ディレクトリ | cycle | 総 token | USD | 備考 |
|---|---|---:|---:|---|
| `nginx_c0_hyp_scrope_ut4o_r1_20261211_034610` | `cycle_20261211_034616` | 93203 | 0.15317 | 完走 |
| `nginx_c0_hyp_scrope_ut4o_r2_20261211_035743` | `cycle_20261211_035749` | — | — | 失敗（analysis プロンプト） |
| `nginx_c0_hyp_scrope_ut4o_r3_20261211_040954` | `cycle_20261211_041002` | 104088 | 0.17899 | 完走 |
| `nginx_c0_hyp_scrope_ut4o_r4_20261211_042241` | `cycle_20261211_042251` | 96453 | 0.16619 | 完走 |
| `nginx_c0_hyp_scrope_ut4o_r5_20261211_043210` | `cycle_20261211_043219` | 99447 | 0.17537 | 完走 |
| `nginx_c0_hyp_scrope_ut4o_r6_20261211_044337` | — | — | — | 失敗 `mod_count_loop` |
| `nginx_c0_hyp_scrope_ut4o_r7_20261211_045058` | — | — | — | 失敗 `MAX_MOD_COUNT_EXCEEDED` |
| `nginx_c0_hyp_scrope_ut4o_r8_20261211_045953` | `cycle_20261211_045959` | 106996 | 0.19365 | 完走 |

**完走5本平均（r1, r3, r4, r5, r8）**

| 総 token | 入力 | 出力 | USD | 呼び出し | サイクル時間(s) |
|---:|---:|---:|---:|---:|---:|
| 100037.4 | 92114.6 | 7922.8 | 0.17347 | 32.2 | 562.22 |

| phase | token | USD |
|---|---:|---:|
| preprocessing | 3612.8 | 0.01429 |
| hypothesis | 39357.2 | 0.03210 |
| experiment | 15574.4 | 0.04850 |
| experiment_replan | 21563.0 | 0.01894 |
| analysis | 5261.8 | 0.01746 |
| improvement | 6017.8 | 0.01734 |
| postprocessing | 8650.4 | 0.02485 |

**scrope / unittest（平均）**

| エージェント | 呼び出し | USD | unittest escalate（5本合計） |
|---|---:|---:|---:|
| scrope_adjustment | 3.0 | 0.00285 | — |
| unittest_writing | 2.0 | 0.01587 | **0** |

---

## 条件横断（完走5本平均・USD）

| 条件 | 総 token | USD | 再計画 USD | scrope USD | unittest USD |
|---|---:|---:|---:|---:|---:|
| all-4o（参照・2026-12-06 集計） | 72864 | 0.23393 | 0.04051 | 0.02690 | 0.01346 |
| 仮説 cascade のみ（参照・2026-12-06） | 106523 | 0.23126 | 0.06986 | 0.04798 | 0.01881 |
| **A. 仮説 + scrope cascade** | 105169 | **0.17270** | 0.01885 | 0.00284 | 0.01487 |
| **B. A + unittest 4o 固定** | 100037 | **0.17347** | 0.01894 | 0.00285 | 0.01587 |

### 読み取り（事実のみ）

1. **scrope を mini cascade にした**（条件 A）と、再計画 USD が 0.06986（仮説のみ）→ 0.01885 まで下がった。scrope 自身の USD は 0.04798 → 0.00284。
2. **unittest を 4o 固定**（条件 B）でも、サイクル USD は条件 A とほぼ同じ（0.17270 → 0.17347）。unittest の escalate は 0 になり呼び出しは 3.6 → 2.0 だが、unittest USD は 0.01487 → 0.01587 と大きくは下がらなかった。
3. いまの勝ち筋のコストラインは **仮説 mini cascade + scrope mini cascade**（条件 A ≒ B）。all-4o や仮説のみ cascade より安い。

---

## CLI 例

**条件 A**

```bash
python3 -m pipeline_v0.src.run_c0_official \
  --project-path examples/nginx \
  --model openai/gpt-4o-2024-08-06 \
  --phase-model hypothesis=openai/gpt-4o-mini-2024-07-18 \
  --cascade-hypothesis \
  --cascade-scrope-adjustment \
  --cascade-cheap-model openai/gpt-4o-mini-2024-07-18 \
  --cascade-expensive-model openai/gpt-4o-2024-08-06 \
  --out-dir sandbox/nginx_c0_hyp_cascade_plus_scrope_$(date -u +%Y%m%d_%H%M%S)
```

**条件 B**

```bash
python3 -m pipeline_v0.src.run_c0_official \
  ...（上と同じ）... \
  --cascade-unittest-disabled \
  --out-dir sandbox/nginx_c0_hyp_scrope_ut4o_$(date -u +%Y%m%d_%H%M%S)
```

バッチログ: `sandbox/hyp_scrope_batch_20261210/batch.log`, `sandbox/hyp_scrope_ut4o_batch_20261211/batch.log`（git 外）

---

## 関連

- `research-project-handoff/experiments/2026-12-06-仮説カスケード完走5本の結果と考察.md`
- `research-project-handoff/experiments/2026-12-07-今後方針-テストケースと研究の進め方.md`