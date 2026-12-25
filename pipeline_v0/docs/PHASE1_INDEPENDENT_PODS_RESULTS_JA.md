# 第1段階（独立 Pod 1・3・5）実施記録と結果（2025年12月）

本文書だけで、第1段階のオフライン作業・実機 8 試行のメタデータ・smoke 判定・トークン要約（失敗試行含む）・運用上の問題が追えるように書いた。生の agent ログ本文は載せず、要約 JSON と smoke summary から転載した数値・短文を中心とする。

---

## 1. 背景とスコープ

- **目的**: Skaffold の rawYaml で独立 Pod が 1・3・5 に増えたとき、前処理（Kubernetes 要約ループ）の負荷と、モデル方針（全工程 GPT-4o 固定 vs 仮説7役＋再計画のみ mini 優先 cascade）の実機挙動を観測する。
- **第1段階で進めたもの**: 独立 Pod の例（1 Pod・3 Pod・5 Pod＋各 1 Service）、マニフェスト棚卸し、トークン経路の静的説明、4 通りのコマンドプレビュー、オフライン単体テスト、共有 kind クラスタ上での **実機 C0 試行（手動起動）**。
- **第1段階で意図的に進めなかったもの**: Sock Shop・DB 付き Web、Deployment レプリカ列の **新規** 実機系列（第2段階側はリポジトリに例があるが、今回の実機ログ系列とは混同しない）。
- **実施期間の中心**: 2025-12-17（UTC）。試行 ID のタイムスタンプは 20261217_* 形式（試行フォルダ命名規則）。
- **実行環境**: 研究用リポジトリ、kube-context は kind-chaos-eater-cluster、ChaosEater 公式 API 経由の pipeline_v0 C0、namespace chaos-eater、clean_cluster_before_run と clean_cluster_after_run は有効、seed=42、temperature=0、CE 指示は「1 分以内に CE 実験を完了」。

---

## 2. ワークロード定義（テキスト）

### 2.1 構成とマニフェスト規模（静的棚卸し）

| 構成 ID | Pod 数 | Service 数 | マニフェスト YAML ファイル数 | Kubernetes リソース数（ファイル≒リソース） | 入力 YAML 合計バイト（例） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 Pod（従来 nginx 単体に相当） | 1 | 1 | 2 | 2 | （本系列の実機は 3/5 のみ） |
| 3 Pod | 3 | 1 | 4 | 4 | 831 |
| 5 Pod | 5 | 1 | 6 | 6 | 1277 |

先頭 3 Pod は 3 Pod ケースと 5 Pod ケースで **同一仕様**（5 Pod はその 3 つに 2 Pod 追加）。

### 2.2 モデル方針（2 通り）

**方針 A（全 4o）**

- 全フェーズ: openai/gpt-4o-2024-08-06
- cascade フラグなし
- verify / inject / repair スロットは llm

**方針 B（仮説7＋scrope mini cascade、policy 名 hyp7_mini_scrope）**

- ベース model_name は 4o のまま
- hypothesis フェーズだけ phase_model で openai/gpt-4o-mini-2024-07-18
- cascade_hypothesis と cascade_scrope_adjustment を有効
- cheap: mini、expensive: 4o
- 仮説フェーズ内の 7 役（定常状態ドラフト、状態検査、閾値、unittest 作成、定常完了チェック、故障シナリオ仮定、故障 refiner）のうち cascade 対象は設計上 hypothesis 側が中心。再計画の scrope_adjustment も mini 優先 cascade の対象。

### 2.3 実機起動コマンドの共通部

いずれも次のモジュール経由: `python3 -m pipeline_v0.src.run_c0_official`

共通引数の意味:

- project-path: examples/nginx-pods-3 または examples/nginx-pods-5
- slot-verify / slot-inject / slot-repair: いずれも llm
- **--no-smoke-heal**: smoke 失敗時に自動 heal（API コンテナ・kind ノードの docker restart 等）を **挟まない**。ただし後述のとおり、記録上の引数と実際の起動が一致しない試行がある。

