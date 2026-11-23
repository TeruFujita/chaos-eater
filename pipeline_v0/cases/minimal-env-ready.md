# 最低限環境（完結用・1個）— Ready

日付: 2026-11-06  
目的: 入れ子 DinD なしで、小さなケースを最後まで回せる比較用基盤を1つ持つ。

## 構成（旧との違い）

| | 旧（凍結） | いま（本線） |
|--|------------|--------------|
| 外側 | sandbox(DinD) | **なし** |
| kind | sandbox の中 | **ホスト Docker 上** |
| GUI/API/redis | sandbox の中 | **ホスト Docker 上** |
| ツール | コンテナ内 | `~/.local/bin`（sudo 不要） |

旧 sandbox は stop 済み・コードは残置。触らない。

## いま動いているもの

- kind: `kind-chaos-eater-cluster`
- GUI: http://127.0.0.1:3000
- API: http://127.0.0.1:8000
- Chaos Mesh: クラスタ内 Running
- スモーク: `docker_env_smoke_host_20261106_050800` **全 PASS**（T0/T1/T2）

## 起動・停止

```bash
# 初回／壊れたとき
sg docker -c 'bash pipeline_v0/scripts/setup_minimal_env.sh'

# アプリだけ再起動
sg docker -c 'docker compose -f docker/docker-compose.minimal-standalone.yaml --env-file docker/.env up -d'

# 停止（kind は残す）
sg docker -c 'docker compose -f docker/docker-compose.minimal-standalone.yaml --env-file docker/.env down'
```

## 次に回すもの（同じ環境）

1. 提案 C3: `sg docker -c 'bash pipeline_v0/scripts/run_mini_case_host.sh'`
2. 従来 C0: GUI で nginx / gpt-4o-2024-08-06 / seed=42 / temp=0

揃える: 題材・故障・成功の見え方。変えたのは Docker の積み方だけ。
