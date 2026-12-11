# nginx-plus

nginx（単体 Pod）より少し重いが、公開イメージのみで kind 上に載せやすい例。

- **フロント**: Deployment `example-deployment`、replicas=3、label `app=example`（既存 `pipeline_v0/fixtures/nginx/faults/pod-kill.yaml` の selector と互換）
- **バック**: Deployment `example-backend`、replicas=2、label `app=backend`

合計 5 Pod。マニフェストが複数あり、Service が 2 本ある点で LLM の前処理・仮説の材料が増える。

## 実行

```bash
python3 -m pipeline_v0.src.run_c0_official \
  --project-path examples/nginx-plus \
  --model openai/gpt-4o-2024-08-06 \
  ...
```

`slots.verify=code` などで fixture を省略しない限り、verify 用は `pipeline_v0/fixtures/nginx-plus/verify/` が使われる（`nginx` より長いパス名を優先）。

## smoke

`foundation_smoke` に `--project-path examples/nginx-plus` を渡すと、E4 は Deployment への PodChaos と Ready レプリカ復帰を見る（単体 Pod の「消える」テストとは別）。