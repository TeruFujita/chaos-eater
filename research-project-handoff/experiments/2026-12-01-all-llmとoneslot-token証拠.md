# 証拠用トークン集計（nginx C0 / ラボ環境）

## 前提

- 環境: 研究室ラボ（論文評価環境とは別）
- モデル: `openai/gpt-4o-2024-08-06`
- seed=42, temperature=0.0
- Mesh controller replicas: all-LLM は Mesh=1。one-slot も同系統ラボ条件
- 集計元: 各 cycle の `logs/agent_log.jsonl`（input+output）

## 1. 条件ごとの総トークン（各完走5本）

### all-LLM

| # | out | cycle | 総token | input | output |
|---:|---|---|---:|---:|---:|
| 1 | `sandbox/nginx_c0_all_llm_20261124_082324` | `sandbox/cycle_20261124_082822` | 51867 | 46133 | 5734 |
| 2 | `sandbox/nginx_c0_all_llm_mesh1_20261129_035957` | `sandbox/cycle_20261129_040002` | 82533 | 74988 | 7545 |
| 3 | `sandbox/nginx_c0_all_llm_mesh1_20261129_074821` | `sandbox/cycle_20261129_074830` | 63727 | 57649 | 6078 |
| 4 | `sandbox/nginx_c0_all_llm_mesh1_20261129_081629` | `sandbox/cycle_20261129_081637` | 80140 | 73135 | 7005 |
| 5 | `sandbox/nginx_c0_all_llm_mesh1_20261129_082340` | `sandbox/cycle_20261129_082349` | 86053 | 77904 | 8149 |

- 平均総token: **72864.0**（input 65961.8 / output 6902.2）

### verify=code

| # | out | cycle | 総token | input | output |
|---:|---|---|---:|---:|---:|
| 1 | `sandbox/nginx_c0_verify_code_20261123_070026` | `sandbox/cycle_20261123_070038` | 49701 | 45251 | 4450 |
| 2 | `sandbox/nginx_c0_verify_code_20261123_140557` | `sandbox/cycle_20261123_140606` | 41891 | 37303 | 4588 |
| 3 | `sandbox/nginx_c0_verify_code_20261123_145521_r1` | `sandbox/cycle_20261123_145529` | 61255 | 55289 | 5966 |
| 4 | `sandbox/nginx_c0_verify_code_20261124_061638_x1` | `sandbox/cycle_20261124_061647` | 41963 | 37325 | 4638 |
| 5 | `sandbox/nginx_c0_verify_code_20261124_062502_x2` | `sandbox/cycle_20261124_062528` | 56441 | 50925 | 5516 |

- 平均総token: **50250.2**（input 45218.6 / output 5031.6）

### inject=code

| # | out | cycle | 総token | input | output |
|---:|---|---|---:|---:|---:|
| 1 | `sandbox/nginx_c0_inject_code_20261126_062853` | `sandbox/cycle_20261126_062901` | 61477 | 54956 | 6521 |
| 2 | `sandbox/nginx_c0_inject_code_20261126_064050` | `sandbox/cycle_20261126_064055` | 61195 | 54441 | 6754 |
| 3 | `sandbox/nginx_c0_inject_code_20261126_064955` | `sandbox/cycle_20261126_065002` | 63073 | 56246 | 6827 |
| 4 | `sandbox/nginx_c0_inject_code_20261126_070645` | `sandbox/cycle_20261126_070650` | 60770 | 54371 | 6399 |
| 5 | `sandbox/nginx_c0_inject_code_20261126_071729` | `sandbox/cycle_20261126_071736` | 68879 | 60505 | 8374 |

- 平均総token: **63078.8**（input 56103.8 / output 6975.0）

### repair=code

| # | out | cycle | 総token | input | output |
|---:|---|---|---:|---:|---:|
| 1 | `sandbox/nginx_c0_repair_code_20261127_042601` | `sandbox/cycle_20261127_042609` | 77389 | 70421 | 6968 |
| 2 | `sandbox/nginx_c0_repair_code_20261127_153848` | `sandbox/cycle_20261127_153856` | 79758 | 72561 | 7197 |
| 3 | `sandbox/nginx_c0_repair_code_20261127_155553` | `sandbox/cycle_20261127_155558` | 79313 | 72114 | 7199 |
| 4 | `sandbox/nginx_c0_repair_code_20261127_161005` | `sandbox/cycle_20261127_161013` | 57608 | 51896 | 5712 |
| 5 | `sandbox/nginx_c0_repair_code_20261127_161614` | `sandbox/cycle_20261127_161618` | 78662 | 71485 | 7177 |