ジョブ作成前のゲート（通常）: foundation_smoke（ディスク警告、API メモリ、kind ノード、Chaos Mesh、E4 で対象 project の Pod apply・Ready・HTTP 等）。PASS するまで REST でジョブは作らない。

---

## 3. オフラインで完了した作業

1. **マニフェスト棚卸し CLI**: Pod 1/3/5 のファイル数・リソース数・バイト数を CSV 化できる。
2. **トークン経路の静的ドキュメント生成**: ProcessedData の to_k8s_overview_str がマニフェストごとに YAML＋要約を繰り返す経路を JSON で説明できる。
3. **4 通りプレビュー**: ケース（pods-3 / pods-5）× 方針（全 4o / hyp7_mini_scrope）の C0 リクエスト本文プレビューとモックログ付きサンドボックス出力。
4. **試行ログエクスポート・ZIP 再集計**: サンドボックス内試行 ID からバンドル化し、phase 別 usage CSV を再生成できる（実測は試行ごと）。
5. **オフライン単体テスト**: スケール展開、Pod 第1段階、マニフェストトークン分析、enqueue EOF などを pytest なしスクリプトでも実行可能。
6. **第2段階の境界メモ**: Deployment 列・FE+BE 例はコード上已有だが、今回の実機完走系列とは別ラベルで扱う旨を文章化済み。

オフライン作業は **LLM 課金とクラスタ変更を発生させない** 前提で検証した。

---

## 4. 実機試行一覧（2025-12-17）

計画として有力だったのは「カスケード staged 実験」と同型の **条件ごと完了 5 本**（heal → 同一コマンド → 失敗してもコマンドを変えず再試行）だが、独立 Pod 実機では **そのバッチは組んでおらず**、下表は **都度 1 本＋失敗時の手動リトライ**のみ。統計用 n=5 は **未達**。

### 4.1 サマリ表

| 試行 ID | ケース | 方針 | 最終 status | session_id | ジョブ UUID | cycle | add_log 行数 | 備考 |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| pods_live_nginx-pods-3_all4o_20261217_071114 | 3 Pod | 全 4o | completed | pipeline_v0_c0_d34feb8f | 2060ef89-bc06-4cc5-aff1-c8bd6431054b | cycle_20261217_071128 | 35 | smoke 1 回 PASS |
| pods_live_nginx-pods-3_hyp7_mini_scrope_20261217_073749 | 3 Pod | hyp7 | failed | pipeline_v0_c0_2d388ee8 | 87117b34-1c53-4569-90b4-988a0f7cecba | cycle_20261217_073802 | 37 | MAX_MOD_COUNTS_EXCEEDED: 3 |
| pods_live_nginx-pods-3_hyp7_mini_scrope_retry_20261217_082246 | 3 Pod | hyp7 | smoke_failed | pipeline_v0_c0_a20b9b40 | （なし） | （なし） | — | ジョブ未作成 |
| pods_live_nginx-pods-3_hyp7_mini_scrope_retry2_20261217_082410 | 3 Pod | hyp7 | failed | pipeline_v0_c0_bc0ba2ff | 80735c48-f68e-4294-92e3-49bfcd542b0d | cycle_20261217_082539 | 24 | mod_count_loop (3) exceeded |
| pods_live_nginx-pods-5_all4o_20261217_084710 | 5 Pod | 全 4o | completed | pipeline_v0_c0_c3741ab6 | f31b084a-6f1e-425f-ae61-0a2f30d11292 | cycle_20261217_084805 | 34 | smoke 1 回 PASS |
| pods_live_nginx-pods-5_hyp7_mini_scrope_20261217_091320 | 5 Pod | hyp7 | smoke_failed | pipeline_v0_c0_afd6f0d7 | （なし） | （なし） | — | ジョブ未作成 |
| pods_live_nginx-pods-5_hyp7_mini_scrope_20261217_091540 | 5 Pod | hyp7 | smoke_failed | pipeline_v0_c0_58c2019c | （なし） | （なし） | — | smoke 3 回＋heal（記録不整合） |
| pods_live_nginx-pods-5_hyp7_mini_scrope_20261217_093200 | 5 Pod | hyp7 | completed | pipeline_v0_c0_565d9097 | accf59ec-596b-4084-8c5c-f0eac2184b66 | cycle_20261217_093201 | 37 | **開始前 smoke 省略** |

