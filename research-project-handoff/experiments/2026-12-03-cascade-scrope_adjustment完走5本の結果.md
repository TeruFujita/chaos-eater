# 2026-12-03 cascade（scrope_adjustment 限定）完走5本の結果

更新: 2026-12-03  
条件の要約: nginx C0、Mesh=1、既定モデルは gpt-4o-2024-08-06、scrope_adjustment（experiment_replan の scope 調整）だけ最初に gpt-4o-mini-2024-07-18 を使い、selector が空／無効のときだけ 4o へ上げる。unittest 再調整など他エージェントは 4o のまま。seed=42、temperature=0。数値は完走のみ。仮説 unittest 失敗1件と ENV 途中失敗は cascade 指標に入れない。

上げ条件（criterion）: `selector_nonempty_valid`

---

## 結論を先に

1. **cascade 枠は実装どおり動いた。** 完走5本すべてで scrope_adjustment が mini を使い、判定ログ（cheap_ok）が残った。  
2. **escalate は 0/5。** 上げる必要が一度もなかった（fault 単位でも 0）。  
3. **scrope_adjustment 枠のドル費用だけは大きく下がっている**（同 token を 4o 単価にした仮定比で約 94%減）。  
4. **サイクル全体の費用も、同じ token を全部 4o にした仮定より平均約 11%安い。** ただしこれは「この5本の中での対実効 cascade 差分」であり、過去の全部4o平均との厳密な横断比較ではない（総 token 自体が本ごとにぶれる）。

fault_refiner 限定 cascade と同じ型の結果である（枠は効く／escalate は起きない／全体の劇的削減はまだ言えない）。

---

## 主指標のまとめ（完走5本）

| 指標 | 値 |
|------|-----|
| 完走（replan / scrope 到達） | 5 |
| escalate した完走 | 0 |
| escalate 率 | 0/5 = 0% |
| 各本の cheap_ok（fault 数） | いずれも 2（合計 10） |
| サイクル平均総 token | 約 85782 |
| サイクル平均概算 USD | 約 0.243 |
| 同 token を全部 4o にした仮定 USD | 約 0.273（差約 −0.030、約 11%安） |
| scrope 枠の平均概算 USD | 約 0.00191 |
| 同枠を 4o 単価にした仮定 USD | 約 0.0319（枠だけ約 94%減） |
| scrope 枠の平均 token | 約 12069 |

費用換算単価（公開表の目安）:

- gpt-4o-2024-08-06: input 2.50 USD / 1M、output 10.00 USD / 1M  
- gpt-4o-mini-2024-07-18: input 0.15 USD / 1M、output 0.60 USD / 1M  

---

## 本ごとの内訳（完走のみ）

| 通番 | out | 総 token | 概算 USD | 全部4o仮定 | scrope token | scrope USD | escalate |
|------|-----|--------:|--------:|----------:|-------------:|-----------:|---------:|
| 1 | `…054316` | 97233 | 0.285 | 0.316 | 12337 | 0.00195 | 0 |
| 2 | `…123118` | 85179 | 0.239 | 0.269 | 12209 | 0.00194 | 0 |
| 3 | `…124452` | 82268 | 0.229 | 0.259 | 11858 | 0.00188 | 0 |
| 4 | `…125847` | 82600 | 0.230 | 0.259 | 11872 | 0.00188 | 0 |
| 5 | `…130904` | 81631 | 0.230 | 0.259 | 12071 | 0.00191 | 0 |
| 平均 | | 85782 | 0.243 | 0.273 | 12069 | 0.00191 | 0 |

各本とも cascade イベントは `cheap_ok` × 2（典型的には PodChaos / StressChaos など fault 2本）。model はすべて `gpt-4o-mini-2024-07-18`。

cycle 例:

- 1: `sandbox/cycle_20261203_054323`
- 2: `sandbox/cycle_20261203_123637`
- 3: `sandbox/cycle_20261203_124500`
- 4: `sandbox/cycle_20261203_125855`
- 5: `sandbox/cycle_20261203_130909`

---

## なぜ escalate しなかったのか

上げ条件は「selector が None／空文字／空 dict ではない」ことだけである。文章の質やクラスタ適合の深さは見ていない。

完走5本では、mini が出した selector がすべて非空 dict として通り、expensive へ進まなかった。fault_refiner の dry-run 条件と同様、**この上げ条件は nginx 再計画の scope 調整には易しすぎた可能性が高い。**

言ってよいこと:

- 本命候補だった厚い枠に cascade を接続でき、判定ログも残った  
- 枠の単価効果は大きい（mini 化）  
- しかし escalate 0 なので、「足りない所だけ大型」の効き目はまだ観測されていない  

言ってはいけないこと:

- escalate が起きない＝cascade が失敗  
- 全体コストが論文で主張できるほど下がった  
- selector 非空＝scope 調整の意味的成功（形式チェックに過ぎない）

---

## 完走に入れない失敗

| out | 分類 | 内容 |
|-----|------|------|
| `…053149` | METHOD | `MAX_MOD_COUNT_EXCEEDED: 3`（hypothesis / unittest）。cascade 未到達 |
| `…121239` | ENV | smoke heal 時にホスト PATH に kubectl がなく runner クラッシュ |
| `…122837` | ENV | 途中試行（summary なし）。指標外 |

ENV 失敗の背景: 長時間運用の Chaos 残骸 × heal の kind 再起動 × 永続 etcdで、smoke E4 が汚れを踏むことがあった。cascade 実装の不具合ではない。

---

## fault_refiner cascade との对照

| | fault_refiner | scrope_adjustment |
|--|---------------|-------------------|
| 上げ条件 | kubectl dry-run | selector 非空 |
| 完走5本の escalate | 0/5 | 0/5 |
| 枠の単価効果 | 大幅減（約94%） | 大幅減（約94%） |
| 全体コスト主張 | まだ弱い | 対実効4o仮定では約11%安だが横断比較は慎重に |
| 位置づけ | 易しい枠の対照 | 総量本命候補だったが、この条件では同様に易しかった |

---

## 次に考えること

1. 上げ条件を厳しくする（例: selector の意味チェック、dry-run、マニフェスト差分との整合）  
2. それでも escalate 0 が続くなら、scrope も「小型で足りる枠」として整理し、不足が実証された他枠へ移る  
3. all-mini で不足が出た枠との突き合わせを続ける  

実装メモ: `research-project-handoff/experiments/2026-12-03-cascade-scrope_adjustment実装.md`
