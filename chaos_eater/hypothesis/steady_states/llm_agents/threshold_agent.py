import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .inspection_agent import Inspection
from ....preprocessing.preprocessor import ProcessedData
from ....utils.wrappers import LLM, LLMBaseModel, LLMField
from ....utils.llms import build_json_agent, AgentLogger, llm_model_label
from ....utils.functions import MessageLogger


#---------
# prompts
#---------
SYS_DEFINE_THRESHOLD = """\
You are a helpful AI assistant for Chaos Engineering. 
Given k8s manifests for a system, its steady state, and the current value of the steady state, you will define the threshold for the steady state.
Always keep the following rules:
- The threshold must include reasonable tolerance that makes the threshold being more easiliy satisfied to account for some fluctuations.
- The current value of the steady state must satisfy the threshold (including tolerance) as the currrent value is the normal state and the threshold represents whether the system remains normal.
- If redundancy already exists in the resource, define at least the minimum required value as the threshold.
- Explicitly specify all values related to the threshold, such as the number of resources that must be satisfied, the percentage of time it must be satisfied within the monitoring period, etc.
- {format_instructions}"""

USER_DEFINE_THRESHOLD = """\
# Here is the overview of my system:
{user_input}

# You will determine a reasonable threshold for the following steady state of my system:
{steady_state_name}: {steady_state_thought}

{inspection_summary}

# Please follow the instructions below regarding Chaos Engineering:
{ce_instructions}

Now, please define a reasonable threshold for the steady state according to the above information."""


#--------------------
# json output format
#--------------------
class Threshold(LLMBaseModel):
    thought: str = LLMField(description="Write your thought process to determine the threshold of the steady state.")
    threshold: str = LLMField(description="the threshold of the steady state, which should be satisfied satisfied in the current state.")


