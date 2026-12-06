import os
from typing import Any, Callable, Dict, List, Optional

from .llm_agents.reconfiguration_agent import ReconfigurationAgent, ReconfigurationResult
from .code_repairs import (
    REPLACED_OFFICIAL_AGENTS as REPAIR_REPLACED_AGENTS,
    build_reconfiguration_from_fixtures,
    resolve_repair_fixtures,
)
from ..analysis.analyzer import Analysis
from ..ce_tools.ce_tool_base import CEToolBase
from ..experiment.experimenter import ChaosExperiment, ChaosExperimentResult
from ..hypothesis.hypothesizer import Hypothesis
from ..preprocessing.preprocessor import ProcessedData
from ..utils.wrappers import LLM
from ..utils.llms import AgentLogger, LLMLog, TokenUsage
from ..utils.functions import save_json, MessageLogger
from ..utils.schemas import File


class Improver:
    def __init__(
        self,
        llm: LLM,
        ce_tool: CEToolBase,
        message_logger: MessageLogger,
        work_dir: str = "sandbox",
        improvement_cascade: Optional[Dict[str, LLM]] = None,
    ) -> None:
        # llm
        self.llm = llm
        self.ce_tool = ce_tool
        self.message_logger = message_logger
        self.work_dir = work_dir
        # modify k8s yaml (+ optional research cascade)
        cascade = improvement_cascade or {}
        self.agent = ReconfigurationAgent(
            llm,
            message_logger,
            cheap_llm=cascade.get("cheap"),
            escalate_llm=cascade.get("expensive"),
        )

    def reconfigure(
        self,
        input_data: ProcessedData,
        hypothesis: Hypothesis,
        experiment: ChaosExperiment,
        k8s_yamls_history: List[List[File]],
        mod_dir_history: List[str],
        result_history: List[ChaosExperimentResult],
        analysis_history: List[Analysis],
        reconfig_history: List[ReconfigurationResult],
        kube_context: str,
        work_dir: str,
        max_retries: int = 3,
        agent_logger: Optional[AgentLogger] = None,
        on_agent_start: Optional[Callable[[str], None]] = None,
        on_agent_end: Optional[Callable[[str, Any], Any]] = None,
        repair_backend: str = "llm",
        repair_fixtures: Optional[List[str]] = None,
        project_path: Optional[str] = None,
    ) -> ReconfigurationResult:
        improvement_dir = f"{work_dir}/improvement"
        os.makedirs(improvement_dir, exist_ok=True)

        # Compute iteration index for agent naming
        iteration = len(reconfig_history)
        repair_backend = (repair_backend or "llm").lower()
        agent_name = "code_repair" if repair_backend == "code" else f"improvement_{iteration}"

        # Notify agent start
        if on_agent_start:
            on_agent_start(agent_name)

        if repair_backend == "code":
            fixture_rels = resolve_repair_fixtures(project_path, repair_fixtures)
            mod_k8s_yamls = build_reconfiguration_from_fixtures(
                work_dir=improvement_dir,
                input_data=input_data,
                fixture_rels=fixture_rels,
                reconfig_history=reconfig_history,
            )
            if agent_logger is not None:
                agent_logger.add_log(
                    "improvement",
                    LLMLog(
                        agent_name="code_repair",
                        token_usage=TokenUsage(
                            input_tokens=0, output_tokens=0, total_tokens=0
                        ),
                        message_history=[
                            (
                                f"slots.repair=code fixtures={fixture_rels}; "
                                f"replaces={REPAIR_REPLACED_AGENTS}"
                            )
                        ],
                    ),
                )
        else:
            mod_k8s_yamls = self.agent.reconfigure(
                input_data=input_data,
                hypothesis=hypothesis,
                experiment=experiment,
                k8s_yamls_history=k8s_yamls_history,
                mod_dir_history=mod_dir_history,
                result_history=result_history,
                analysis_history=analysis_history,
                reconfig_history=reconfig_history,
                kube_context=kube_context,
                work_dir=improvement_dir,
                max_retries=max_retries,
                agent_logger=agent_logger
            )

        reconfig_result = ReconfigurationResult(mod_k8s_yamls=mod_k8s_yamls)
        save_json(f"{improvement_dir}/improvment{iteration}.json", reconfig_result.dict())

        # Notify agent end
        if on_agent_end:
            on_agent_end(agent_name, reconfig_result)

        return reconfig_result
