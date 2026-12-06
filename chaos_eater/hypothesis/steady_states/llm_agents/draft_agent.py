from typing import Any, Dict, List, Optional, Tuple

from ....preprocessing.preprocessor import ProcessedData
from ....utils.wrappers import LLM, BaseModel, Field
from ....utils.llms import build_json_agent, AgentLogger, llm_model_label
from ....utils.functions import MessageLogger
from ...cascade_util import nonempty_str, record_hypothesis_cascade


#---------
# prompts
#---------
SYS_DRAFT_STEADY_STATE = """\
You are a helpful AI assistant for Chaos Engineering.
Given K8s manifests for a system and user's instructions, you will define the system's steady states (i.e., normal behaviors) that are related to potential issues of the system.
Always keep the following rules:
- Define steady states one by one, starting with the steady state related to the K8s resource that is easiest to encounter issues when certain failures occur.
- Prioritize adding a steady state related to the issue that is easiest to occur to verify through Chaos Engineering whether it's truly a problem later.
- An added steady state must be a measurable output, such as the number of pods, throughput, error rates, latency percentiles, etc.
- An added steady state must be specific to a SINGLE K8s resource (i.e., manifest) having potential issues for resilency and redundancy.
- An added steady state must be different from the already defined ones.
- {format_instructions}"""

USER_DRAFT_STEADY_STATE = """\
# Here is the overview of my system:
{user_input}

# Please follow the instructions below regarding Chaos Engineering:
{ce_instructions}

# Steady states already defined are as follows:
{predefined_steady_states}

# The plan for defining the next state is as follows:
{prev_check_thought}

Now, define a steady state that are different from the already defined steady states."""

#--------------------
# json output format
#--------------------
class SteadyStateDraft(BaseModel):
    thought: str = Field(description="Describe your thought process of determing the steady state of a SINGLE K8s resource (i.e., manifest) that is easiest to encounter the issues. Describe also the details of the steady state itself.")
    manifest: str = Field(description="The targeted K8s-manifest name. Specify a SINGLE manifest.")
    name: str = Field(description="Steady state name including the target K8s resource (manifest) name. Please write it using a-z, A-Z, and 0-9.")