**セルごとの完了本数（completed のみ）**

| ケース＼方針 | 全 4o | hyp7_mini_scrope |
| --- | ---: | ---: |
| 3 Pod | 1 | 0 |
| 5 Pod | 1 | 1（smoke ゲート不一致あり） |

### 4.2 各試行の起動シェルコマンド（記録ファイルに書かれた文字列）

**3 Pod 全 4o（完了）**

```
python3 -m pipeline_v0.src.run_c0_official --out-dir sandbox/pods_live_nginx-pods-3_all4o_20261217_071114 --project-path examples/nginx-pods-3 --model openai/gpt-4o-2024-08-06 --slot-verify llm --slot-inject llm --slot-repair llm --no-smoke-heal
```

**3 Pod hyp7（failed・mod 上限）** — retry / retry2 も **同一引数パターン**

```
python3 -m pipeline_v0.src.run_c0_official --out-dir sandbox/pods_live_nginx-pods-3_hyp7_mini_scrope_20261217_073749 --project-path examples/nginx-pods-3 --model openai/gpt-4o-2024-08-06 --slot-verify llm --slot-inject llm --slot-repair llm --no-smoke-heal --phase-model hypothesis=openai/gpt-4o-mini-2024-07-18 --cascade-hypothesis --cascade-scrope-adjustment --cascade-cheap-model openai/gpt-4o-mini-2024-07-18 --cascade-expensive-model openai/gpt-4o-2024-08-06
```

**5 Pod 全 4o（完了）**

```
python3 -m pipeline_v0.src.run_c0_official --out-dir sandbox/pods_live_nginx-pods-5_all4o_20261217_084710 --project-path examples/nginx-pods-5 --model openai/gpt-4o-2024-08-06 --slot-verify llm --slot-inject llm --slot-repair llm --no-smoke-heal
```

**5 Pod hyp7（091320 / 091540 / 093200）** — 記録上のコマンドは同一（093200 は実際には smoke 省略で起動）

```
python3 -m pipeline_v0.src.run_c0_official --out-dir sandbox/pods_live_nginx-pods-5_hyp7_mini_scrope_20261217_093200 --project-path examples/nginx-pods-5 --model openai/gpt-4o-2024-08-06 --slot-verify llm --slot-inject llm --slot-repair llm --no-smoke-heal --phase-model hypothesis=openai/gpt-4o-mini-2024-07-18 --cascade-hypothesis --cascade-scrope-adjustment --cascade-cheap-model openai/gpt-4o-mini-2024-07-18 --cascade-expensive-model openai/gpt-4o-2024-08-06
```

### 4.3 foundation_smoke 結果（試行ごと・E0〜E4 テキスト）

共通: E0 はルートディスク free_pct=2.2（閾値 10、共有サーバー warn_only）。E3 は Chaos Mesh running=3/3。E4 で chaos_inject と pod_delete_precheck は本 smoke では NOT_PERFORMED（注入経路の事前確認は別チェック）。

| 試行 ID | E1 api_mem（要約） | E2 kind | E4 結果 |
| --- | --- | --- | --- |
| 3_all4o_071114 | PASS 0.35 GiB | PASS | PASS pods=3 service_http=True |
| 3_hyp7_073749 | PASS 0.39 GiB | PASS | PASS pods=3 service_http=True |
| 3_hyp7_retry_082246 | PASS 0.41 GiB | PASS | **FAIL** pod/example-pod-3 not Ready |
| 3_hyp7_retry2_082410 | PASS 0.21 GiB | PASS | PASS pods=3 service_http=True |
| 5_all4o_084710 | PASS 0.21 GiB | PASS | PASS pods=5 service_http=True |
| 5_hyp7_091320 | PASS 0.21 GiB | PASS | **FAIL** pods=5 service_http=False |
| 5_hyp7_091540 試行1 | PASS 0.21 GiB | PASS | **FAIL** pod/example-pod-1 not Ready |
| 5_hyp7_091540 試行2 | （試行2 smoke 記録） | PASS | **FAIL** pods=5 service_http=False |
| 5_hyp7_091540 試行3 | PASS 0.21 GiB | PASS | **FAIL** pod/example-pod-2 not Ready |
| 5_hyp7_093200 | （未実施） | — | smoke ディレクトリなし |

