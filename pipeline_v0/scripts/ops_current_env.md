# 現環境オペレーション（教授方針寄り）

## 目的（2026-11-02 更新）

**従来手法と提案手法を同じ条件で最後まで起動できる Docker 環境を1個持つ。**  
定義: `pipeline_v0/cases/comparison-env-one-docker.md`  
（前の壊れた kind を作り直し、比較用基盤として使う。マシン自体は aw2022 のまま。）

健全性チェック: `pipeline_v0/cases/docker-env-smoke.md`（T0→T1→T2）  
提案ケース: `pipeline_v0/cases/nginx-weak-podkill.md`（C3）  
従来: 同じクラスタ上の公式 GUI（C0）

## いまの使い方

### Docker 環境スモーク（LLMなし）

```bash
# kind が CrashLoop 等で壊れているとき（gui/api は維持）
sg docker -c 'bash pipeline_v0/scripts/recreate_kind_in_sandbox.sh'

# T0→T1→T2 + 監視（成果物: pipeline_v0/results/docker_env_smoke_*/）
sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke.sh'
```


### Docker 監視（常時）

```bash
# 起動（10秒間隔）。成果物: pipeline_v0/results/monitor_live/
sg docker -c 'bash pipeline_v0/scripts/monitor_docker.sh pipeline_v0/results/monitor_live 10'
```

止める:

```bash
kill $(cat pipeline_v0/results/monitor_live/monitor.pid)
```

見るファイル:

- `docker_stats.csv` … ホスト（sandbox / ollama）
- `docker_stats_inner.csv` … sandbox 内（api / gui / kind / redis）

### ChaosEater

- GUI: http://localhost:3000
- API: http://localhost:8000
- Chaos Mesh: http://localhost:2333

推奨条件（記録用）: `gpt-4o-2024-08-06` / seed=42 / temp=0 / examples/nginx / 1 minute

### 停止したら初期化前に残すもの

1. `monitor_live` の CSV（またはコピー）
2. `sandbox/cycle_*` 全体
3. 必要なら: `kubectl get workflow,workflownode,pods -A` と API ログ末尾

その後 API 再起動や cluster 作り直し。

### クラスタが怪しいとき

症状: Pod が Pending のまま、scheduler / controller の Restarts が多い。

```bash
sg docker -c 'docker exec chaos-eater-sandbox kubectl --context kind-chaos-eater-cluster get pods -n kube-system'
```

悪化したら kind 作り直し（`make cluster-sandbox` は末尾が foreground の `compose up` なので、ログ追従で終わらない点に注意。Ctrl+C してよいことが多い）。
