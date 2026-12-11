import os
from typing import Optional, Callable, Any, List, Dict

from .steady_states.steady_state_definer import SteadyStateDefiner, SteadyStates
from .steady_states.code_steady_states import (
    REPLACED_OFFICIAL_AGENTS as VERIFY_REPLACED_AGENTS,
    build_steady_states_from_fixtures,
    resolve_verify_fixtures,
)
from .faults.fault_definer import FaultDefiner, FaultScenario
from .faults.code_faults import (
    REPLACED_OFFICIAL_AGENTS as INJECT_REPLACED_AGENTS,
    build_fault_scenario_from_fixtures,
    resolve_inject_fixtures,
)
from ..utils.wrappers import LLM, BaseModel
from ..utils.functions import save_json, MessageLogger
from ..utils.llms import AgentLogger, LLMLog, TokenUsage
from ..utils.agent_runner import AgentRunner, AgentStep
from ..ce_tools.ce_tool_base import CEToolBase
from ..preprocessing.preprocessor import ProcessedData


HYPOTHESIS_OVERVIEW_TEMPLATE = """\
The hypothesis is "The steady states of the sytem are maintained even when the fault scenario occurs (i.e., when the faults are injected)".
The steady states here are as follows:
{steady_state_overview}

The fault scenario here is as follows:
{fault_scenario_overview}"""


class Hypothesis(BaseModel):
    steady_states: SteadyStates
    fault: FaultScenario

    def to_str(self) -> str:
        return HYPOTHESIS_OVERVIEW_TEMPLATE.format(
            steady_state_overview=self.steady_states.to_str(),
            fault_scenario_overview=self.fault.to_str()
        )


