# 小さなテストケース: nginx-weak-podkill

教授方針の「問題の発生 → 手法の適用 → 結果の確認」を、**GUI を使わず**通すための1本目。

## 何を固定しているか（事象）

| 段階 | 固定内容 |
|------|----------|
| 入力 | 公式 `examples/nginx`（単一 Pod + `restartPolicy: Never` + Service） |
| 調べ方 | `pipeline_v0/fixtures/nginx/verify/pod_running.py`（LLM なし） |
| 壊し方 | `pipeline_v0/fixtures/nginx/faults/pod-kill.yaml`（LLM なし） |
| 経路 | `pipeline_v0` mode **C3** |

## 通す流れ

1. **問題の発生前**: deploy → pre_verify = **pass**（Pod Running）
2. **問題の発生**: PodChaos pod-kill
3. **確認**: post_verify = **fail**（Never のため復帰しない）
4. **手法（このケースの範囲）**: invent を LLM にさせず、固定 verify/inject で現象を再現できること  
   - 直し（repair LLM）は **このケースではまだ含めない**（`--skip-repair` 相当）

## 論文（ChaosEater / C0 nginx）と揃えた点

- 題材は公式 nginx 例
- 弱点: 単一 Pod + `restartPolicy: Never`
- 故障: Pod kill（可用性破壊）
- 観測: Pod が Running かどうか

## 簡略化した点

| 項目 | 論文フル C0 | このケース |
|------|-------------|------------|
| 経路 | GUI + 厚い LLM invent | CLI `pipeline_v0` C3 |
| 仮説・閾値・計画の生成 | LLM | 人手固定 fixture |
| NetworkChaos / Service k6 | ありうる | なし（Pod Running のみ） |
| 1分指示の解釈 | LLM が計画 | 使わない（fault duration 30s 固定） |
| Improvement / 再実験 | あり | 未実施（次の拡張） |
| sock-shop | 論文評価のもう一方 | 対象外 |

## 成功の見方（このケース）

- `llm_calls: 0`（クリティカル経路）
- `critical_signal.pre_verify_ok: true`
- `critical_signal.post_verify_ok: false`
- 実行中の docker CPU/メモリが `results/mini_case_*/monitor/` に残ること

## 実行方法

```bash
# 監視しながら実行（推奨）
sg docker -c 'bash pipeline_v0/scripts/run_mini_case_with_monitor.sh'

# 監視のみ（別ターミナルで C0 GUI 実行中など）
sg docker -c 'bash pipeline_v0/scripts/monitor_docker.sh pipeline_v0/results/monitor_manual 5'
```

## 研究上の位置づけ

- **GUI/C0**: 公式再現・token/時間の観察（LLM 厚い）
- **このケース**: 主張の核「調べ方・壊し方を固定できる」を小さく通す舞台
- GUI に fixture をねじ込まない。起動経路を分ける。
