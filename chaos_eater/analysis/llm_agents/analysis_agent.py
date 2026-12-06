import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ...preprocessing.preprocessor import ProcessedData
from ...hypothesis.hypothesizer import Hypothesis
from ...experiment.experimenter import ChaosExperiment, ChaosExperimentResult
from ...utils.wrappers import LLM, LLMBaseModel, LLMField
from ...utils.llms import build_json_agent, AgentLogger, llm_model_label
from ...utils.functions import dict_to_str, MessageLogger


SYS_ANALYZE_RESULT = """\
You are a helpful AI assistant for Chaos Engineering.
Given K8s manifests for a network system, its hypothesis, the overview of a Chaos-Engineeering experiment, and the experimental results, you will analyze the experimental results.
Always keep the following rules:
- Analyze step by step why the test(s) failed, based on the system configuraions (manifests) and the flow of the experiment.
- Specify the cause while mentioning the corresponding system configurations and the corresponding phenamena in the Chaos-Engineering experiment.
- The anaysis report here will be used for reconfiguring the system later to avoid the failures and improve resiliency. Therefore, make carefully the report rich in insights so that it will be helpful at that time.
- When providing insights and reconfiguration recommendations, limit them to areas related to the failed test.
- If a Pod was deleted / not found during fault injection (e.g. PodChaos pod-kill), do NOT treat restartPolicy alone as a sufficient fix. Prefer workload controllers such as Deployment (with replicas) that recreate Pods after deletion.
- {format_instructions}"""

USER_ANALYZE_RESULT = """\
# Here is the overview of my system:
{system_overview}

# Here is the hypothesis for my system:
{hypothesis_overview}

# Here is the overview of my Chaos-Engineering experiment to verify the hypothesis:
{experiment_plan_summary}

# The experiment's results are as follows:
{experiment_result}

Now, please analyze the results and provide an analysis report rich in insights."""

USER_REANALYZE_RESULT = """\
# Here is the overview of my system:
{system_overview}

# Here is the hypothesis for my system:
{hypothesis_overview}

# Here is the overview of my Chaos-Engineering experiment to verify the hypothesis:
{experiment_plan_summary}

# The update history for the above K8s manifests is the following:
{reconfig_history}

# The experiment's results in the latest K8s manifests are as follows:
{experiment_result}

Now, please analyze the results and provide an analysis report rich in insights."""


class AnalysisReport(LLMBaseModel):
    report: str = LLMField(description="Analysis of the experiment result.")


