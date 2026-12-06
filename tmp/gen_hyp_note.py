import json
from collections import defaultdict
from pathlib import Path

PRICES = {
    "openai/gpt-4o-2024-08-06": (2.50, 10.0),
    "openai/gpt-4o-mini-2024-07-18": (0.15, 0.60),
}
ROOT = Path("/home/bp23059/chaos-eater/sandbox")
ALL4O = [
    ("A1", "cycle_20261124_082822"),
    ("A2", "cycle_20261129_040002"),
    ("A3", "cycle_20261129_074830"),
    ("A4", "cycle_20261129_081637"),
    ("A5", "cycle_20261129_082349"),
]
HYP = [
    ("H1", "cycle_20261206_040515", "sandbox/nginx_c0_hypothesis_cascade_20261206_040507"),
    ("H2", "cycle_20261206_043041", "sandbox/nginx_c0_hypothesis_cascade_r1_20261206_043032"),
    ("H3", "cycle_20261206_045311", "sandbox/nginx_c0_hypothesis_cascade_r2_20261206_044604"),
    ("H4", "cycle_20261206_050800", "sandbox/nginx_c0_hypothesis_cascade_r3_20261206_050431"),
    ("H5", "cycle_20261206_051907", "sandbox/nginx_c0_hypothesis_cascade_r4_20261206_051901"),
]
PHASES = ["preprocessing","hypothesis","experiment","experiment_replan","analysis","improvement","postprocessing"]
ESC_AGENTS = ["steady_state_draft","state_inspection","threshold_definition","unittest_writing","steady_state_completion_check","fault_scenario_assumption","fault_refiner"]

def load(cycle, force_4o=False):
    agents = defaultdict(lambda: {"in":0,"out":0,"tok":0,"usd":0.0,"calls":0})
    models = defaultdict(lambda: {"in":0,"out":0,"tok":0,"usd":0.0,"calls":0})
    phases = defaultdict(lambda: {"in":0,"out":0,"tok":0,"usd":0.0,"calls":0})
    with (ROOT/cycle/"logs"/"agent_log.jsonl").open() as f:
        for line in f:
            o=json.loads(line)
            if o.get("type")!="add_log":
                continue
            log=o.get("log") or {}
            u=log.get("token_usage") or {}
            tin=int(u.get("input_tokens") or 0); tout=int(u.get("output_tokens") or 0)
            m=log.get("model_name")
            if force_4o or not m:
                m="openai/gpt-4o-2024-08-06"
            pin,pout=PRICES[m]
            cost=tin/1e6*pin + tout/1e6*pout
            name=log.get("agent_name") or "?"
            for bucket,key in ((agents,name),(models,m),(phases,o.get("phase") or "?")):
                bucket[key]["in"]+=tin
                bucket[key]["out"]+=tout
                bucket[key]["tok"]+=tin+tout
                bucket[key]["usd"]+=cost
                bucket[key]["calls"]+=1
    esc=defaultdict(lambda: {"escalate":0,"cheap_ok":0,"expensive_ok":0})
    ev=ROOT/cycle/"cascade_events.jsonl"
    if ev.exists():
        for line in ev.open():
            e=json.loads(line)
            act=e.get("action")
            if act in esc[e.get("agent") or "?"]:
                esc[e.get("agent") or "?"][act]+=1
    faults=sorted(p.stem for p in (ROOT/cycle/"hypothesis"/"faults").glob("*.yaml"))
    data=json.loads((ROOT/cycle/"hypothesis"/"steady_states.json").read_text())
    elems=data.get("elems") if isinstance(data, dict) else data
    ss=[s.get("name") for s in elems]
    return {"agents":agents,"models":models,"phases":phases,"esc":esc,"faults":faults,"ss":ss}

def avg(rows, field):
    acc=defaultdict(lambda: {"in":0.0,"out":0.0,"tok":0.0,"usd":0.0,"calls":0.0})
    n=len(rows)
    for row in rows:
        for k,v in row[field].items():
            for f in acc[k]:
                acc[k][f]+=v[f]
    for v in acc.values():
        for f in v:
            v[f]/=n
    return acc

A=[{"id":i,"cycle":c, **load(c, True)} for i,c in ALL4O]
H=[{"id":i,"cycle":c,"out":o, **load(c, False)} for i,c,o in HYP]
Aa, Ha = avg(A,"agents"), avg(H,"agents")
Ap, Hp = avg(A,"phases"), avg(H,"phases")

L=[]
def w(s=""):
    L.append(s)

