# 小さなテストケース: docker-env-smoke

目的: **いまの Docker / kind 環境が調査・実験に使えるか**を、LLM なしで層ごとに確認する。  
教授方針の「現環境で回る＋Docker監視」向けの定規。C0 GUI や repair LLM は含めない。

## 何を固定しているか

| 段階 | 固定内容 |
|------|----------|
| 監視 | `monitor_docker.sh`（数秒おき docker stats） |
| T0 | 何もデプロイせず監視だけ（アイドル基準） |
| T1 | 公式 `examples/nginx/pod.yaml` を deploy → Running → delete |
| T2 | nginx Pod + 固定 `pod-kill.yaml` → Pod 消滅を確認 |

経路: sandbox 内 kind（`kind-chaos-eater-cluster`）。GUI / R-API 不使用。

## 通す流れ

1. **T0**: 監視 N 秒 → L-API / kind のベースラインを CSV に残す
2. **T1**: Pod が Running になる（クラスタ単体が健全か）
3. **T2**: PodChaos で対象 Pod が消える（Chaos Mesh が使えるか）

## 成功の見方

| 段階 | 成功 |
|------|------|
| T0 | `monitor/` に CSV が残る。アイドル L-API が極端に暴れていないこと（目安: 数百 MiB・CPU 低） |
| T1 | `example-pod` が Running。Pending のまま終わらない |
| T2 | PodChaos 適用後、`example-pod` が消える（Never なので復帰しない） |

どれかが失敗したら、その層が環境の悪いところ。C0 や構造比較の前に直す。

## 実行方法

```bash
# 監視付きで T0→T1→T2（推奨）
sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke.sh'

# アイドル秒数だけ変える（デフォルト 60）
sg docker -c 'bash pipeline_v0/scripts/run_docker_env_smoke.sh 90'

# kind が壊れているとき（gui/api は触らずクラスタだけ作り直し）
sg docker -c 'bash pipeline_v0/scripts/recreate_kind_in_sandbox.sh'
```

成果物: `pipeline_v0/results/docker_env_smoke_<stamp>/`

## 既存ケースとの違い

| | nginx-weak-podkill (C3) | **このケース** |
|--|-------------------------|----------------|
| 目的 | invent 固定で現象再現 | **Docker/kind の健全性調査** |
| 経路 | `pipeline_v0` Python | kubectl + 監視スクリプト |
| LLM | なし | なし |
| 失敗時の意味 | fixture/経路の問題も混ざる | **環境層の問題として切り分けやすい** |