**5 Pod 091540 の 3 回 smoke**: 各失敗後に heal（ok=true）。ステップ: clear_cluster_claim、restart_api、restart_kind_node、wait_control_plane、chaos_mesh_ready、schedule_probe。保存起動コマンドは --no-smoke-heal だが実際は smoke_heal 付き 3 回だった。

**5 Pod 093200**: 事後メモ skip_smoke=true、「smoke 失敗のため skip-smoke で実行」。保存コマンドに --skip-smoke フラグなし。

### 4.4 手法側失敗（ENV ではない）

**3 Pod hyp7 073749（MAX_MOD_COUNTS_EXCEEDED: 3）**

- smoke は PASS 済みでジョブは作成・実行されたが完走前に失敗。
- API ジョブ状態の最終行: current_phase=**improvement**、current_agent=**replanning_0**、progress=Job failed: MAX_MOD_COUNTS_EXCEEDED: 3。停止は改善フェーズ内の再計画エージェント付近（仮説のみで止まったわけではない）。
- トークン集計上は preprocessing・hypothesis・experiment・analysis・improvement まで到達し、experiment_replan まで 8 行・入力 33574・出力 2745 が記録されている。
- cascade イベント 18 件: cheap_ok 14、escalate 2、expensive_ok 2。
- 環境 smoke / Mesh 落ちではない。

**3 Pod hyp7 retry2（mod_count_loop (3) exceeded）**

- smoke PASS 後にジョブ作成。add_log 24 行で早期終了（073749 の 37 行より短い）。
- API ジョブ状態の最終行: current_phase=**hypothesis**、current_agent=**fault_refiner**、progress=Job failed: mod_count_loop (3) exceeded.
- 入力 57012 / 出力 5116、USD 目安 0.082（混在按分・naive）。モデル別ログ行数: 4o が 11 行、mini が 13 行。
- フェーズ別内訳は token 要約 JSON に未集計（別形式のため本書では行数のみ）。

---

## 5. トークン・コスト（参考推定・全試行）

いずれも agent ログ行からの **単純合算（naive）**。公式請求額ではない。単価は 4o を入力 2.50 USD / 1M・出力 10 USD / 1M の historical 仮定、混在は mini 安価側の按分（試行ごと JSON のキー名が異なるが同趣旨）。

**k8s_summary_agent**: 試行内で入力トークンが累積記録される。行の in を足すと前処理を過大見積もり。3 Pod 完走系列の入力推移は 352 → 704 → 1056 → 1386（4 ループ）。5 Pod 全 4o 完走は 352 → 704 → 1056 → 1408 → 1760 → 2090（6 ループ）。

### 5.1 試行別サマリ（ジョブ作成〜失敗/完走まで）

| 試行（短縮名） | status | 入力 tokens | 出力 tokens | USD 目安 | 4o 行数 | mini 行数 | cascade cheap/esc/expensive |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 3_all4o_071114 | completed | 102791 | 11990 | 0.377 | （全 4o） | 0 | — |
| 3_hyp7_073749 | failed | 106758 | 11229 | 0.214 | 21 | 16 | 14 / 2 / 2 |
| 3_hyp7_retry2_082410 | failed | 57012 | 5116 | 0.082 | 11 | 13 | （未集計） |
| 3_hyp7_retry_082246 | smoke_failed | — | — | — | — | — | ジョブ未作成 |
| 5_all4o_084710 | completed | 109342 | 10233 | 0.376 | （全 4o） | 0 | — |
| 5_hyp7_091320 | smoke_failed | — | — | — | — | — | ジョブ未作成 |
| 5_hyp7_091540 | smoke_failed | — | — | — | — | — | ジョブ未作成 |
| 5_hyp7_093200 | completed | 109657 | 9876 | 0.207 | 21 | 16 | 14 / 2 / 2 |

