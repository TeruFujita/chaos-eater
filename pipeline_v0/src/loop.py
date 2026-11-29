from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from pipeline_v0.src.c0_compat_log import (
    append_agent_log,
    ensure_cycle_dirs,
    summarize_agent_log,
    write_job_info,
    write_json,
)
from pipeline_v0.src.deploy import deploy_example
from pipeline_v0.src.inject import inject_faults
from pipeline_v0.src.k8s_ops import cluster_reachable
from pipeline_v0.src.load_fixture import load_config
from pipeline_v0.src.metrics import append_event
from pipeline_v0.src.repair_llm import repair
from pipeline_v0.src.replan_rules import apply_rules
from pipeline_v0.src.slots import (
    PAPER_SLOT_MAP,
    resolve_slots,
    run_verify_slot,
    stage_print,
)

# Inner-frame ablation. C0 = official ChaosEater (not this module).
MODES = {
    "C1": "fixed verify core; inject optional",
    "C2": "C1 + skip preprocess LLM accounting",
    "C3": "fixed verify + fixed inject (critical LLM-free path)",
    "C4": "C3 + repair Large on NG",
    "C5": "optional Small-then-Large repair",
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="pipeline_v0: critical path = fixed verify/inject (LLM=None invent)"
    )
    parser.add_argument("--config", required=True, help="pipeline_v0/configs/*.yaml")
    parser.add_argument("--mode", default="C3", choices=sorted(MODES))
    parser.add_argument(
        "--execute",
        action="store_true",
        help="talk to the cluster (deploy/verify/inject)",
    )
    parser.add_argument(
        "--skip-repair",
        action="store_true",
        help="do not call repair LLM",
    )
    parser.add_argument(
        "--with-repair",
        action="store_true",
        help="call repair LLM on post_verify NG (default for C4/C5)",
    )
    parser.add_argument(
        "--out-dir",
        default="",
        help="override metrics/cycle out dir (C0-compatible layout)",
    )
    args = parser.parse_args()
    if args.skip_repair:
        skip_repair = True
    elif args.with_repair or args.mode in {"C4", "C5"}:
        skip_repair = False
    else:
        skip_repair = True

    root = _repo_root()
    cfg_path = Path(args.config)
    if not cfg_path.is_absolute():
        cfg_path = root / cfg_path
    config = load_config(cfg_path)
    out_dir = Path(args.out_dir) if args.out_dir else root / config.get("metrics", {}).get(
        "out_dir", "pipeline_v0/results"
    )
    if not out_dir.is_absolute():
        out_dir = root / out_dir

    model_name = (config.get("repair") or {}).get("model_name") or "openai/gpt-4o-2024-08-06"
    slots = resolve_slots(config)
    dirs = ensure_cycle_dirs(out_dir)
    write_job_info(out_dir, mode=args.mode, config=config, model_name=model_name)

    # Snapshot fixtures as "fixed invent" counterparts of C0 hypothesis/experiment dirs
    plan = config.get("plan")
    if plan:
        src = root / plan
        if src.is_file():
            shutil.copy2(src, dirs["hypothesis"] / "plan.json")
    for i, rel in enumerate(config.get("faults") or []):
        src = root / rel
        if src.is_file():
            shutil.copy2(src, dirs["experiment"] / f"fault_{i}_{Path(rel).name}")
    for i, rel in enumerate(config.get("verify") or []):
        src = root / rel
        if src.is_file():
            shutil.copy2(src, dirs["hypothesis"] / f"verify_{i}_{Path(rel).name}")
    write_json(
        dirs["inputs"] / "fixture_manifest.json",
        {
            "example_dir": config.get("example_dir"),
            "verify": config.get("verify"),
            "faults": config.get("faults"),
            "plan": config.get("plan"),
            "invent": "fixture_fixed",
            "slots": slots,
        },
    )
    write_json(dirs["inputs"] / "paper_slot_map.json", PAPER_SLOT_MAP)

    summary: dict = {
        "mode": args.mode,
        "mode_meaning": MODES[args.mode],
        "example": config.get("example"),
        "example_dir": config.get("example_dir"),
        "execute": args.execute,
        "skip_repair": skip_repair,
        "slots": slots,
        "paper_slot_map": PAPER_SLOT_MAP,
        "invent_llm_calls": 0,
        "llm_calls": 0,
        "cycle_dir": str(out_dir),
        "note": (
            "slots verify/inject/repair are research names. "
            "See paper_slot_map for official LLM agents replaced when backend=code. "
            "C0-compatible logs under logs/agent_log.jsonl."
        ),
    }
    stage_print(
        f"slots verify={slots['verify']} inject={slots['inject']} repair={slots['repair']}"
    )

    if not args.execute:
        summary["status"] = "dry-run"
        summary["would"] = [
            "deploy examples/* yaml",
            "pre-verify fixture scripts",
            "inject fixture Chaos Mesh YAML" if args.mode in {"C3", "C4", "C5"} else "skip inject",
            "post-verify",
            "repair skipped" if skip_repair else "repair Large (API)",
        ]
        append_event(out_dir, {"event": "pipeline_plan", "summary": summary})
        write_json(dirs["outputs"] / "output.json", summary)
        print(json.dumps(summary, ensure_ascii=True, indent=2))
        return

    ok, msg = cluster_reachable()
    if not ok:
        summary["status"] = "blocked"
        summary["error"] = f"cluster not reachable: {msg}"
        append_event(out_dir, {"event": "pipeline_blocked", "summary": summary})
        write_json(dirs["outputs"] / "output.json", summary)
        print(json.dumps(summary, ensure_ascii=True, indent=2))
        raise SystemExit(2)

    # --- phases aligned with C0 names ---
    stage_print("deploy")
    summary["deploy"] = deploy_example(root, config)
    append_agent_log(
        out_dir,
        "preprocessing",
        agent_name="fixed_deploy",
        extra={"deploy": summary["deploy"]},
    )

    stage_print(f"pre_verify backend={slots['verify']}")
    summary["pre_verify"] = run_verify_slot(
        root, config, backend=slots["verify"], label="pre_verify"
    )
    if summary["pre_verify"].get("status") == "error":
        summary["status"] = "error"
        summary["error"] = summary["pre_verify"].get("error")
        write_json(out_dir / "summary.json", summary)
        print(json.dumps(summary, ensure_ascii=True, indent=2))
        raise SystemExit(2)
    append_agent_log(
        out_dir,
        "hypothesis",
        agent_name=f"verify_pre_{slots['verify']}",
        extra={"pre_verify": summary["pre_verify"]},
    )
    write_json(dirs["hypothesis"] / "pre_verify.json", summary["pre_verify"])

    do_inject = args.mode in {"C3", "C4", "C5"} or (
        args.mode in {"C1", "C2"} and bool(config.get("faults"))
    )
    # inject slot: code path only for now (llm not wired)
    if do_inject:
        if slots["inject"] == "llm":
            summary["inject"] = {
                "status": "error",
                "ok": False,
                "slot": "inject",
                "backend": "llm",
                "llm_calls": 0,
                "error": "inject backend=llm is not wired yet. Use code.",
                "paper_map": PAPER_SLOT_MAP["inject"],
            }
            summary["status"] = "error"
            summary["error"] = summary["inject"]["error"]
            write_json(out_dir / "summary.json", summary)
            print(json.dumps(summary, ensure_ascii=True, indent=2))
            raise SystemExit(2)
        stage_print(f"inject backend={slots['inject']}")
        summary["inject"] = inject_faults(root, config)
        summary["inject"]["slot"] = "inject"
        summary["inject"]["backend"] = "code"
        summary["inject"]["paper_map"] = PAPER_SLOT_MAP["inject"]
    else:
        summary["inject"] = {"status": "skipped", "llm_calls": 0, "slot": "inject"}
    append_agent_log(
        out_dir,
        "experiment",
        agent_name=f"inject_{slots['inject']}",
        extra={"inject": summary["inject"]},
    )
    write_json(dirs["experiment"] / "inject.json", summary["inject"])

    stage_print(f"post_verify backend={slots['verify']}")
    summary["post_verify"] = run_verify_slot(
        root, config, backend=slots["verify"], label="post_verify"
    )
    append_agent_log(
        out_dir,
        "analysis",
        agent_name=f"verify_post_{slots['verify']}",
        extra={"post_verify": summary["post_verify"]},
    )
    write_json(dirs["analysis"] / "analysis0.json", summary["post_verify"])

    fail_log = ""
    if not summary["post_verify"].get("ok"):
        fail_log = json.dumps(summary["post_verify"], ensure_ascii=True)

    if skip_repair:
        summary["repair"] = {
            "status": "skipped",
            "reason": "critical path / --skip-repair",
            "slot": "repair",
            "backend": slots["repair"],
            "llm_calls": 0,
            "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
        }
        summary["replan"] = {"status": "skipped"}
        summary["post_repair_verify"] = {"status": "skipped"}
        append_agent_log(out_dir, "improvement", agent_name="improvement_skipped")
    else:
        if slots["repair"] == "code":
            # Standalone loop.py does not host Improver; use official C0
            # (run_c0_official.py --slot-repair code) for repair=code ablation.
            summary["repair"] = {
                "status": "error",
                "slot": "repair",
                "backend": "code",
                "llm_calls": 0,
                "error": (
                    "pipeline_v0 loop.py has no Improver; use "
                    "run_c0_official.py --slot-repair code for official repair=code."
                ),
                "paper_map": PAPER_SLOT_MAP["repair"],
            }
            summary["status"] = "error"
            summary["error"] = summary["repair"]["error"]
            write_json(out_dir / "summary.json", summary)
            print(json.dumps(summary, ensure_ascii=True, indent=2))
            raise SystemExit(2)
        stage_print(f"repair backend={slots['repair']}")
        repair_work = out_dir / "repair_work"
        summary["repair"] = repair(
            config,
            fail_log=fail_log or "post_verify ok",
            execute=True,
            root=root,
            work_dir=repair_work,
            cycle_dir=out_dir,
        )
        summary["repair"]["slot"] = "repair"
        summary["repair"]["backend"] = "llm"
        summary["repair"]["paper_map"] = PAPER_SLOT_MAP["repair"]
        # repair() already wrote improvement phase to agent_log when cycle_dir set
        summary["replan"] = apply_rules(config, summary["repair"])
        cfg_after = dict(config)
        if summary["replan"].get("verify"):
            cfg_after["verify"] = summary["replan"]["verify"]
        elif config.get("example") == "nginx":
            cfg_after["verify"] = [
                "pipeline_v0/fixtures/nginx/verify/app_label_running.py"
            ]
        stage_print(f"post_repair_verify backend={slots['verify']}")
        summary["post_repair_verify"] = run_verify_slot(
            root, cfg_after, backend=slots["verify"], label="post_repair_verify"
        )
        append_agent_log(
            out_dir,
            "postprocessing",
            agent_name=f"verify_post_repair_{slots['verify']}",
            extra={"post_repair_verify": summary["post_repair_verify"]},
        )
        write_json(dirs["analysis"] / "analysis_post_repair.json", summary["post_repair_verify"])

    usage_summary = summarize_agent_log(out_dir)
    repair_calls = int((summary.get("repair") or {}).get("llm_calls") or 0)
    summary["repair_llm_calls"] = repair_calls
    summary["llm_calls"] = repair_calls
    summary["token_usage_summary"] = usage_summary
    summary["critical_signal"] = {
        "pre_verify_ok": summary["pre_verify"].get("ok"),
        "post_verify_ok": summary["post_verify"].get("ok"),
        "post_repair_verify_ok": (summary.get("post_repair_verify") or {}).get("ok"),
        "expected_for_nginx_weak": "pre pass, post fail after pod-kill (restartPolicy Never)",
        "expected_for_c4": "same + repair LLM + post_repair_verify pass",
    }
    summary["status"] = "ok"
    append_event(out_dir, {"event": "pipeline_run", "summary": summary})
    write_json(out_dir / "summary.json", summary)
    write_json(dirs["outputs"] / "output.json", summary)
    print(json.dumps(summary, ensure_ascii=True, indent=2))

    if (
        config.get("example") == "nginx"
        and do_inject
        and skip_repair
        and summary["post_verify"].get("ok")
    ):
        raise SystemExit(3)

    if config.get("example") == "nginx" and do_inject and not skip_repair:
        if summary["post_verify"].get("ok"):
            raise SystemExit(3)
        if not (summary.get("post_repair_verify") or {}).get("ok"):
            raise SystemExit(4)


if __name__ == "__main__":
    main()
