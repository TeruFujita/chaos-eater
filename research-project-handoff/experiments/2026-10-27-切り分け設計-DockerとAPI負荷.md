# 切り分け設計 — Docker の仕組みと「APIが重い」の特定順

日付: 2026-10-27  
目的: 構造変更に飛びつく前に、**何をどう切り分けるか**を固定する。  
小さいテストケースは「全部を一度に回さないための定規」。

---

## 0. 先に言葉を分ける（ここを混ぜない）

「APIが重い／消費が激しい」は2種類ある。

| 呼び方（このメモ） | 実体 | 測るもの |
|--------------------|------|----------|
| **L-API**（ローカル） | コンテナ `chaos-eater-api` | CPU%、メモリ、ディスクI/O（`monitor_live`） |
| **R-API**（リモート） | OpenAI 等への HTTP | token数、呼出回数、レイテンシ（`agent_log`） |

監視で見ていた「APIが重い」は主に **L-API**。  
R-API はお金・待ち時間の話で、L-API の GB 級肥大とは別物。

---

## 1. Docker の階層（どこで何が起きるか）

```text
[ホスト aw2022]
  ├─ chaos-eater-ollama          … ローカルLLM用（今回の4o経路では主因になりにくい）
  └─ chaos-eater-sandbox (DinD)
        ├─ chaos-eater-gui       … ブラウザUI（軽い）
        ├─ chaos-eater-api       … ★L-API（Python/FastAPI）← ここが肥大しやすい
        ├─ chaos-eater-redis     … ジョブ状態
        └─ kind control-plane    … K8s + Chaos Mesh が中で動く
              ├─ アプリ Pod (nginx 等)
              ├─ 検査 Pod (k8sapi / k6)
              └─ Chaos Mesh / Workflow
```

| 層 | 役割 | 壊れ方の例 |
|----|------|------------|
| GUI | 操作・表示 | 表示だけおかしい／接続切断 |
| L-API | エージェント実行、kubectl 発行 | CPU200%、メモリ1GB超、kubectlが遅延・停滞 |
| Redis | ジョブ管理 | 再開・状態不整合 |
| kind | クラスタ | Pending、scheduler CrashLoop |
| 検査/Chaos | CE 本体 | unittest fail、Workflow 異常 |

**切り分けの原則:** 上の層から一気に見ず、**1層だけ動かす小さなケース**で「この層が悪いか」を潰す。

---

## 2. 特定したい問い（順に答える）

1. L-API は **アイドルでも**重いのか、**ジョブ中だけ**重いのか  
2. 重いのは **LLM呼出中**か、**kubectl / Workflow 待ち中**か  
3. R-API（token）が多いフェーズと、L-API 肥大のタイミングは一致するか  
4. kind 不調（Pending等）と L-API 肥大は同時か、どちらかが先か  
5. 上記が安定してから初めて「構造（LLM配置）を変える価値」を議論する

---

## 3. 小さいテストケースで切る単位（提案）

フル C0（GUI・LLM全部）を最初に回さない。下から足す。

| # | ケース名 | やること | LLM (R-API) | 見るもの | 分かること |
|---|----------|----------|-------------|----------|------------|
| T0 | monitor-only | 何も回さず監視10–15分 | なし | L-API のベースライン | アイドルで既に重いか |
| T1 | k8s-smoke | Pod 1本 deploy→Running→delete | なし | kind、Pendingの有無 | クラスタ単体は健全か |
| T2 | chaos-smoke | 固定 PodChaos 1発（手動YAML） | なし | Chaos Mesh、対象Pod | CEツール層は生きているか |
| T3 | verify-only | 固定 verify スクリプト1本 | なし | 検査Pod、L-API CPU | 検査実行だけで L-API が暴れるか |
| T4 | pipeline C3 | deploy→verify→inject→verify（既存） | **なし** | 全体時間、L-API、成功シグナル | invent無しで現象再現できるか |
| T5 | C0-nginx 短距離 | GUIで仮説まで／計画まで | **あり** | R-API tokens + L-API | LLM invent が L-API を壊すか |
| T6 | C0-nginx 実験入口 | 計画直後〜Running experiment | あり | Workflow出現有無、L-API | 「入口ストール」の再現条件 |

既知の対応:

- T4 相当: `pipeline_v0` C3（`cases/nginx-weak-podkill.md`）  
- T5/T6: 公式 GUI + `monitor_live`（ラン C は T6 付近で止まった）

---

## 4. L-API が重いときの仮説（優先して潰す順）

| 優先 | 仮説 | 確認方法 |
|------|------|----------|
| A | ジョブ実行中のローカル数値計算／ライブラリ暴走（OpenBLAS等） | T0 vs T3/T5。肥大が LLM 応答待ち中も続くか |
| B | kubectl 連打・ログ処理の負荷 | T1/T3 中の L-API CPU。実験待ちループ中の推移 |
| C | 長時間稼働・reload による劣化 | API 再起動直後の T5 と、数時間後の T5 を比較 |
| D | kind 不調が二次的に L-API を待たせて悪化 | T1 で Pending が出るか。scheduler Restarts |
| E | R-API（OpenAI）が多いだけ | token は増えるが L-API メモリは増えない、なら E は主因ではない |

これまでの観測は **A+C（＋入口では B）寄り**。E 単独では説明しにくい。

---

## 5. 構造変更をいつ考えるか

| まだ早い | 検討してよい |
|----------|----------------|
| T0–T2 が不安定なまま | T0–T4 が安定し、T5/T6 だけが再現不良 |
| L-API 肥大の主因未特定 | 肥大は抑えられたが R-API コストが論文上問題 |
| 「重い＝構造が悪い」と決め打ち | 固定 invent（小ケース）と C0 の差をコストで比較したいとき |

研究の構造変更（調べ方・壊し方の固定）は、**環境ノイズを切ったあとの比較実験**として効く。  
環境が壊れている間に構造を変えると、効果と故障が区別できない。

---

## 6. すぐの進め方（実務）

1. **T0**: 監視だけ15分（今の `monitor_live` で可）→ ベースライン記録  
2. **T1**: kind smoke（Pod Running）  
3. **T4**: C3 小ケース（クラスタが健全なとき）  
4. 並行で L-API 再起動ルール: メモリが X MiB 超えたら記録して再起動  
5. 原因候補 A–E の表にチェックを付ける  

「小さいテストケースを作る」＝上の T0–T4 を定規として持つこと。  
「Docker の仕組みから特定する」＝階層と L-API/R-API を分けて測ること。
