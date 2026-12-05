# 2026-12-02 all-LLM agent 別 token 表（Mesh=1・完走5本）

更新: 2026-12-02  
位置づけ: 第2段の単位そろえ証拠。one-slot の根拠には使わない。cascade 対象は本表を見てから選ぶ（表の前の候補は refine_fault_params 系。外れたら捨てる）。

## 前提

- 条件: nginx C0、全部 LLM、Mesh=1、モデル openai/gpt-4o-2024-08-06、seed=42、temperature=0.0
- 数値: 完走5本のみ。各 cycle の logs/agent_log.jsonl の input+output
- 集計単位: agent_name（ログに出る名前のまま。typo 含む）

## 対象サイクル

| # | out ディレクトリ | cycle | 総 token |
|---|---|---|---:|
| 1 | nginx_c0_all_llm_20261124_082324 | cycle_20261124_082822 | 51867 |
| 2 | nginx_c0_all_llm_mesh1_20261129_035957 | cycle_20261129_040002 | 82533 |
| 3 | nginx_c0_all_llm_mesh1_20261129_074821 | cycle_20261129_074830 | 63727 |
| 4 | nginx_c0_all_llm_mesh1_20261129_081629 | cycle_20261129_081637 | 80140 |
| 5 | nginx_c0_all_llm_mesh1_20261129_082340 | cycle_20261129_082349 | 86053 |

平均総 token: **72864.0**

## 段階（phase）平均の目安

| phase | 平均 token | 総に占める% |
|---|---:|---:|
| hypothesis | 25726.2 | 35.3% |
| experiment | 14089.6 | 19.3% |
| experiment_replan | 12953.2 | 17.8% |
| postprocessing | 7160.2 | 9.8% |
| improvement | 5051.4 | 6.9% |
| analysis | 4270.4 | 5.9% |
| preprocessing | 3613.0 | 5.0% |

hyp + exp + replan でおよそ 7 割、という従来の目安と一致する。

## 全 agent 平均（5本・降順）

| agent | 平均 token | 総に占める% | 平均 calls | 主 phase |
|---|---:|---:|---:|---|
| scrope_adjustment | 9942.8 | 13.6% | 1.8 | experiment_replan |
| refine_fault_params_0 | 8263.6 | 11.3% | 1.8 | hypothesis |
| overall_summary | 7160.2 | 9.8% | 1.0 | postprocessing |
| improvement_0 | 5051.4 | 6.9% | 1.0 | improvement |
| analysis_0 | 4270.4 | 5.9% | 1.0 | analysis |
| state_inspection_0 | 3813.6 | 5.2% | 1.6 | hypothesis |
| fault_injection_plan | 3431.0 | 4.7% | 1.0 | experiment |
| fault_scenario_assumption | 3135.2 | 4.3% | 1.0 | hypothesis |
| post_validation_plan | 3047.2 | 4.2% | 1.0 | experiment |
| pre_validation_plan | 3041.2 | 4.2% | 1.0 | experiment |
| unittest_adjustment_0 | 3010.4 | 4.1% | 1.6 | experiment_replan |
| time_schedule | 3002.0 | 4.1% | 1.0 | experiment |
| threshold_definition | 2909.6 | 4.0% | 1.6 | hypothesis |
| unittest_writing_0 | 2843.2 | 3.9% | 1.6 | hypothesis |
| steady_state_draft | 2768.6 | 3.8% | 1.6 | hypothesis |
| steady_state_completion_check | 1992.4 | 2.7% | 1.0 | hypothesis |
| plan_summary | 1568.2 | 2.2% | 1.0 | experiment |
| k8s_summary | 1354.0 | 1.9% | 2.0 | preprocessing |
| k8s_weaknesses | 835.8 | 1.1% | 1.0 | preprocessing |
| k8s_app | 795.6 | 1.1% | 1.0 | preprocessing |
| ce_instruction_summary | 627.6 | 0.9% | 1.0 | preprocessing |

### 各本の内訳（上位と hypothesis 主要）