class Hypothesizer:
    def __init__(
        self,
        llm: LLM,
        ce_tool: CEToolBase,
        message_logger: MessageLogger,
        test_dir: str = "sandbox/unit_test",
        namespace: str = "chaos-eater",
        max_mod_loop: int = 3,
        fault_refiner_cascade: Optional[Dict[str, LLM]] = None,
        threshold_cascade: Optional[Dict[str, LLM]] = None,
        unittest_cascade: Optional[Dict[str, LLM]] = None,
        unittest_agent_llm: Optional[LLM] = None,
        draft_cascade: Optional[Dict[str, LLM]] = None,
        inspection_cascade: Optional[Dict[str, LLM]] = None,
        completion_cascade: Optional[Dict[str, LLM]] = None,
        fault_scenario_cascade: Optional[Dict[str, LLM]] = None,
    ) -> None:
        self.llm = llm
        self.ce_tool = ce_tool
        self.message_logger = message_logger
        # params
        self.test_dir = test_dir
        self.namespace = namespace
        self.max_mod_loop = max_mod_loop
        # agents
        self.steady_state_definer = SteadyStateDefiner(
            llm=llm,
            message_logger=message_logger,
            test_dir=test_dir,
            namespace=namespace,
            max_mod_loop=max_mod_loop,
            threshold_cascade=threshold_cascade,
            unittest_cascade=unittest_cascade,
            unittest_llm=unittest_agent_llm,
            draft_cascade=draft_cascade,
            inspection_cascade=inspection_cascade,
            completion_cascade=completion_cascade,
        )
        # Research: optional fault_refiner-only cascade {cheap, expensive}.
        cascade = fault_refiner_cascade or {}
        self.fault_definer = FaultDefiner(
            llm=llm,
            ce_tool=ce_tool,
            message_logger=message_logger,
            test_dir=test_dir,
            namespace=namespace,
            refiner_llm=cascade.get("cheap"),
            refiner_escalate_llm=cascade.get("expensive"),
            scenario_cascade=fault_scenario_cascade,
        )

    def hypothesize(
        self,
        data: ProcessedData,
        kube_context: str,
        work_dir: str,
        max_num_steady_states: int = 2,
        max_retries: int = 3,
        agent_logger: Optional[AgentLogger] = None,
        resume_from_agent: Optional[str] = None,
        on_agent_start: Optional[Callable[[str], None]] = None,
        on_agent_end: Optional[Callable[[str, Any], None]] = None,
        initial_retry_context: Optional[dict] = None,
        verify_backend: str = "llm",
        verify_fixtures: Optional[List[str]] = None,
        inject_backend: str = "llm",
        inject_fixtures: Optional[List[str]] = None,
        project_path: Optional[str] = None,
    ) -> Hypothesis:
        #----------------
        # initialization
        #----------------
        hypothesis_dir = f"{work_dir}/hypothesis"
        checkpoint_dir = f"{work_dir}/checkpoints"
        os.makedirs(hypothesis_dir, exist_ok=True)
        verify_backend = (verify_backend or "llm").lower()
        inject_backend = (inject_backend or "llm").lower()

        # Parse resume_from_agent to determine which sub-agent to resume from
        runner_resume_agent = None
        ss_resume_agent = None
        fault_resume_agent = None

        if resume_from_agent:
            # Check if it's a steady_state_definer internal agent
            ss_agents = ["draft_agent", "inspection_agent", "threshold_agent", "unittest_agent", "completion_check_agent"]
            fault_agents = ["fault_scenario_agent", "fault_refiner"]

            if verify_backend == "code" and (
                any(resume_from_agent.startswith(prefix) for prefix in ss_agents)
                or resume_from_agent in ("steady_state_definer", "code_verify")
            ):
                # code path has no LLM sub-agents; resume at code_verify step
                runner_resume_agent = "code_verify"
            elif inject_backend == "code" and (
                any(resume_from_agent.startswith(prefix) for prefix in fault_agents)
                or resume_from_agent in ("fault_definer", "code_inject")
            ):
                runner_resume_agent = "code_inject"
            elif any(resume_from_agent.startswith(prefix) for prefix in ss_agents):
                runner_resume_agent = "steady_state_definer"
                ss_resume_agent = resume_from_agent
            elif any(resume_from_agent.startswith(prefix) for prefix in fault_agents):
                runner_resume_agent = "fault_definer"
                fault_resume_agent = resume_from_agent
            else:
                # It's a top-level agent name
                runner_resume_agent = resume_from_agent

        #-----------------------------------------
        # Run agents using AgentRunner
        #-----------------------------------------
        runner = AgentRunner(
            phase="hypothesis",
            checkpoint_dir=checkpoint_dir,
            on_agent_start=on_agent_start,
            on_agent_end=on_agent_end,
        )

        # Step 1: Define steady states (LLM or code slot)
        if verify_backend == "code":
            runner.add_step(AgentStep(
                name="code_verify",
                run_fn=lambda: self._run_code_verify(
                    hypothesis_dir=hypothesis_dir,
                    project_path=project_path,
                    verify_fixtures=verify_fixtures,
                    agent_logger=agent_logger,
                ),
                output_key="steady_states",
            ))
        else:
            runner.add_step(AgentStep(
                name="steady_state_definer",
                run_fn=lambda: self._run_steady_state_definer(
                    data, kube_context, hypothesis_dir, checkpoint_dir,
                    max_num_steady_states, max_retries, agent_logger,
                    ss_resume_agent, on_agent_start, on_agent_end
                ),
                output_key="steady_states",
            ))

        # Step 2: Define faults (LLM or code slot)
        if inject_backend == "code":
            runner.add_step(AgentStep(
                name="code_inject",
                run_fn=lambda steady_states: self._run_code_inject(
                    hypothesis_dir=hypothesis_dir,
                    project_path=project_path,
                    inject_fixtures=inject_fixtures,
                    agent_logger=agent_logger,
                ),
                output_key="fault",
                depends_on=["steady_states"],
            ))
        else:
            runner.add_step(AgentStep(
                name="fault_definer",
                run_fn=lambda steady_states: self._run_fault_definer(
                    data, steady_states, hypothesis_dir, checkpoint_dir, max_retries, agent_logger,
                    fault_resume_agent, on_agent_start, on_agent_end
                ),
                output_key="fault",
                depends_on=["steady_states"],
            ))

        # Run all agents (with resume support)
        results = runner.run(
            resume_from_agent=runner_resume_agent,
            initial_retry_context=initial_retry_context,
        )

        #-------------------
        # make a hypothesis
        #-------------------
        hypothesis = Hypothesis(
            steady_states=results["steady_states"],
            fault=results["fault"]
        )
        save_json(f"{hypothesis_dir}/hypothesis.json", hypothesis.dict())
        return hypothesis

    def _run_code_verify(
        self,
        hypothesis_dir: str,
        project_path: Optional[str],
        verify_fixtures: Optional[List[str]],
        agent_logger: Optional[AgentLogger],
    ) -> SteadyStates:
        """Research slot verify=code: build SteadyStates from fixtures (0 LLM tokens)."""
        fixture_rels = resolve_verify_fixtures(project_path, verify_fixtures)
        steady_states = build_steady_states_from_fixtures(
            work_dir=hypothesis_dir,
            fixture_rels=fixture_rels,
        )
        save_json(f"{hypothesis_dir}/steady_states.json", steady_states.dict())
        if agent_logger is not None:
            agent_logger.add_log(
                "hypothesis",
                LLMLog(
                    agent_name="code_verify",
                    token_usage=TokenUsage(
                        input_tokens=0, output_tokens=0, total_tokens=0
                    ),
                    message_history=[
                        (
                            f"slots.verify=code fixtures={fixture_rels}; "
                            f"replaces={VERIFY_REPLACED_AGENTS}"
                        )
                    ],
                ),
            )
        return steady_states

    def _run_code_inject(
        self,
        hypothesis_dir: str,
        project_path: Optional[str],
        inject_fixtures: Optional[List[str]],
        agent_logger: Optional[AgentLogger],
    ) -> FaultScenario:
        """Research slot inject=code: build FaultScenario from fixtures (0 LLM tokens)."""
        fixture_rels = resolve_inject_fixtures(project_path, inject_fixtures)
        fault_dir = f"{hypothesis_dir}/faults"
        fault = build_fault_scenario_from_fixtures(
            work_dir=fault_dir,
            fixture_rels=fixture_rels,
        )
        save_json(f"{hypothesis_dir}/faults.json", fault.dict())
        if agent_logger is not None:
            agent_logger.add_log(
                "hypothesis",
                LLMLog(
                    agent_name="code_inject",
                    token_usage=TokenUsage(
                        input_tokens=0, output_tokens=0, total_tokens=0
                    ),
                    message_history=[
                        (
                            f"slots.inject=code fixtures={fixture_rels}; "
                            f"replaces={INJECT_REPLACED_AGENTS}"
                        )
                    ],
                ),
            )
        return fault

    def _run_steady_state_definer(
        self,
        data: ProcessedData,
        kube_context: str,
        hypothesis_dir: str,
        checkpoint_dir: str,
        max_num_steady_states: int,
        max_retries: int,
        agent_logger: Optional[AgentLogger],
        resume_from_agent: Optional[str] = None,
        on_agent_start: Optional[Callable[[str], None]] = None,
        on_agent_end: Optional[Callable[[str, Any], None]] = None,
    ) -> SteadyStates:
        """Run steady state definer agent."""
        steady_states = self.steady_state_definer.define_steady_states(
            input_data=data,
            kube_context=kube_context,
            work_dir=hypothesis_dir,
            checkpoint_dir=checkpoint_dir,
            max_num_steady_states=max_num_steady_states,
            max_retries=max_retries,
            agent_logger=agent_logger,
            resume_from_agent=resume_from_agent,
            on_agent_start=on_agent_start,
            on_agent_end=on_agent_end,
        )
        save_json(f"{hypothesis_dir}/steady_states.json", steady_states.dict())
        return steady_states

    def _run_fault_definer(
        self,
        data: ProcessedData,
        steady_states: SteadyStates,
        hypothesis_dir: str,
        checkpoint_dir: str,
        max_retries: int,
        agent_logger: Optional[AgentLogger],
        resume_from_agent: Optional[str] = None,
        on_agent_start: Optional[Callable[[str], None]] = None,
        on_agent_end: Optional[Callable[[str, Any], None]] = None,
    ) -> FaultScenario:
        """Run fault definer agent."""
        # If steady_states is a dict (from checkpoint), reconstruct it
        if isinstance(steady_states, dict):
            steady_states = SteadyStates(**steady_states)
        fault = self.fault_definer.define_faults(
            data=data,
            steady_states=steady_states,
            work_dir=hypothesis_dir,
            checkpoint_dir=checkpoint_dir,
            max_retries=max_retries,
            agent_logger=agent_logger,
            resume_from_agent=resume_from_agent,
            on_agent_start=on_agent_start,
            on_agent_end=on_agent_end,
        )
        save_json(f"{hypothesis_dir}/faults.json", fault.dict())
        return fault