#------------------
# agent definition
#------------------
class ThresholdAgent:
    def __init__(
        self,
        llm: LLM,
        message_logger: MessageLogger,
        escalate_llm: Optional[LLM] = None,
        cheap_llm: Optional[LLM] = None,
    ) -> None:
        # Phase / default llm. Cascade: cheap_llm (or llm) first → escalate_llm
        # when threshold is not a non-empty string.
        self.llm = llm
        self.cheap_llm = cheap_llm
        self.escalate_llm = escalate_llm
        self.message_logger = message_logger
        self.cascade_events: List[Dict[str, Any]] = []
        self.base_messages: List[Tuple[str, str]] = [
            ("system", SYS_DEFINE_THRESHOLD),
            ("human", USER_DEFINE_THRESHOLD)
        ]

    def _escape_braces(self, text: str) -> str:
        """Escape curly braces for LangChain template."""
        return text.replace("{", "{{").replace("}", "}}")

    def _build_messages(self, retry_context: Optional[dict] = None) -> List[Tuple[str, str]]:
        """Build message list, including retry history if present."""
        messages = self.base_messages.copy()

        if retry_context and retry_context.get("history"):
            for i, entry in enumerate(retry_context["history"], 1):
                if entry.get("output"):
                    escaped_output = self._escape_braces(str(entry["output"]))
                    messages.append(("ai", escaped_output))
                if entry.get("feedback"):
                    escaped_feedback = self._escape_braces(entry['feedback'])
                    messages.append(("human", f"Feedback #{i}: {escaped_feedback}"))
            messages.append(("human", "Please revise the output based on all the feedback above."))

        return messages

    @staticmethod
    def _threshold_ok(threshold: Any, reason: Any) -> Tuple[bool, str]:
        if not isinstance(threshold, str) or not threshold.strip():
            return False, f"threshold not non-empty str (type={type(threshold).__name__})"
        if reason is not None and not isinstance(reason, str):
            return False, f"reason not str (type={type(reason).__name__})"
        return True, "threshold non-empty str"

    def _record_cascade(
        self,
        event: Dict[str, Any],
        work_dir: Optional[str],
        agent_logger: Optional[AgentLogger] = None,
    ) -> None:
        event.setdefault("agent", "threshold_definition")
        event.setdefault("phase", "hypothesis")
        event.setdefault("criterion", "threshold_nonempty_str")
        if "reason" not in event:
            action = event.get("action")
            if action == "cheap_ok":
                event["reason"] = "threshold from cheap model is non-empty str; no escalate"
            elif action == "expensive_ok":
                event["reason"] = "threshold accepted after escalate to expensive model"
            elif action == "escalate":
                event["reason"] = "cheap threshold invalid/empty/non-str; escalate to expensive"
            else:
                event["reason"] = str(action)
        self.cascade_events.append(event)
        try:
            if not work_dir:
                return
            # work_dir is typically <cycle>/hypothesis
            cycle_dir = Path(work_dir).resolve().parent
            path = cycle_dir / "cascade_events.jsonl"
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
            cheap = self.cheap_llm or self.llm
            summary = {
                "agent": "threshold_definition",
                "enabled": self.escalate_llm is not None,
                "cheap_model": llm_model_label(cheap),
                "expensive_model": llm_model_label(self.escalate_llm) if self.escalate_llm else None,
                "criterion": "threshold_nonempty_str",
                "events": list(self.cascade_events),
                "escalate_count": sum(1 for e in self.cascade_events if e.get("action") == "escalate"),
                "cheap_ok_count": sum(1 for e in self.cascade_events if e.get("action") == "cheap_ok"),
                "expensive_ok_count": sum(
                    1 for e in self.cascade_events if e.get("action") == "expensive_ok"
                ),
            }
            (cycle_dir / "cascade_summary_threshold.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            if agent_logger is not None:
                agent_logger.add_cascade_judgment("hypothesis", event)
        except Exception:
            pass

    def _stream_once(
        self,
        *,
        llm: LLM,
        input_data: ProcessedData,
        steady_state_draft: Dict[str, str],
        inspection: Inspection,
        agent_logger: Optional[AgentLogger],
        retry_context: Optional[dict],
    ) -> Tuple[Any, Any]:
        cb = agent_logger and agent_logger.get_callback(
            phase="hypothesis",
            agent_name="threshold_definition",
            llm=llm,
        )
        messages = self._build_messages(retry_context)
        agent = build_json_agent(
            llm=llm,
            chat_messages=messages,
            pydantic_object=Threshold,
            is_async=False,
        )
        self.message_logger.write("#### 🚩 Threshold\n")
        thought = None
        threshold = None
        text = ""
        for responce in agent.stream({
            "user_input": input_data.to_k8s_overview_str(),
            "ce_instructions": input_data.ce_instructions,
            "steady_state_name": steady_state_draft["name"],
            "steady_state_thought": steady_state_draft["thought"],
            "inspection_summary": inspection.to_str()},
            {"callbacks": [cb]} if cb else {}
        ):
            text = ""
            if (thought_item := responce.get("thought")) is not None:
                thought = thought_item
                text += f"`Thoughts`:\n{thought}\n"
                steady_state_draft["threshold_reason"] = thought
            if (threshold_item := responce.get("threshold")) is not None:
                threshold = threshold_item
                text += f"`Threshold`:\n{threshold}"
                steady_state_draft["threshold"] = threshold
            self.message_logger.stream(text)
        self.message_logger.stream(text, final=True)
        return threshold, thought

    def define_threshold(
        self,
        input_data: ProcessedData,
        steady_state_draft: Dict[str, str],
        inspection: Inspection,
        predefined_steady_states: list,
        agent_logger: Optional[AgentLogger] = None,
        retry_context: Optional[dict] = None,
        work_dir: Optional[str] = None,
    ) -> Dict[str, str]:
        cheap = self.cheap_llm or self.llm
        active = cheap if self.escalate_llm is not None else self.llm
        escalated = False

        if self.escalate_llm is not None:
            self.message_logger.write(
                f"Research cascade on threshold_definition: "
                f"cheap={llm_model_label(cheap)} → "
                f"expensive={llm_model_label(self.escalate_llm)} on non-str/empty threshold"
            )

        threshold, thought = self._stream_once(
            llm=active,
            input_data=input_data,
            steady_state_draft=steady_state_draft,
            inspection=inspection,
            agent_logger=agent_logger,
            retry_context=retry_context,
        )
        ok, detail = self._threshold_ok(threshold, thought)

        if self.escalate_llm is not None and not ok and not escalated:
            escalated = True
            self._record_cascade(
                {
                    "ts": time.time(),
                    "action": "escalate",
                    "attempt": 1,
                    "from_model": llm_model_label(cheap),
                    "to_model": llm_model_label(self.escalate_llm),
                    "model": llm_model_label(self.escalate_llm),
                    "escalated": True,
                    "threshold_ok": False,
                    "detail": detail,
                    "steady_state": steady_state_draft.get("name"),
                },
                work_dir,
                agent_logger=agent_logger,
            )
            self.message_logger.write(
                f"Cascade escalate threshold_definition → "
                f"{llm_model_label(self.escalate_llm)} ({detail})"
            )
            active = self.escalate_llm
            threshold, thought = self._stream_once(
                llm=active,
                input_data=input_data,
                steady_state_draft=steady_state_draft,
                inspection=inspection,
                agent_logger=agent_logger,
                retry_context=retry_context,
            )
            ok, detail = self._threshold_ok(threshold, thought)

        if self.escalate_llm is not None:
            self._record_cascade(
                {
                    "ts": time.time(),
                    "action": "cheap_ok" if not escalated else ("expensive_ok" if ok else "expensive_fail"),
                    "attempt": 2 if escalated else 1,
                    "model": llm_model_label(active),
                    "from_model": llm_model_label(cheap),
                    "to_model": llm_model_label(self.escalate_llm) if escalated else None,
                    "escalated": escalated,
                    "threshold_ok": ok,
                    "detail": detail,
                    "steady_state": steady_state_draft.get("name"),
                },
                work_dir,
                agent_logger=agent_logger,
            )

        # Coerce for SteadyState(Dict[str, str]) when still invalid after cascade.
        if not isinstance(threshold, str):
            threshold = "" if threshold is None else str(threshold)
        if not isinstance(thought, str):
            thought = "" if thought is None else str(thought)
        return {"threshold": threshold, "reason": thought}