| agent | #1 | #2 | #3 | #4 | #5 |
|---|---:|---:|---:|---:|---:|
| scrope_adjustment | 5090 | 10790 | 10427 | 11649 | 11758 |
| refine_fault_params_0 | 3152 | 10139 | 8441 | 9505 | 10081 |
| overall_summary | 6146 | 7215 | 6418 | 7452 | 8570 |
| improvement_0 | 4414 | 5275 | 4566 | 5153 | 5849 |
| analysis_0 | 3627 | 4478 | 3804 | 4373 | 5070 |
| state_inspection_0 | 2375 | 4882 | 2387 | 4642 | 4782 |
| fault_scenario_assumption | 2645 | 3549 | 2700 | 3262 | 3520 |
| threshold_definition | 1736 | 3658 | 1781 | 3767 | 3606 |
| unittest_writing_0 | 1866 | 3780 | 1877 | 2978 | 3715 |
| steady_state_draft | 1344 | 3736 | 1335 | 3758 | 3670 |
| steady_state_completion_check | 1953 | 2005 | 1992 | 2022 | 1990 |

## hypothesis 内だけ（単位そろえ・優先読み）

hypothesis 平均合計 25726.2 に対する内訳。

| agent | 平均 token | hyp 内% | 平均 calls | 5本それぞれの total |
|---|---:|---:|---:|---|
| refine_fault_params_0 | 8263.6 | 32.1% | 1.8 | 3152, 10139, 8441, 9505, 10081 |
| state_inspection_0 | 3813.6 | 14.8% | 1.6 | 2375, 4882, 2387, 4642, 4782 |
| fault_scenario_assumption | 3135.2 | 12.2% | 1.0 | 2645, 3549, 2700, 3262, 3520 |
| threshold_definition | 2909.6 | 11.3% | 1.6 | 1736, 3658, 1781, 3767, 3606 |
| unittest_writing_0 | 2843.2 | 11.1% | 1.6 | 1866, 3780, 1877, 2978, 3715 |
| steady_state_draft | 2768.6 | 10.8% | 1.6 | 1344, 3736, 1335, 3758, 3670 |
| steady_state_completion_check | 1992.4 | 7.7% | 1.0 | 1953, 2005, 1992, 2022, 1990 |

## 本表から言えること／言えないこと

**言える**

- 全部 LLM・完走・Mesh=1 の範囲で、agent 単位の所在が読める。
- hypothesis 内では refine_fault_params_0 が最も厚い（hyp の約3割、全体の約11%）。
- 全体ランキングでは scrope_adjustment（experiment_replan）が平均ではさらに厚い（約14%）。ただし再計画は仕事が太い・単位が読みにくい、という従来の注意が残る。
- SteadyState 系（steady_state_draft / completion_check / unittest_writing など）は hypothesis 内でもまとまって厚いが、調べ方枠のコード化でゼロにできた系と重なる部分があり、小型 LLM の最初の cascade 対象にはしない、という方針と両立する。

**言えない**

- この表だけで cascade 対象が確定した、とは言わない（選び方の規準を表に当てはめたうえでの候補提示に留める）。
- one-slot の残差が cascade の必然である、とも言わない。
- scrope_adjustment が一番だから最初にそこへ cascade、とも自動では言わない（単位・役割の太さの問題が残る）。

## 候補の読み（表の後・まだ介入はしない）

規準の目安: token が大きい／一つの役割に近い／完走で繰り返し出る／すでにコードでゼロになっていない。

- refine_fault_params_0: hypothesis 内で最厚。単一役割に近い。表の前の候補と矛盾しない。**第一候補として残る。**
- scrope_adjustment: 全体平均では最厚だが、再計画段階に属し仕事が太い。第二候補以降が安全、という既存方針と整合。
- overall_summary / improvement_0 / analysis_0: 厚いが「まとめ・改善・分析」で cascade の最初の切り分けとしては後回し。

次の作業は、上記を踏まえて一対象を明示的に選び、完走率・escalate 率を主指標にした cascade 設計に進むこと。本表自体は所在の証拠であり、介入結果ではない。
