# 2026-12-05 all-mini + th/ut cascade 再実行結果と analysis/improvement cascade 化

更新: 2026-12-05  
関連ラン:

- 失敗（duration 0）: `sandbox/nginx_c0_all_mini_th_ut_cascade_20261205_131037` / `cycle_20261205_131044`
- 再実行（parse_time 修正後）: `sandbox/nginx_c0_all_mini_th_ut_cascade_20261205_135356` / `cycle_20261205_135402`  
  job_id: `1534d950-b179-41b7-b092-dbc2171c8b8c`

---

## 一文で

threshold／unittest に cascade を載せた all-mini 再実行は、仮説前半を突破したが、analysis／improvement が mini のまま誤診を繰り返し、改善上限で失敗した。そこで同日、**analysis と improvement にも cascade を実装**した。

---

## 背景：なぜ th/ut だけでは足りなかったか

当初の方針は「大きくて直すべきと思われた所（仮説前半の threshold／unittest）を cascade 化する」ことだった。

| 段階 | 今回ランの設定 | 結果 |
|------|----------------|------|
| threshold | mini → 4o cascade | mini だけで 2/2 cheap_ok |
| unittest | mini → 4o cascade | 2 回 escalate → expensive_ok（仮説通過） |
| analysis | **mini のみ**（cascade なし） | restartPolicy 誤診 |
| improvement | **mini のみ**（cascade なし） | Always 変更を 3 回反復 → MAX_MOD |

つまり **cascade の守備範囲の外**で落ちた。th/ut を救っても、「直す」相はまだ mini 一本だった。

---

## 再実行結果（parse_time 修正後）

### 修正したバグ（環境／実行系）

- `parse_time("60")` が単位なし数字を **0** にしていた（潜在バグ）。
- LLM が `"60"` を出すと unittest が `--duration 0` で起動し、モデルを上げても直せない。
- 修正: `chaos_eater/utils/functions.py` の `parse_time` が裸の数字／int を秒として扱う。
- 再実行では Pod が `--duration 60` で起動（修正が効いた証拠）。

これは「mini が弱い」問題ではなく、**形式ズレ × パースの穴**。cascade 評価の前に塞ぐ必要があった。

### cascade（th/ut）の挙動

`cycle_20261205_135402/cascade_summary_*.json` より:

- threshold: escalate **0**、cheap_ok **2**
- unittest: escalate **2**、expensive_ok **2**
  - PodAvailability: 空 code → escalate → pod pass
  - ServiceResponseTime: cheap pod fail → escalate → pod pass

**仮説定義までは cascade の意図どおり動いた。**

### 最終失敗（普通の CE 失敗）

- status: `failed`
- error: `MAX_MOD_COUNT_EXCEEDED: improvement exceeds the max_retries 3`
- 故障: PodChaos **pod-kill**（Pod オブジェクト削除）＋ Network／Stress
- アプリ: 素の `kind: Pod`（Deployment なし）、元は `restartPolicy: Never`
- analysis（mini）: 原因を Never に帰し、推奨を **Always** に固定（Deployment を本命にできず）
- improvement（mini）: 3 回とも `Never → Always` のみ
- `restartPolicy: Always` はコンテナ再起動用で、**pod-kill による削除には効かない**
- 実験中: Pod 404 / Service connection refused が fault・post で継続

読み: **METHOD 失敗（改善が故障に対して外れ続けた）**。ENV／duration バグではない。

---

## なぜ analysis／improvement を cascade 化するか

1. 不足の locus が th/ut だけではないことが、この再実行で実証された。  
2. th/ut cascade は「測る」を救うが、「誤診→浅い直し」は別スロット。  
3. FrugalGPT 型の次の一手として、**判定可能な不足条件**を analysis／improvement に置くのが自然。  
4. 全部 cascade は切り分けが難しいので、まずこの 2 枠に限定する。

---

## 実装した cascade（本メモ時点）

| 枠 | 上げ条件 | CLI |
|----|----------|-----|
| analysis | 実験結果が pod-gone（not found / 404 / connection refused）なのに、レポートに Deployment／ReplicaSet 言及がない | `--cascade-analysis` |
| improvement | 変更が restartPolicy のみで、Deployment／replicas を含まない | `--cascade-improvement` |

配線:

- Agent: `analysis_agent.py` / `reconfiguration_agent.py`
- Manager: `Analyzer` / `Improver`
- `ChaosEater` / API (`cascade_analysis`, `cascade_improvement`) / `run_c0_official`

ログ:

- `cascade_events.jsonl`
- `cascade_summary_analysis.json` / `cascade_summary_improvement.json`
- `model_routing.json` の `cascade_analysis` / `cascade_improvement`

プロンプトにも「pod-kill では restartPolicy だけでは不十分 → Deployment」を追記（判定と整合）。

---

## 次の実験案

```bash
MINI=openai/gpt-4o-mini-2024-07-18
EXP=openai/gpt-4o-2024-08-06
python3 -m pipeline_v0.src.run_c0_official \
  --out-dir sandbox/nginx_c0_all_mini_th_ut_an_im_cascade_YYYYMMDD_HHMMSS \
  --project-path examples/nginx \
  --model "$MINI" \
  --cascade-threshold --cascade-unittest \
  --cascade-analysis --cascade-improvement \
  --cascade-cheap-model "$MINI" \
  --cascade-expensive-model "$EXP"
```

見る指標:

- analysis / improvement の escalate 率
- improvement が Deployment 化するか
- 完走か、依然 MAX_MOD か（escalate しても足りない場合は判定や枠の限界）

---

## 卒論向けの位置づけ

- FR／scrope: 厚いが escalate 0（易しい判定）  
- th／ut: all-mini で不足が出る → cascade で仮説通過（本ランで escalate 実測）  
- analysis／improvement: 仮説通過後の不足 locus → **次の cascade 枠**（本メモで実装）