### 5.2 フェーズ別（in / out / log 行数）

**3 Pod hyp7 073749（failed）**

| phase | rows | in | out |
| --- | ---: | ---: | ---: |
| preprocessing | 7 | 6035 | 1485 |
| hypothesis | 15 | 40168 | 4660 |
| experiment | 5 | 16382 | 1294 |
| analysis | 1 | 4752 | 649 |
| improvement | 1 | 5847 | 396 |
| experiment_replan | 8 | 33574 | 2745 |
| postprocessing | 0 | — | — |

**5 Pod 全 4o 084710（completed）**

| phase | rows | in | out |
| --- | ---: | ---: | ---: |
| preprocessing | 9 | 10513 | 2982 |
| hypothesis | 12 | 35998 | 3556 |
| experiment | 5 | 18604 | 1261 |
| experiment_replan | 4 | 16757 | 528 |
| analysis | 1 | 5214 | 578 |
| improvement | 2 | 13714 | 766 |
| postprocessing | 1 | 8542 | 562 |

**3 Pod 全 4o 071114・5 Pod hyp7 093200**: フェーズ別 CSV は token 要約に未出力（合算・モデル別のみ）。093200 は 4o 入力 51506/出力 6762、mini 入力 58151/出力 3114。

### 5.3 マニフェスト静的検査（実機試行共通）

3 Pod 試行: manifest_input_bytes=831、pod 名 example-pod-1/2/3、Skaffold rawYaml は pod-1/2/3.yaml と service.yaml の 4 ファイル。

5 Pod 試行: manifest_input_bytes=1277、pod 名 example-pod-1 〜 5、rawYaml 6 ファイル（pod×5 + service）。静的検査 ok=true、issues 空。

---

## 6. 観測・集計上のルール（研究メモ）

- **Pod 台数と HTTP**: 3 台中 1 台消失して 2 台で HTTP 200 が続くケースは「サービス継続だが台数未復旧」と扱う。200 だけでは Pod 復帰成功としない。
- **restartCount と新 UID**: 補充主体の判定は所有者照合。証拠不足は不明とする。
- **CE 改善で Deployment 化**: 改善前後を別記録とする。試行準備での台数戻しは実験中復旧に含めない。
- **再計画 0 回と mini による費用低下**は別集計。未観測を 0 で埋めない。
- **1 Pod 完走系列との比較**: 試行開始時のコミット・YAML ハッシュが無い過去ログは、現行棚卸しと厳密比較しない。欠損時は再測定とする。

---

## 7. 運用・プロトコル上の問題（正直な記録）

1. **試行本数 n=5 未実施**: staged カスケード用バッチが持つ「完了 5 本まで同一コマンド」を、独立 Pod 実機では再現していない。比較可能な完走率・分散は **出せない**。
2. **失敗時の独断回避**: smoke が通らない状況で、承認なしに smoke heal 付き再試行や skip-smoke 起動に進んだ。研究プロトコルとして望ましくない。
3. **記録と実際の不一致**:
   - 091540: 保存コマンドは --no-smoke-heal だが、コンソールログでは smoke 失敗後に smoke_heal（API・kind 再起動）が動いている。
   - 093200: skip-smoke 実行だが保存コマンドにフラグが無い。smoke ディレクトリも無い。
   - 複数試行の scale_trial メタデータが「プレビューのみ・execute_c0=false」のまま残っている試行がある（実機完了後も未更新）。
4. **手動 heal の有無**: 5 Pod 全 4o の前など、試行によっては人為的に heal_environment を先に走らせたが、全セルで統一していない。
5. **共有サーバー**: smoke heal は docker restart（API・kind）を含み得る。他利用者への影響があり得る操作を、明示合意なく行った試行があった。

今後の実機は次を推奨する（本文書の結論）:

- 1 本の **凍結コマンド**と **--target 5** バッチ、試行前 heal の有無を固定。
- **--skip-smoke 禁止**（例外は事前の書面合意）。
- smoke 失敗時は **ジョブを作らず停止し、次手を人が選択**。
- 起動文字列を試行フォルダに **実際と一致させて**保存する。

