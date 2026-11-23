# 比較用 Docker 環境（これ1個）

教授方針: 公式環境の原因追いより、**従来手法と提案手法を同じ条件で最後まで起動できる Docker 環境を1個**用意する。

## この環境で何をするか

| 手法 | 起動 | 同じ条件 |
|------|------|----------|
| 従来（C0） | 公式 GUI `http://localhost:3000` → API | 入力 nginx 弱構成、pod-kill 系、成功の見え方を揃える |
| 提案（C3） | `run_mini_case_with_monitor.sh` | 同上（invent だけ fixture 固定） |

ケースを増やすときは **この1個の上に fixture を足す**。Docker をケースごとに増やさない。

## いまの実体（aw2022）— 2026-11-06 最小環境に切替

```text
[ホスト Docker]  ※ DinD sandbox なし
  ├─ chaos-eater-gui / api / redis
  └─ kind chaos-eater-cluster + Chaos Mesh
旧 sandbox 環境は凍結（stop・コードは残置・触らない）
```

詳細: `pipeline_v0/cases/minimal-env-ready.md`

```bash
sg docker -c 'bash pipeline_v0/scripts/setup_minimal_env.sh'
sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke_host.sh'
```

健全性の合格ライン: host 版 docker-env-smoke の T0/T1/T2 が PASS。

## 前の環境 → なぜこうなったか

| | 前（〜2026-11-02 再作成前） | いま（比較用1個） |
|--|---------------------------|-------------------|
| 外側 sandbox / gui / api | 同じコンテナを長期間稼働 | **同じものを継続**（gui/api は消していない） |
| kind クラスタ | 作成から約9日。scheduler CrashLoop（Restarts 700+）、controller も大量再起動 | **削除して新規作成**（AGE 十数分〜）。scheduler Ready を確認 |
| 残骸 | `example-pod` OOMKilled などが default に残存 | 再作成で消えた。スモークでクリーンに確認 |
| 何が悪かったか | 公式CEのロジック以前に、**k8s 制御プレーンがリーダー選出タイムアウトで落ち続ける**状態。Pod を Running にできない／Chaos も不安定 | 制御プレーンを新品にしたので、小さなケース（deploy→kill）が通る |
| 監視 | `monitor_live` はホスト側で継続可 | 比較ランは run ごとの `monitor/` も使う |
| 研究の位置づけ | 「公式がなぜ止まるか」の切り分けに時間 | **実験を起動するための基盤1個**として使う |

要点: 新しい「環境」はマシンを替えたのではなく、**壊れていた kind（中の k8s）だけを作り直して、比較実験用の Docker 実行基盤として定義し直した**、ということ。

## 次にやること（この1個の上で）

1. 提案: `nginx-weak-podkill` を C3 で完走  
2. 従来: 同じクラスタで公式 GUI C0 を同じ nginx 条件で完走  
3. 両方の記録（時間・成否・token / L-API）を並べる  
4. その後、障害種類・構成を変えたケースを追加  
