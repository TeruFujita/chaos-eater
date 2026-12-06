# 研究拡張（この fork について）

本リポジトリは [ntt-dkiku/chaos-eater](https://github.com/ntt-dkiku/chaos-eater) の **研究用フォーク**（[@TeruFujita](https://github.com/TeruFujita) / 藤田直輝）です。

**提案実装は主に `pipeline_v0/`。** 公式の `chaos_eater/` 等は原則変更しないが、次の実行不能バグだけ例外で直している。

### 公式ツリーへの例外修正（2026-10-09）

| 変更 | 内容 |
|------|------|
| `chaos_eater/ce_tools/k8s/templates/k8s_pod_template.j2` | コンテナ名を `{{ pod_name }}-container` → 固定 `k8sapi` |
| `chaos_eater/ce_tools/k6/templates/k6_pod_template.j2` | 同上 → 固定 `k6` |
| `chaos_eater/hypothesis/steady_states/llm_agents/utils.py` | Pod 名が `-pod` 付与後も 63 文字以内になるよう切り詰め |

**理由:** 仮説フェーズの VaC 用 Pod が、長い steady state 名でコンテナ名 63 文字超 → apply 拒否 → 公式サイクルが完走不能。  
**触っていないもの:** LLM 配置・プロンプト・直しロジック。  
**実験の書き方:** この修正入りで測った値は「upstream と完全同一」とは書かず、「名前長修正あり」と明記する。比較実験では公式側・提案側とも同じ修正入りバイナリで揃える。

### 公式ツリーへの例外修正（2026-10-23・Workflow 完了待ち）

| 変更 | 内容 |
|------|------|
| `chaos_eater/experiment/experimenter.py` | `Accomplished == "True"` まで待つ。未作成中は継続待ち。Pod 未検出時の例外を DeadlineExceed と分岐 |

**理由:** apply 直後の Accomplished 未作成を完了と誤判定し、偽 `WORKFLOW_DEADLINE_EXCEEDED` になるレース。LLM/計画ロジックは未変更。  
**実験の書き方:** 「upstream + 名前長修正 + 完了待ち修正」。詳細は `research-project-handoff/notes/weekly-2026-10-23.md`。

### 履歴（撤回）2026-10-19 実行環境パッチ

Streamlit stub / LLM 遅延 import / compose スレッド制限は論文忠実性のため**撤回済み**（履歴のみ）。再ストール時は git 非載荷の env 制限を開示付きで再検討可。

- C0 = 公式 ChaosEater サイクル（本 fork では名前長＋完了待ち修正入り）  
- C1–C4 = `python -m pipeline_v0 ...`  
- 評価プロトコル: 論文同一（NGINX / SOCKSHOP）。障害5ケース並べは主評価にしない。

詳細は [`pipeline_v0/README.md`](./pipeline_v0/README.md)。README 先頭にも研究用フォークである旨を記載しています。

## remotes

- `origin` = https://github.com/TeruFujita/chaos-eater.git（この fork）  
- `upstream` = https://github.com/ntt-dkiku/chaos-eater.git（公式）