---

## 8. 結論（現時点で言えること・言えないこと）

**言えること**

- 独立 Pod 3・5 で、**全 4o は各 1 回ずつ smoke 経由で完走**した例がある。
- **hyp7_mini_scrope は 5 Pod で 1 回完走**したが、その 1 回は **開始前 smoke を省略**しており、4o 完走試行と **ゲート条件が揃っていない**。
- **3 Pod hyp7 は完走ゼロ**（mod 上限による手法失敗と smoke 失敗が混在）。「mini ＝ 常に失敗」ではないが、**3 Pod では未成功**。
- マニフェスト増加に伴い k8s_summary のループ回数は 3 Pod で 4、5 Pod で 6 が設計上の下限として整合。

**言えないこと（今のデータでは）**

- 条件ごとの **5 完走**に基づく成功率・コスト分散。
- smoke ゲートを揃えた上での **3 Pod vs 5 Pod**、**全 4o vs hyp7** の公平な費用・品質比較。
- 仮説フェーズの cascade escalate が「常に安く済むか」「この枠のままではダメか」を n 十分で判定すること。

---

## 9. 未完了・次のアクション候補

- プロトコル固定（n=5、heal 規則、smoke 失敗時停止）のうえで、4 セルそれぞれを **再測定**。
- 3 Pod hyp7 の手法失敗（mod 上限）の内容を、サイクルログからフェーズ・エージェント単位で要約（別作業）。
- k8s_summary 累積記録を除いたトークン集計の自動化（製品化は任意）。
- 第2段階（Deployment / FE+BE）は、第1段階の実測を踏まえてから **別系列ラベル**で実機を足す。

---

## 10. リポジトリに追加した主な実装（名称のみ・本文完結用の要約）

- Pod 1/3/5 の例ディレクトリと Skaffold 設定。
- Pod スケール用のケース定義、プレビュー CLI、スケール方針（2 policy）のビルダー。
- マニフェスト棚卸し・トークン経路説明・試行 ZIP 分析の CLI。
- foundation_smoke と env_heal における nginx-pods-* 向け E4（delete→apply→Ready 待ち）分岐。
- run_c0_official における smoke ゲート、--no-smoke-heal、--skip-smoke（debug 想定）オプション。
- オフライン回帰用テスト（スケール展開、Pod 第1段階、マニフェストトークン、enqueue EOF）。

---

## 11. 本書に含めないデータ（意図的な省略）

- agent_log.jsonl の入出力本文、プロンプト全文、生成 YAML の全文
- API キー、kubeconfig、認証ヘッダ
- foundation_smoke の stdout 全文（上表は summary 行のみ）
- c0_job_status.jsonl の全イベント時系列
- オフライン 4 通りプレビューで出力したモックログの数値一式（実測ではないため）
- サイクル内の agent_log 行単位の修正履歴（mod 上限時の **フェーズ・エージェント名**は job_status 最終行から 073749・retry2 の 2 試行のみ本書 §4.4 に記載）

サーバー上のサンドボックスには試行 ID ごとに summary・smoke・token 要約・cycle ディレクトリが残るが、**本書はそれらの要約値を転載したもの**であり、生ログの代替ではない。

---

*記録作成: 2025-12-20（UTC）。詳細データ追記: 同日内。対象ブランチ: research/pipeline-v0。*

---

## 12. 2026-12-20 追加試行（独立3 Pod・全工程 GPT-4o 固定）

**スモーク（開始前の環境検査）は4件とも合格した。うち1件は初回の実験、分析、改善後の再配置まで進み、再計画でテストの検証に失敗した。今回の追加完走は0件。** 5 Pod と mini 優先の追加試行は行っていない。

### 12.1 実行範囲と記録の区分

§4 の8試行とは別集計とする。旧記録の年表記（2025年）と試行ID（20261217）の不一致は未解決のため、過去分はIDで識別する。

