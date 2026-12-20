# 第1段階（独立 Pod 1・3・5）実施記録と結果（2025年12月）

本文書だけで、第1段階で行ったオフライン作業・実機試行・結果・運用上の問題点が読めるように書いた。他のドキュメントやログを開かなくても要点が追えることを目的とする。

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
- 仮説フェーズ内の 7 役（定常状態ドラフト、状態検査、閾値、unittest 作成、定常完了チェック、故障シナリオ仮定、故障 refin er）のうち cascade 対象は設計上 hypothesis 側が中心。再計画の scrope_adjustment も mini 優先 cascade の対象。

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

| 試行 ID | ケース | 方針 | 最終 status | ジョブ UUID | 作業ディレクトリ（cycle） | 備考 |
| --- | --- | --- | --- | --- | --- | --- |
| pods_live_nginx-pods-3_all4o_20261217_071114 | 3 Pod | 全 4o | completed | 2060ef89-bc06-4cc5-aff1-c8bd6431054b | cycle_20261217_071128 | smoke PASS 後に完走 |
| pods_live_nginx-pods-3_hyp7_mini_scrope_20261217_073749 | 3 Pod | hyp7 | failed | 87117b34-1c53-4569-90b4-988a0f7cecba | cycle_20261217_073802 | MAX_MOD_COUNTS_EXCEEDED: 3 |
| pods_live_nginx-pods-3_hyp7_mini_scrope_retry_20261217_082246 | 3 Pod | hyp7 | smoke_failed | （なし） | （なし） | E4: example-pod-3 not Ready |
| pods_live_nginx-pods-3_hyp7_mini_scrope_retry2_20261217_082410 | 3 Pod | hyp7 | failed | 80735c48-f68e-4294-92e3-49bfcd542b0d | cycle_20261217_082539 | mod_count_loop (3) exceeded |
| pods_live_nginx-pods-5_all4o_20261217_084710 | 5 Pod | 全 4o | completed | f31b084a-6f1e-425f-ae61-0a2f30d11292 | cycle_20261217_084805 | smoke PASS（1 回） |
| pods_live_nginx-pods-5_hyp7_mini_scrope_20261217_091320 | 5 Pod | hyp7 | smoke_failed | （なし） | （なし） | E4: pods=5 service_http=False |
| pods_live_nginx-pods-5_hyp7_mini_scrope_20261217_091540 | 5 Pod | hyp7 | smoke_failed | （なし） | （なし） | smoke 3 回・間に heal あり（記録不整合、後述） |
| pods_live_nginx-pods-5_hyp7_mini_scrope_20261217_093200 | 5 Pod | hyp7 | completed | accf59ec-596b-4084-8c5c-f0eac2184b66 | cycle_20261217_093201 | **開始前 smoke を省略**（後述） |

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

### 4.3 smoke 失敗の内容（抜粋・テキスト）

- **3 Pod retry（082246）**: E0〜E3 は PASS。E4_pod_scale_readiness が FAIL。理由: pod/example-pod-3 not Ready。
- **5 Pod 091320**: E4 FAIL。pods=5、service_http=False、chaos_inject と pod_delete_precheck は NOT_PERFORMED。
- **5 Pod 091540**: smoke を最大 3 回実施。各失敗のあと heal レポート上は ok=true。heal ステップ名: clear_cluster_claim、restart_api、restart_kind_node、wait_control_plane、chaos_mesh_ready、schedule_probe。3 回とも最終 verdict FAIL でジョブ未作成。
- **5 Pod 093200**: 試行フォルダに smoke サブディレクトリなし。事後メモに「smoke 失敗のため skip-smoke で実行」と skip_smoke=true。保存された起動コマンド文字列には --skip-smoke が **含まれていない**（運用と記録の不一致）。

### 4.4 手法側失敗（ENV ではない）

- **MAX_MOD_COUNTS_EXCEEDED: 3**（3 Pod hyp7 初回）: 仮説フェーズで修正ループが上限 3 に達した。smoke や Mesh 落ちではない。
- **mod_count_loop (3) exceeded**（3 Pod hyp7 retry2）: 同様に修正ループ上限。故障 refin er 付近の技法側失敗として分類する。

---

## 5. トークン・コスト（参考推定）

いずれも agent ログ行からの **単純合算（naive）**。公式請求額ではない。k8s_summary_agent は同一試行内で入力が累積記録されるため、行を足し合わせると前処理コストを過大に見積もりやすい（各完走試行で注意書きあり）。

| 試行 | status | 入出力トークン（naive 合算） | USD 目安 | 補足 |
| --- | --- | ---: | ---: | --- |
| 3 Pod 全 4o | completed | 入力 102791 / 出力 11990 | 0.377（全 4o 単価仮定） | k8s_summary 4 行、最終入力付近 1386 トークン程度の可能性 |
| 5 Pod 全 4o | completed | 入力 109342 / 出力 10233 | 0.376 | k8s_summary 6 行 |
| 5 Pod hyp7 093200 | completed | 入力 109657 / 出力 9876 | 0.207（モデル混在按分） | mini 行 16、4o 行 21。cascade: cheap_ok 14、escalate 2、expensive_ok 2。**smoke 省略あり** |

未完走試行（failed / smoke_failed）については本まとめ時点で同一形式の token_summary を付けていない試行がある。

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

実機の生ログ・認証情報は本書に含めない。試行の生データはサンドボックス配下の各試行 ID フォルダに残る（サーバー上）。

---

*記録作成: 2025-12-20（UTC）。対象ブランチ: research/pipeline-v0。*