- 平均総token: **74546.0**（input 67695.4 / output 6850.6）

### 平均総tokenの一覧

| 条件 | #1 | #2 | #3 | #4 | #5 | 平均 |
|---|---:|---:|---:|---:|---:|---:|
| all-LLM | 51867 | 82533 | 63727 | 80140 | 86053 | 72864.0 |
| verify=code | 49701 | 41891 | 61255 | 41963 | 56441 | 50250.2 |
| inject=code | 61477 | 61195 | 63073 | 60770 | 68879 | 63078.8 |
| repair=code | 77389 | 79758 | 79313 | 57608 | 78662 | 74546.0 |

all-LLM 平均との差（条件平均 − all-LLM平均）:

| 条件 | 差 |
|---|---:|
| all-LLM | +0.0 |
| verify=code | -22613.8 |
| inject=code | -9785.2 |
| repair=code | +1682.0 |

## 2. all-LLM 各 phase トークン（5本それぞれ）

値は input+output。

### all-LLM #1

- out: `sandbox/nginx_c0_all_llm_20261124_082324`
- cycle: `sandbox/cycle_20261124_082822`
- 総token: **51867**（in 46133 / out 5734）

| phase | input | output | total | calls | 総に占める% |
|---|---:|---:|---:|---:|---:|
| preprocessing | 2924 | 674 | 3598 | 5 | 6.9% |
| hypothesis | 13271 | 1800 | 15071 | 7 | 29.1% |
| experiment | 10684 | 1223 | 11907 | 5 | 23.0% |
| experiment_replan | 6345 | 759 | 7104 | 2 | 13.7% |
| analysis | 3081 | 546 | 3627 | 1 | 7.0% |
| improvement | 4079 | 335 | 4414 | 1 | 8.5% |
| postprocessing | 5749 | 397 | 6146 | 1 | 11.8% |

### all-LLM #2

- out: `sandbox/nginx_c0_all_llm_mesh1_20261129_035957`
- cycle: `sandbox/cycle_20261129_040002`
- 総token: **82533**（in 74988 / out 7545）

| phase | input | output | total | calls | 総に占める% |
|---|---:|---:|---:|---:|---:|
| preprocessing | 2908 | 722 | 3630 | 5 | 4.4% |
| hypothesis | 28401 | 3348 | 31749 | 12 | 38.5% |
| experiment | 14582 | 1121 | 15703 | 5 | 19.0% |
| experiment_replan | 13349 | 1134 | 14483 | 4 | 17.5% |
| analysis | 3908 | 570 | 4478 | 1 | 5.4% |
| improvement | 4932 | 343 | 5275 | 1 | 6.4% |
| postprocessing | 6908 | 307 | 7215 | 1 | 8.7% |

### all-LLM #3

- out: `sandbox/nginx_c0_all_llm_mesh1_20261129_074821`
- cycle: `sandbox/cycle_20261129_074830`
- 総token: **63727**（in 57649 / out 6078）

| phase | input | output | total | calls | 総に占める% |
|---|---:|---:|---:|---:|---:|
| preprocessing | 2906 | 687 | 3593 | 5 | 5.6% |
| hypothesis | 18534 | 1979 | 20513 | 8 | 32.2% |
| experiment | 11227 | 1193 | 12420 | 5 | 19.5% |
| experiment_replan | 11507 | 906 | 12413 | 3 | 19.5% |
| analysis | 3232 | 572 | 3804 | 1 | 6.0% |
| improvement | 4254 | 312 | 4566 | 1 | 7.2% |
| postprocessing | 5989 | 429 | 6418 | 1 | 10.1% |

### all-LLM #4

- out: `sandbox/nginx_c0_all_llm_mesh1_20261129_081629`
- cycle: `sandbox/cycle_20261129_081637`
- 総token: **80140**（in 73135 / out 7005）

| phase | input | output | total | calls | 総に占める% |
|---|---:|---:|---:|---:|---:|
| preprocessing | 2925 | 720 | 3645 | 5 | 4.5% |
| hypothesis | 27216 | 2718 | 29934 | 12 | 37.4% |
| experiment | 13310 | 1290 | 14600 | 5 | 18.2% |
| experiment_replan | 13858 | 1125 | 14983 | 4 | 18.7% |
| analysis | 3788 | 585 | 4373 | 1 | 5.5% |
| improvement | 4827 | 326 | 5153 | 1 | 6.4% |
| postprocessing | 7211 | 241 | 7452 | 1 | 9.3% |