w("# 2026-12-06 仮説カスケード完走5本の結果と考察")
w()
w("更新: 2026-12-06")
w()
w("このファイルだけで数字を再計算できる。ログ本体や他メモを開かなくても、下の表の input_tokens / output_tokens と単価から USD が再現する。比較はすべて完走5本の平均。1本だけの高低では言わない。")
w()
w("---")
w()
w("## 考えたこと")
w()
w("1. これまでの単体カスケード（fault_refiner だけ、scrope_adjustment だけ）は、その枠の USD は下がった。サイクル全体の token / USD は all-4o 平均より下がったとは言えなかった。")
w("2. 仮説フェーズが all-4o の token の大きな塊だったので、仮説のエージェントをまとめて mini から始め、足りなければ gpt-4o へ上げる実験にした。scrope、analysis、improvement はこの実験ではカスケードしない。")
w("3. 上げ判定は、既存の threshold / unittest / fault_refiner を維持し、draft / inspection / completion / fault_scenario は空や使えない出力のときだけ上げる。")
w("4. 見たいのは完走率ではなく費用。token が増えても、公開料金で換算した USD が下がるか。呼び出しが2回になる枠は、4o を1回だけ使うより高くなり得る。")
w("5. 5本を平均したあとで分かったこと: 仮説の USD は下がる。ただし mini の fault_scenario は毎回故障を3本出し、再計画の scrope_adjustment が故障の本数だけ 4o で呼ばれる。その増加が仮説の節約をほぼ打ち消す。")
w()
w("## 条件")
w()
w("- 題材: `examples/nginx`。Chaos Mesh replicas は 1。seed=42、temperature=0。")
w("- 指示文: `The Chaos-Engineering experiment must be completed within 1 minute.`")
w("- 実行: `python3 -m pipeline_v0.src.run_c0_official`。各本の前に foundation smoke が PASS している。H3 以降は smoke の前に kind ノードと `chaos-eater-api` を再起動している。")
w("- 仮説カスケードのモデル指定:")
w("  - `--model openai/gpt-4o-2024-08-06`")
w("  - `--phase-model hypothesis=openai/gpt-4o-mini-2024-07-18`")
w("  - `--cascade-hypothesis`")
w("  - `--cascade-cheap-model openai/gpt-4o-mini-2024-07-18`")
w("  - `--cascade-expensive-model openai/gpt-4o-2024-08-06`")
w("- 仮説でカスケードしたエージェント: `steady_state_draft`, `state_inspection`, `threshold_definition`, `unittest_writing`, `steady_state_completion_check`, `fault_scenario_assumption`, `fault_refiner`。")
w("- 4o のまま: preprocessing、experiment、experiment_replan（`scrope_adjustment` を含む）、analysis、improvement、postprocessing。")
w()
w("比較相手の all-4o 完走5本は、ログに `model_name` が無い。当時の実行は全呼び出しが gpt-4o-2024-08-06 なので、全 token を 4o 単価で換算した。")
w()
w("## 費用の式")
w()
w("対象レコードは `logs/agent_log.jsonl` の `type=add_log`。`token_usage.input_tokens` と `token_usage.output_tokens` を使う。")
w()
w("| model | input USD / 1M tokens | output USD / 1M tokens |")
w("|---|---:|---:|")
w("| openai/gpt-4o-2024-08-06 | 2.50 | 10.00 |")
w("| openai/gpt-4o-mini-2024-07-18 | 0.15 | 0.60 |")
w()
w("USD = input_tokens / 1_000_000 * input単価 + output_tokens / 1_000_000 * output単価。仮説カスケードでは呼び出しごとの `model_name` で単価を選ぶ。")
w()
w("## 結論")
w()
w("1. サイクル全体の平均 token は 72864 から 106523 へ増えた（+46.2%）。平均 USD は 0.23393 から 0.23126 で、差は -0.00267（-1.1%）。5本中3本が all-4o 平均 USD を下回り、2本が上回った。")
w("2. 仮説フェーズだけの平均は、token 25726.2 から 44218.6、USD 0.08405 から 0.03778。token は増え、USD は約半分以下になった。")
w("3. 仮説の中で USD が上がったのは主に `unittest_writing`。5本とも escalate 2、cheap_ok 0。平均 calls は 1.6 から 4.0、USD は 0.01346 から 0.01881。")
w("4. `refine_fault_params_0`、`state_inspection`、`steady_state_draft`、`fault_scenario_assumption`、`steady_state_completion_check` は、token が増えても USD は下がった。mini の単価のため。")
w("5. mini の `fault_scenario_assumption` は5本とも escalate せず、故障を `PodChaos` + `NetworkChaos` + `StressChaos` の3本にした。all-4o は `StressChaos` が無く、故障は1本が1回、2本が4回。")
w("6. `scrope_adjustment` は再計画で故障1本につき1回、4o のまま呼ばれる。平均 calls は 1.8 から 3.0、USD は 0.02690 から 0.04798。仮説で減った約 0.046 USD の大半を、この増加が打ち消した。")
w("7. analysis と improvement の calls は両群とも 1。改善の中身も、単体 Pod を Deployment にする、で揃っている。回数は増えていない。1回の入力が厚くなり USD は少し増えた。")
w("8. 次に試すのは、仮説カスケードを付けたまま `scrope_adjustment` だけを mini から始めること。再計画の他エージェントは 4o のまま。毎回二度呼びになるなら、その枠は 4o に戻す。")
w()
w("## サイクル全体")
w()
w("### all-4o")
w()
w("| id | cycle | input | output | total tokens | USD | steady states | faults |")
w("|---|---|---:|---:|---:|---:|---|---|")
for r in A:
    tin=sum(v["in"] for v in r["models"].values()); tout=sum(v["out"] for v in r["models"].values())
    usd=sum(v["usd"] for v in r["models"].values())
    w(f"| {r['id']} | `{r['cycle']}` | {tin} | {tout} | {tin+tout} | {usd:.5f} | {', '.join(r['ss'])} | {', '.join(r['faults'])} |")
