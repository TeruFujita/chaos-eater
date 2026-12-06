"""Shared logging for hypothesis-agent cascades (cheap → expensive)."""
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..utils.llms import AgentLogger, llm_model_label
from ..utils.wrappers import LLM


def nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def record_hypothesis_cascade(
    events: List[Dict[str, Any]],
    event: Dict[str, Any],
    *,
    agent: str,
    criterion: str,
    work_dir: Optional[str],
    summary_name: str,
    cheap_llm: LLM,
    expensive_llm: Optional[LLM],
    agent_logger: Optional[AgentLogger] = None,
) -> None:
    event.setdefault("agent", agent)
    event.setdefault("phase", "hypothesis")
    event.setdefault("criterion", criterion)
    event.setdefault("ts", time.time())
    if "reason" not in event:
        action = event.get("action")
        if action == "cheap_ok":
            event["reason"] = "cheap output usable; no escalate"
        elif action == "expensive_ok":
            event["reason"] = "output accepted after escalate to expensive"
        elif action == "escalate":
            event["reason"] = "cheap output empty or unusable; escalate"
        else:
            event["reason"] = str(action)
    events.append(event)
    try:
        if not work_dir:
            return
        path = Path(work_dir).resolve()
        if path.name == "faults":
            cycle = path.parent.parent
        elif path.name in {"hypothesis", "steady_states"}:
            cycle = path.parent
        else:
            cycle = path
        with (cycle / "cascade_events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        summary = {
            "agent": agent,
            "enabled": expensive_llm is not None,
            "cheap_model": llm_model_label(cheap_llm),
            "expensive_model": llm_model_label(expensive_llm) if expensive_llm else None,
            "criterion": criterion,
            "events": list(events),
            "escalate_count": sum(1 for e in events if e.get("action") == "escalate"),
            "cheap_ok_count": sum(1 for e in events if e.get("action") == "cheap_ok"),
            "expensive_ok_count": sum(1 for e in events if e.get("action") == "expensive_ok"),
        }
        (cycle / summary_name).write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        if agent_logger is not None:
            agent_logger.add_cascade_judgment("hypothesis", event)
    except Exception:
        pass