### all-LLM #5

- out: `sandbox/nginx_c0_all_llm_mesh1_20261129_082340`
- cycle: `sandbox/cycle_20261129_082349`
- 総token: **86053**（in 77904 / out 8149）

| phase | input | output | total | calls | 総に占める% |
|---|---:|---:|---:|---:|---:|
| preprocessing | 2908 | 691 | 3599 | 5 | 4.2% |
| hypothesis | 28055 | 3309 | 31364 | 12 | 36.4% |
| experiment | 14581 | 1237 | 15818 | 5 | 18.4% |
| experiment_replan | 14288 | 1495 | 15783 | 4 | 18.3% |
| analysis | 4525 | 545 | 5070 | 1 | 5.9% |
| improvement | 5525 | 324 | 5849 | 1 | 6.8% |
| postprocessing | 8022 | 548 | 8570 | 1 | 10.0% |

## 3. all-LLM phase 総token 横断表（5本）

| phase | #1 | #2 | #3 | #4 | #5 | 平均 |
|---|---:|---:|---:|---:|---:|---:|
| preprocessing | 3598 | 3630 | 3593 | 3645 | 3599 | 3613.0 |
| hypothesis | 15071 | 31749 | 20513 | 29934 | 31364 | 25726.2 |
| experiment | 11907 | 15703 | 12420 | 14600 | 15818 | 14089.6 |
| experiment_replan | 7104 | 14483 | 12413 | 14983 | 15783 | 12953.2 |
| analysis | 3627 | 4478 | 3804 | 4373 | 5070 | 4270.4 |
| improvement | 4414 | 5275 | 4566 | 5153 | 5849 | 5051.4 |
| postprocessing | 6146 | 7215 | 6418 | 7452 | 8570 | 7160.2 |
| **TOTAL** | 51867 | 82533 | 63727 | 80140 | 86053 | 72864.0 |

## 4. all-LLM phase 平均の構成比

| phase | 平均token | 平均総tokenに占める% |
|---|---:|---:|
| preprocessing | 3613.0 | 4.96% |
| hypothesis | 25726.2 | 35.31% |
| experiment | 14089.6 | 19.34% |
| experiment_replan | 12953.2 | 17.78% |
| analysis | 4270.4 | 5.86% |
| improvement | 5051.4 | 6.93% |
| postprocessing | 7160.2 | 9.83% |

- hypothesis + experiment + experiment_replan 平均合計: **52769.0**（全体の **72.4%**）

## 5. one-slot 各条件の phase 平均token（参考）

### verify=code（5本平均）

| phase | 平均token | 平均総に占める% |
|---|---:|---:|
| preprocessing | 3616.2 | 7.20% |
| hypothesis | 6825.4 | 13.58% |
| experiment | 11171.2 | 22.23% |
| experiment_replan | 13530.6 | 26.93% |
| analysis | 3675.6 | 7.31% |
| improvement | 5721.8 | 11.39% |
| postprocessing | 5709.4 | 11.36% |

- 平均総token: **50250.2**

### inject=code（5本平均）

| phase | 平均token | 平均総に占める% |
|---|---:|---:|
| preprocessing | 3615.6 | 5.73% |
| hypothesis | 18518.0 | 29.36% |
| experiment | 13946.2 | 22.11% |
| experiment_replan | 9073.6 | 14.38% |
| analysis | 4690.4 | 7.44% |
| improvement | 5451.0 | 8.64% |
| postprocessing | 7784.0 | 12.34% |

- 平均総token: **63078.8**

### repair=code（5本平均）

| phase | 平均token | 平均総に占める% |
|---|---:|---:|
| preprocessing | 3600.0 | 4.83% |
| hypothesis | 28224.6 | 37.86% |
| experiment | 14744.4 | 19.78% |
| experiment_replan | 15057.0 | 20.20% |
| analysis | 4834.0 | 6.48% |
| improvement | 0.0 | 0.00% |
| postprocessing | 8086.0 | 10.85% |

- 平均総token: **74546.0**

## 6. 他エージェント向け要約

- all-LLM 平均総token: **72864.0**
- verify=code 平均総token: **50250.2**
- inject=code 平均総token: **63078.8**
- repair=code 平均総token: **74546.0**
- one-slot（verify/inject/repair）だけでは総tokenは大きく下がらない
- all-LLM では hypothesis / experiment / experiment_replan が支配的（合計おおよそ7割）