w("| mean |  |  |  | 72864 | 0.23393 |  |  |")
w()
w("### hypothesis cascade")
w()
w("| id | cycle | out dir | input | output | total tokens | USD | 4o tokens | 4o USD | mini tokens | mini USD | steady states | faults |")
w("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
for r in H:
    tin=sum(v["in"] for v in r["models"].values()); tout=sum(v["out"] for v in r["models"].values())
    usd=sum(v["usd"] for v in r["models"].values())
    fo=r["models"]["openai/gpt-4o-2024-08-06"]
    mi=r["models"]["openai/gpt-4o-mini-2024-07-18"]
    w(f"| {r['id']} | `{r['cycle']}` | `{r['out']}` | {tin} | {tout} | {tin+tout} | {usd:.5f} | {fo['tok']} | {fo['usd']:.5f} | {mi['tok']} | {mi['usd']:.5f} | {', '.join(r['ss'])} | {', '.join(r['faults'])} |")
w("| mean |  |  |  |  | 106523 | 0.23126 | 70581.8 | 0.22437 | 35941.2 | 0.00689 |  |  |")
w()
w("H1 は 04:05 開始の最初の1本。H2–H5 は同じ条件の追加4本で、2026-12-06 04:30 から 05:31 に1本ずつ完走した。")
w()
w("モデル内訳の平均（仮説カスケード）: gpt-4o-2024-08-06 が token 70581.8 / USD 0.22437、gpt-4o-mini-2024-07-18 が token 35941.2 / USD 0.00689。mini は token の約33.7%を使い、USD の約3.0%である。")
w()
w("## フェーズ平均")
w()
w("| phase | all-4o calls | all-4o tokens | all-4o USD | cascade calls | cascade tokens | cascade USD | USD diff |")
w("|---|---:|---:|---:|---:|---:|---:|---:|")
for ph in PHASES:
    a, h = Ap[ph], Hp[ph]
    w(f"| {ph} | {a['calls']:.1f} | {a['tok']:.1f} | {a['usd']:.5f} | {h['calls']:.1f} | {h['tok']:.1f} | {h['usd']:.5f} | {h['usd']-a['usd']:+.5f} |")
w()
w("仮説の USD diff は約 -0.046。experiment_replan の USD diff は約 +0.029。analysis + improvement + postprocessing の増加と、experiment の増加を足すと、仮説の減少をほぼ打ち消す。preprocessing はほぼ同じ。サイクルの -0.00267 はその残りである。")
w()
w("## エージェント平均")
w()
w("calls は1本あたりの平均。USD は上の式。`refine_fault_params_1` と `unittest_adjustment_1` は、all-4o の5本には無く、仮説カスケードの一部にだけ出た2周目である。")
w()
w("| agent | all-4o calls | all-4o input | all-4o output | all-4o tokens | all-4o USD | cascade calls | cascade input | cascade output | cascade tokens | cascade USD |")
w("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for n in sorted(set(Aa)|set(Ha), key=lambda n: -(Aa.get(n) or {"usd":0})["usd"]):
    a=Aa.get(n, {"calls":0,"in":0,"out":0,"tok":0,"usd":0})
    h=Ha.get(n, {"calls":0,"in":0,"out":0,"tok":0,"usd":0})
    w(f"| `{n}` | {a['calls']:.1f} | {a['in']:.1f} | {a['out']:.1f} | {a['tok']:.1f} | {a['usd']:.5f} | {h['calls']:.1f} | {h['in']:.1f} | {h['out']:.1f} | {h['tok']:.1f} | {h['usd']:.5f} |")
w()
w("## cascade 判定（仮説カスケード5本）")
w()
w("escalate はその回で安いモデルを捨てて 4o を呼び直した回数。cheap_ok は mini の1回で通った回数。expensive_ok は上げたあと 4o で通った回数。表のセルは `escalate/cheap_ok/expensive_ok`。")
w()
w("| agent | " + " | ".join(r["id"] for r in H) + " | mean escalate | mean cheap_ok |")
w("|---|" + "---|"*5 + "---:|---:|")
for name in ESC_AGENTS:
    cells=[]; er=cr=0
    for r in H:
        e=r["esc"][name]
        cells.append(f"{e['escalate']}/{e['cheap_ok']}/{e['expensive_ok']}")
        er+=e["escalate"]; cr+=e["cheap_ok"]
    w(f"| `{name}` | " + " | ".join(cells) + f" | {er/5:.1f} | {cr/5:.1f} |")
w()
w("`unittest_writing` の `2/0/2` は、定常状態2つとも mini のコードが空で、4o に上げて通った、という意味。`fault_refiner` の H3 と H5 の escalate 1 は、3故障のうち1つだけ dry-run 失敗で 4o に上がった。`fault_scenario_assumption` は5本とも mini の1回で通っている。3本の故障リストは 4o が書き直したものではない。")
w()
w("## 本ごとのエージェント")
w()
w("各行は calls / input_tokens / output_tokens / total_tokens / USD。0回のエージェントは書かない。")
w()

def dump(title, rows):
    w(f"### {title}")
    w()
    for r in rows:
        w(f"#### {r['id']} `{r['cycle']}`")
        w()
        w("| agent | calls | input | output | tokens | USD |")
        w("|---|---:|---:|---:|---:|---:|")
        for n,v in sorted(r["agents"].items(), key=lambda kv: -kv[1]["usd"]):
            w(f"| `{n}` | {v['calls']} | {v['in']} | {v['out']} | {v['tok']} | {v['usd']:.5f} |")
        w()

dump("all-4o", A)
dump("hypothesis cascade", H)

w("## 呼び出し回数と1回の厚さ")
w()
w("サイクル token の差は 106523 - 72864 = 33659。両群に存在するエージェントについて、差を次の2つに分けた。")
w()
w("- 回数の増加分: (cascade calls - all-4o calls) * all-4o の1回あたり token")
w("- 1回が厚くなった分: cascade calls * (cascade の1回あたり token - all-4o の1回あたり token)")
w()
w("| agent | all-4o calls | cascade calls | token diff | from extra calls | from thicker call | USD diff |")
w("|---|---:|---:|---:|---:|---:|---:|")
fc_sum=fs_sum=0.0
order=sorted(set(Aa)&set(Ha), key=lambda n: -(Ha[n]["tok"]-Aa[n]["tok"]))
for n in order:
    a, h = Aa[n], Ha[n]
    dtok=h["tok"]-a["tok"]
    if abs(dtok)<50 and abs(h["usd"]-a["usd"])<0.0005:
        continue
    tpc_a=a["tok"]/a["calls"]; tpc_h=h["tok"]/h["calls"]
    fc=(h["calls"]-a["calls"])*tpc_a
    fs=h["calls"]*(tpc_h-tpc_a)
    fc_sum+=fc; fs_sum+=fs
    w(f"| `{n}` | {a['calls']:.1f} | {h['calls']:.1f} | {dtok:.1f} | {fc:.1f} | {fs:.1f} | {h['usd']-a['usd']:+.5f} |")
w()
w(f"両群に存在するエージェントの合計は、回数増が {fc_sum:.0f} token、1回の厚さが {fs_sum:.0f} token。仮説カスケードにだけ出た `refine_fault_params_1`（平均 token {Ha['refine_fault_params_1']['tok']:.1f}、USD {Ha['refine_fault_params_1']['usd']:.5f}、calls {Ha['refine_fault_params_1']['calls']:.1f}）と `unittest_adjustment_1`（平均 token {Ha['unittest_adjustment_1']['tok']:.1f}、USD {Ha['unittest_adjustment_1']['usd']:.5f}、calls {Ha['unittest_adjustment_1']['calls']:.1f}）は、上の表の外の追加呼び出しである。")
w()
w("仮説フェーズに限ると、token は 25726.2 から 44218.6（差 18492.4）。このうち約 16500 が呼び出し回数の増加、約 2000 が1回あたりの厚さである。回数増の内訳は、`unittest_writing` の二度呼び、`threshold_definition` の一部二度呼び、故障3本による `refine_fault_params` の calls 増、定常状態が毎回2つになったことによる draft / inspection の calls 増。")
w()
w("## 故障3本が後段に与えた影響")
w()
w("`experiment_replan_agent.replan_scope` は `fault_injection` の配列を1件ずつ回り、そのたびに `scrope_adjustment` を1回呼ぶ。カスケードはこの実験ではオフなので、各回は gpt-4o-2024-08-06 の1回である。")
w()
w("| group | run | scrope calls | improvement calls | analysis calls | experiment_replan calls | experiment calls | fault count |")
w("|---|---|---:|---:|---:|---:|---:|---:|")
for r in A:
    w(f"| all-4o | {r['id']} | {r['agents']['scrope_adjustment']['calls']} | {r['agents']['improvement_0']['calls']} | {r['agents']['analysis_0']['calls']} | {r['phases']['experiment_replan']['calls']} | {r['phases']['experiment']['calls']} | {len(r['faults'])} |")
for r in H:
    w(f"| cascade | {r['id']} | {r['agents']['scrope_adjustment']['calls']} | {r['agents']['improvement_0']['calls']} | {r['agents']['analysis_0']['calls']} | {r['phases']['experiment_replan']['calls']} | {r['phases']['experiment']['calls']} | {len(r['faults'])} |")
w()
w("all-4o の scrope calls は故障本数と一致する（A1 は1、A2–A5 は2）。仮説カスケードの scrope calls は H1–H5 すべて3で、故障3本と一致する。analysis と improvement は10本とも1回。experiment フェーズの calls も10本とも5で、回数は増えていない。実験計画の token 増は、渡される仮説が長くなった分である。")
w()
w("改善文の型も両群で同じである。単体 Pod の restartPolicy と冗長性の不足を指摘し、Pod を複数 replica の Deployment に変える、という内容だった。仮説カスケードだから改善が走った、という差はない。")
w()
w("## 考察")
w()
w("- token と USD は比例しない。比例が外れるのは、mini の1回で終わった呼び出しだけである。4o のままのエージェントは、token が増えた分だけ USD も増える。")
w("- 仮説を束で見ると安くなっている。個別では `unittest_writing` が高い。二度呼びは mini の代金に 4o の代金が乗るので、その枠は最初から 4o の1回の方が安い。")
w("- サイクル全体が安くなったとはまだ言えない。仮説の USD 減と、故障が3本になったことによる scrope の USD 増が主に打ち消し、残りは実験計画・分析・改善・要約の入力が厚くなった分である。結果の平均 USD 差は -1.1% で、token は +46.2%。")
w("- 故障が3本なのは、4o が3本を出そうとして足りなかった記録ではない。all-4o の fault_scenario の出力が1本または2本で、mini の fault_scenario の出力が毎回3本だった。")
w("- 再計画へ mini を入れるなら、再計画全体ではなく `scrope_adjustment` だけが、今回の打ち消しの本体に対応する。過去の scrope 単独カスケード（仮説は 4o、escalate 0/5）では枠 USD は大きく下がっていた。今回の条件は、仮説カスケードで故障が3本のまま scrope だけを足す、である。")
w()
w("## このファイルに無いもの")
w()
w("- プロンプト全文、生成コード、kubectl ログ、smoke の生ログはここには写していない。費用と比較に使った token、USD、calls、cascade 判定、steady state 名、fault 名は上の表がすべてである。")
w("- analysis / improvement 用に後からコードへ足したカスケードは、この5本では有効にしていない。")
w()

out = Path("/home/bp23059/chaos-eater/research-project-handoff/experiments/2026-12-06-仮説カスケード完走5本の結果と考察.md")
out.write_text("\n".join(L) + "\n", encoding="utf-8")
print("lines", len(L), "bytes", out.stat().st_size)
# sanity: phase usd diffs
print("hyp usd", f"{Hp['hypothesis']['usd']:.5f}", "replan", f"{Hp['experiment_replan']['usd']:.5f}")
print("mean check", sum(sum(v['tok'] for v in r['models'].values()) for r in H)/5)
