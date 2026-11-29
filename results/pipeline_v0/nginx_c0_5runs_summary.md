# nginx C0 5 runs summary

| # | ラベル | 判定 | cycle時間 | 実験実行 | token合計 | invent (calls) | repair (calls) |
|---|--------|------|-----------|----------|-----------|----------------|----------------|
| 1 | 最小環境C0 | OK 直しあり完走 | 618s (10.3m) | 131+267 (Σ398s) | 82340 | 76656 (28) | 5684 (1) |
| 2 | 共有パイプラインC0 | OK 直しあり完走 | 869s (14.5m) | 307+278 (Σ585s) | 82273 | 76693 (28) | 5580 (1) |
| 3 | ASE nginx-1 | OK 直しあり完走 | 864s (14.4m) | 166+239 (Σ405s) | 84082 | 78057 (28) | 6025 (1) |
| 4 | ASE nginx-2 | OK 直しあり完走 | 861s (14.4m) | 101+471 (Σ572s) | 80214 | 75143 (28) | 5071 (1) |
| 5 | ASE nginx-5（五回目） | FAIL | — | 108+346+303+204 (Σ960s) | 140621 | 118335 (38) | 22286 (3) |

## パス

- #1 最小環境C0: `/home/bp23059/chaos-eater/sandbox/cycle_20261106_065145`
- #2 共有パイプラインC0: `/home/bp23059/chaos-eater/sandbox/cycle_20261116_021353`
- #3 ASE nginx-1: `/home/bp23059/chaos-eater/evaluation/ase2025/results_minimal_20261107/gpt-4o-2024-08-06-nginx-1`
- #4 ASE nginx-2: `/home/bp23059/chaos-eater/evaluation/ase2025/results_minimal_20261107/gpt-4o-2024-08-06-nginx-2`
- #5 ASE nginx-5（五回目）: `/home/bp23059/chaos-eater/evaluation/ase2025/results_minimal_20261107/gpt-4o-2024-08-06-nginx-5`