#------------------
# agent definition
#------------------
class SteadyStateDraftAgent:
    def __init__(
        self,
        llm: LLM,
        message_logger: MessageLogger,
        escalate_llm: Optional[LLM] = None,
        cheap_llm: Optional[LLM] = None,
    ) -> None:
        self.llm = llm
        self.cheap_llm = cheap_llm
        self.escalate_llm = escalate_llm
        self.message_logger = message_logger
        self.cascade_events: List[Dict[str, Any]] = []
        # Store base messages instead of building agent (for retry support)
        self.base_messages: List[Tuple[str, str]] = [
            ("system", SYS_DRAFT_STEADY_STATE),
            ("human", USER_DRAFT_STEADY_STATE)
        ]

    @staticmethod
    def _draft_ok(draft: Any) -> Tuple[bool, str]:
        if not isinstance(draft, dict):
            return False, "draft is not an object"
        if not nonempty_str(draft.get("name")):
            return False, "empty steady-state name"
        if not nonempty_str(draft.get("thought")):
            return False, "empty steady-state thought"
        if not nonempty_str(draft.get("manifest")):
            return False, "empty manifest"
        return True, "draft usable"

    def _escape_braces(self, text: str) -> str:
        """Escape curly braces for LangChain template."""
        return text.replace("{", "{{").replace("}", "}}")

    def _build_messages(self, retry_context: Optional[dict] = None) -> List[Tuple[str, str]]:
        """Build message list, including retry history if present."""
        messages = self.base_messages.copy()

        if retry_context and retry_context.get("history"):
            for i, entry in enumerate(retry_context["history"], 1):
                # Only add AI message if output exists (skip for null output from cancel)
                if entry.get("output"):
                    escaped_output = self._escape_braces(str(entry["output"]))
                    messages.append(("ai", escaped_output))
                if entry.get("feedback"):
                    escaped_feedback = self._escape_braces(entry['feedback'])
                    messages.append(("human", f"Feedback #{i}: {escaped_feedback}"))
            messages.append(("human", "Please revise the output based on all the feedback above."))

        return messages

    def _stream_draft(
        self,
        llm: LLM,
        input_data: ProcessedData,
        predefined_steady_states: list,
        prev_check_thought: str,
        agent_logger: Optional[AgentLogger],
        retry_context: Optional[dict],
    ) -> Dict[str, str]:
        cb = agent_logger and agent_logger.get_callback(
            phase="hypothesis",
            agent_name="steady_state_draft",
            llm=llm,
        )
        messages = self._build_messages(retry_context)
        agent = build_json_agent(
            llm=llm,
            chat_messages=messages,
            pydantic_object=SteadyStateDraft,
            is_async=False,
        )
        steady_state: Dict[str, str] = {}
        text = ""
        for steady_state in agent.stream({
            "user_input": input_data.to_k8s_overview_str(),
            "ce_instructions": input_data.ce_instructions,
            "predefined_steady_states": predefined_steady_states.to_str(),
            "prev_check_thought": prev_check_thought},
            {"callbacks": [cb]} if cb else {}
        ):
            text = ""
            if (name := steady_state.get("name")) is not None:
                text += f"#### Steady state #{predefined_steady_states.count+1}: {name}\n"
            if (thought := steady_state.get("thought")) is not None:
                text += thought
            self.message_logger.stream(text)
        self.message_logger.stream(text, final=True)
        return steady_state

    def draft_steady_state(
        self,
        input_data: ProcessedData,
        predefined_steady_states: list,
        prev_check_thought: str,
        agent_logger: Optional[AgentLogger] = None,
        retry_context: Optional[dict] = None,
        work_dir: Optional[str] = None,
    ) -> Dict[str, str]:
        cheap = self.cheap_llm or self.llm
        active = cheap if self.escalate_llm is not None else self.llm
        steady_state = self._stream_draft(
            active, input_data, predefined_steady_states, prev_check_thought,
            agent_logger, retry_context,
        )
        ok, detail = self._draft_ok(steady_state)
        escalated = False
        if self.escalate_llm is not None and not ok:
            escalated = True
            record_hypothesis_cascade(
                self.cascade_events,
                {
                    "action": "escalate",
                    "from_model": llm_model_label(cheap),
                    "to_model": llm_model_label(self.escalate_llm),
                    "model": llm_model_label(self.escalate_llm),
                    "escalated": True,
                    "detail": detail,
                },
                agent="steady_state_draft",
                criterion="nonempty_draft",
                work_dir=work_dir,
                summary_name="cascade_summary_steady_state_draft.json",
                cheap_llm=cheap,
                expensive_llm=self.escalate_llm,
                agent_logger=agent_logger,
            )
            active = self.escalate_llm
            steady_state = self._stream_draft(
                active, input_data, predefined_steady_states, prev_check_thought,
                agent_logger, retry_context,
            )
            ok, detail = self._draft_ok(steady_state)
        if self.escalate_llm is not None:
            record_hypothesis_cascade(
                self.cascade_events,
                {
                    "action": "cheap_ok" if not escalated else ("expensive_ok" if ok else "expensive_fail"),
                    "model": llm_model_label(active),
                    "from_model": llm_model_label(cheap),
                    "to_model": llm_model_label(self.escalate_llm) if escalated else None,
                    "escalated": escalated,
                    "detail": detail,
                },
                agent="steady_state_draft",
                criterion="nonempty_draft",
                work_dir=work_dir,
                summary_name="cascade_summary_steady_state_draft.json",
                cheap_llm=cheap,
                expensive_llm=self.escalate_llm,
                agent_logger=agent_logger,
            )
        return steady_state