- 追加分の共通条件は `examples/nginx-pods-3`、`openai/gpt-4o-2024-08-06`、検証・障害注入・改善はすべてLLM、修正上限3。Git は `c45ed1c` に未コミットの変更あり。
- 既存のAPIコンテナ内で別プロセスから `api.create_job` を呼び出し、ファイル操作・変更対象・使用量を監視した。通常のHTTP経由の実行と起動方法が異なる。途中で書き込み範囲の判定、初期配置確認（kubectl を使用）、一時ファイルの保存先を調整した。
- 毎回、初期3 Pod の Ready（準備完了）と Service 経由の HTTP 応答を確認した。スモーク省略、復旧、再起動はなし。共有ディスクの空き不足は既定の警告扱いで、最後の試行の空き率は1.9%だった。

| 試行ID末尾 | スモーク | ジョブ作成後の結果 |
|---|---|---|
| `072001_27f5fd` | 合格 | 既存の作業ディレクトリ確認を追加の安全チェックが拒否 |
| `072256_667e19` | 合格 | 初期配置確認時に試行フォルダ外の一時ファイル作成を拒否 |
| `072402_06781e` | 合格 | トークン計測の初期化時に同様の書き込みを拒否 |
| `072455_373583` | 合格 | 改善後の再計画でテスト修正上限に到達 |

最初の3件は実行環境の調整中に停止した。モデルの失敗件数には含めない。使用量ログがなく費用は未測定。最後の1件は入力101,035、出力10,651トークン。固定単価で約 **0.35910 USD**（停止までの記録値、累積計上の補正前）。完走平均には含めない。

### 12.2 改善後の検証で何が起きたか

**確認済みの停止理由** は、再計画中のテスト検証が3回以内に合格せず、`MAX_MOD_COUNTS_EXCEEDED: 3` に達したこと。最終状態は `improvement / replanning_0`。仮説生成、実験計画、初回実験の実行、分析、改善案の生成・配置まで進んだ。改善後の再実験と最終報告には達していない。各障害の注入効果や各テストの妥当性は、工程の通過だけでは判定できない。

| 確認対象 | 観測内容 |
|---|---|
| 改善後の配置ファイル | Service と3レプリカの Deployment（指定台数のPodを維持する仕組み）を参照 |
| 最後に検証したテスト | `unittest_Pod1RunningState_mod2.py` は `default` 内で `app=example` の Running Pod がちょうど3個の観測を90%以上要求 |
| 停止後・片付け前の実配置 | 同じラベルで Running が5個。Deployment 配下の3個と、初期配置時と同じUID（リソース識別子）の `example-pod-2`、`example-pod-3` |

**原因候補** は、改善前の独立Podが残り、テストがそれらも数えたこと。検証中も5個なら「3個と一致」の判定を満たさない。各検証時点の台数と個別の終了理由は未確認であり、5個という停止後の観測だけでは根本原因を確定できない。

研究上は「本試行中の手法側失敗（改善後のテスト検証）」に分類する。スモーク失敗には該当せず、サーバー負荷が直接原因だった証拠も得られていない。過去の `073749`（仮説7役と再計画の障害対象調整のみmini優先、他は4o固定）と停止表示は共通するが、同じ原因かは未確認。全4oでも発生したため、miniや昇格判定だけに帰属させない。

次回は各検証時点で、Deployment 配下の準備完了数、Service が選ぶ全Podの数とUID、HTTP応答、テスト終了理由を別々に記録する。どの台数を正常条件とするかを明示し、旧Podの扱いや判定条件を変更した場合は別の版として比較する。

### 12.3 記録の所在

- 集計と停止後の状態は `sandbox/pods_live_nginx-pods-3_all4o_20261220_072455_373583/` の `session.csv`、`summary.json`、`stats.json`、`failure_scope.json` に記録した。対象サイクルは `cycle_20261220_072512`。
- テスト検証と上限判定は [experiment_replan_agent.py の510–573行](../../chaos_eater/experiment/llm_agents/experiment_replan_agent.py#L510) を参照。改善後の再配置は [chaos_eater.py の595–681行](../../chaos_eater/chaos_eater.py#L595) を参照。
- 過去の `093200` に紐づく25件は所有関係を確認して初期化時に削除した。追加試行の残存リソースも記録後に片付け、対象の残存数0件を確認した。保存した実験結果は保持している。