class AnalysisAgent:
    def __init__(
        self,
        llm: LLM,
        message_logger: MessageLogger,
        escalate_llm: Optional[LLM] = None,
        cheap_llm: Optional[LLM] = None,
    ) -> None:
        # Cascade: cheap_llm (or llm) first → escalate_llm when report is
        # empty or misses Deployment-level advice under pod-deletion failures.
        self.llm = llm
        self.cheap_llm = cheap_llm
        self.escalate_llm = escalate_llm
        self.message_logger = message_logger
        self.cascade_events: List[Dict[str, Any]] = []
        self.base_messages_initial: List[Tuple[str, str]] = [
            ("system", SYS_ANALYZE_RESULT),
            ("human", USER_ANALYZE_RESULT)
        ]

    def _escape_braces(self, text: str) -> str:
        """Escape curly braces for LangChain template."""
        return text.replace("{", "{{").replace("}", "}}")

    def _build_messages(self, is_reanalysis: bool, reconfig_history_str: str = "", retry_context: Optional[dict] = None) -> List[Tuple[str, str]]:
        """Build message list, including retry history if present."""
        if is_reanalysis:
            messages = [
                ("system", SYS_ANALYZE_RESULT),
                ("human", USER_REANALYZE_RESULT.replace("{reconfig_history}", reconfig_history_str))
            ]
        else:
            messages = self.base_messages_initial.copy()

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
    def _analysis_ok(report: Any, experiment_result_str: str) -> Tuple[bool, str]:
        if not isinstance(report, str) or not report.strip():
            return False, "empty/non-str report"
        er = (experiment_result_str or "").lower()
        pod_gone = any(
            x in er
            for x in (
                "not found",
                "404",
                "connection refused",
                'pods "',
                "pods '",
            )
        )
        if pod_gone:
            rl = report.lower()
            # Bare "replicas of the Pod" is not enough for pod-kill; need a
            # recreating controller (Deployment etc.).
            if "deployment" not in rl and "replicaset" not in rl:
                return False, (
                    "pod-deletion/unavailable failure but report lacks "
                    "Deployment/ReplicaSet guidance"
                )
        return True, "analysis report ok"

    def _record_cascade(
        self,
        event: Dict[str, Any],
        work_dir: Optional[str],
        agent_logger: Optional[AgentLogger] = None,
    ) -> None:
        event.setdefault("agent", "analysis")
        event.setdefault("phase", "analysis")
        event.setdefault("criterion", "analysis_deployment_for_pod_gone")
        if "reason" not in event:
            action = event.get("action")
            if action == "cheap_ok":
                event["reason"] = "cheap analysis accepted; no escalate"
            elif action == "expensive_ok":
                event["reason"] = "analysis accepted after escalate to expensive"
            elif action == "escalate":
                event["reason"] = "cheap analysis insufficient; escalate"
            else:
                event["reason"] = str(action)
        self.cascade_events.append(event)
        try:
            if not work_dir:
                return
            cycle_dir = Path(work_dir).resolve()
            if cycle_dir.name == "analysis":
                cycle_dir = cycle_dir.parent
            path = cycle_dir / "cascade_events.jsonl"
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
            cheap = self.cheap_llm or self.llm
            summary = {
                "agent": "analysis",
                "enabled": self.escalate_llm is not None,
                "cheap_model": llm_model_label(cheap),
                "expensive_model": llm_model_label(self.escalate_llm) if self.escalate_llm else None,
                "criterion": "analysis_deployment_for_pod_gone",
                "events": list(self.cascade_events),
                "escalate_count": sum(1 for e in self.cascade_events if e.get("action") == "escalate"),
                "cheap_ok_count": sum(1 for e in self.cascade_events if e.get("action") == "cheap_ok"),
                "expensive_ok_count": sum(
                    1 for e in self.cascade_events if e.get("action") == "expensive_ok"
                ),
            }
            (cycle_dir / "cascade_summary_analysis.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            if agent_logger is not None:
                agent_logger.add_cascade_judgment("analysis", event)
        except Exception:
            pass

    def _stream_once(
        self,
        *,
        llm: LLM,
        input_data: ProcessedData,
        hypothesis: Hypothesis,
        experiment: ChaosExperiment,
        reconfig_history,
        experiment_result: ChaosExperimentResult,
        agent_logger: Optional[AgentLogger],
        retry_context: Optional[dict],
    ) -> str:
        cb = agent_logger and agent_logger.get_callback(
            phase="analysis",
            agent_name=f"analysis_{len(reconfig_history)}",
            llm=llm,
        )

        history_str = ""
        if len(reconfig_history) > 0:
            for i, reconfig in enumerate(reconfig_history):
                history_str += f"Reconfiguration #{i}:\n{dict_to_str(reconfig.mod_k8s_yamls)}\n\n"

        messages = self._build_messages(
            is_reanalysis=(len(reconfig_history) > 0),
            reconfig_history_str=history_str,
            retry_context=retry_context,
        )
        agent = build_json_agent(
            llm=llm,
            chat_messages=messages,
            pydantic_object=AnalysisReport,
            is_async=False,
        )

        analysis = ""
        for token in agent.stream({
            "system_overview": input_data.to_k8s_overview_str(),
            "hypothesis_overview": hypothesis.to_str(),
            "experiment_plan_summary": experiment.plan["summary"],
            "experiment_result": experiment_result.to_str()},
            {"callbacks": [cb]} if cb else {}
        ):
            if (analysis_item := token.get("report")) is not None:
                analysis = analysis_item
                self.message_logger.stream(analysis)
        self.message_logger.stream(analysis, final=True)
        return analysis

    def analyze(
        self,
        input_data: ProcessedData,
        hypothesis: Hypothesis,
        experiment: ChaosExperiment,
        reconfig_history,
        experiment_result: ChaosExperimentResult,
        agent_logger: Optional[AgentLogger] = None,
        retry_context: Optional[dict] = None,
        work_dir: Optional[str] = None,
    ) -> str:  # NOTE: not Analysis, but str
        cheap = self.cheap_llm or self.llm
        active = cheap if self.escalate_llm is not None else self.llm
        escalated = False
        result_str = experiment_result.to_str()

        if self.escalate_llm is not None:
            self.message_logger.write(
                f"Research cascade on analysis: "
                f"cheap={llm_model_label(cheap)} → "
                f"expensive={llm_model_label(self.escalate_llm)} "
                f"when report misses Deployment guidance under pod-gone failures"
            )

        analysis = self._stream_once(
            llm=active,
            input_data=input_data,
            hypothesis=hypothesis,
            experiment=experiment,
            reconfig_history=reconfig_history,
            experiment_result=experiment_result,
            agent_logger=agent_logger,
            retry_context=retry_context,
        )
        ok, detail = self._analysis_ok(analysis, result_str)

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
                    "analysis_ok": False,
                    "detail": detail,
                    "mod_count": len(reconfig_history),
                },
                work_dir,
                agent_logger=agent_logger,
            )
            self.message_logger.write(
                f"Cascade escalate analysis → "
                f"{llm_model_label(self.escalate_llm)} ({detail})"
            )
            active = self.escalate_llm
            analysis = self._stream_once(
                llm=active,
                input_data=input_data,
                hypothesis=hypothesis,
                experiment=experiment,
                reconfig_history=reconfig_history,
                experiment_result=experiment_result,
                agent_logger=agent_logger,
                retry_context=retry_context,
            )
            ok, detail = self._analysis_ok(analysis, result_str)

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
                    "analysis_ok": ok,
                    "detail": detail,
                    "mod_count": len(reconfig_history),
                },
                work_dir,
                agent_logger=agent_logger,
            )

        if not isinstance(analysis, str):
            analysis = "" if analysis is None else str(analysis)
        return analysis
