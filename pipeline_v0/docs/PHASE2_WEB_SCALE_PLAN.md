# 第2段階：何が既にコード化されているか

## 同じ環境でできない？

**できない理由はありません。** 研究リポジトリ（`/mnt/hdd_data/bp23059/chaos-eater`）に、第1段階・第2段階とも **同じツリーに共存** できます。

区別されているのは環境の可否ではなく、次の2点です。

1. **実行制約**（Cursor 依頼・共有サーバー方針）  
   Docker / Kubernetes / 有料 API は、研究者が明示指示するまで **起動しない**。  
   プレビュー・静的検査・合成ログ・CSV 集計は **オフラインで検証可能**。
2. **依頼文のスコープ**（12/17 第1段階タスク）  
   「第1段階の実測を見てから Web/DB を増やす」「**今回**は DB・本格 Web・Deployment **新規**に進まない」とあったため、  
   **Sock Shop 縮小版・DB・プロキシ**はまだ手を付けていません。  
   一方で **Deployment レプリカ列・FE3+BE2** は以前からリポジトリにあり、オフライン検証用 CLI もあります。

## 既にコード化済み（第2段階の「前半」）

| 内容 | 場所 |
| --- | --- |
| 例 `nginx-scale-r1/r3/r5` | `examples/nginx-scale-r*` |
| FE3 + BE2（通信なし/あり） | `examples/nginx-scale-split`, `nginx-scale-connected` |
| 静的検査・ケース定義 | `pipeline_v0/src/scale_project.py` |
| 5ケース×2方針プレビュー | `python3 -m pipeline_v0.src.run_scale_preview --matrix --mock-logs` |
| smoke/heal 分岐 | `foundation_smoke.py`, `env_heal.py`（実機は未自動実行） |
| マニフェスト棚卸し（第2段階） | `run_manifest_analysis inventory --phase phase2` |

## 未実装（第2段階の「後半」）

- 商品一覧・カート・API+DB・Sock Shop 縮小版の **マニフェストとアプリイメージ**
- 上記向けの **phase2 専用プレビュー行列**（規模が決まってから第1段階と同型で足す想定）

第1段階の **独立 Pod 3/5** 系列と、Deployment の **r1 実機完走**は別系列として記録すること（混同しない）。