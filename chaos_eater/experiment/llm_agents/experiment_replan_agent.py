import os
import copy
import json
import time
from pathlib import Path
from typing import List, Literal, Optional, Tuple, Dict, Any

from .experiment_plan_agent import ChaosExperimentPlan
from ...ce_tools.ce_tool_base import CEToolBase
from ...ce_tools.chaosmesh.faults.selectors import Selectors
from ...hypothesis.steady_states.llm_agents.utils import Inspection, run_pod
from ...utils.wrappers import LLM, LLMBaseModel, LLMField
from ...utils.llms import build_json_agent, AgentLogger, llm_model_label
from ...utils.functions import (
    file_list_to_str,
    dict_to_str,
    read_file,
    write_file,
    copy_file,
    get_file_extension,
    sanitize_filename,
    remove_curly_braces,
    MessageLogger,
)
from ...utils.schemas import File
from ...utils.constants import UNITTEST_BASE_PY_PATH


#---------------------------------------------
# prompts & output for adjusting fault scopes
#---------------------------------------------
SYS_ADJUST_SCOPE = """\
You are a helpful AI assistant for Chaos Engineering.
Given a previous K8s manifests, a Chaos-Engineering-experiment plan for it, and the current K8s manifests, you will determine whether we need to adujst the scope of fault injections for the current K8s manifests.
Always keep the following rules:
- Cosider how you must change or keep the scope (i.e., target) of the fault injecttion comparing the previous K8s manifests and the current K8s manifests.
- You only make minor adjustments related to resource changes, metadata change, etc, so NEVER make any scope changes that alter the original goal of the chaos experiment.
- {format_instructions}"""

USER_ADJUST_SCOPE = """\
# Here is the previous K8s manifests of my system:
{prev_k8s_yamls}

# Here is a planned Chaos Engineering:
{experiment_plan}

# Here is the current K8s menifests of my system:
{curr_k8s_yamls}

# Here is the scope of a fault injection for the previous manifests.
{curr_fault_injection}

Now, please adjust the scope of the fault injection for the current manifests. Note that you here focus on the 'selector' parameter (i.e., scope).
{format_instructions}"""

class NewScope(LLMBaseModel):
    thought: str = LLMField(description="Describe why you need to change/keep the scope of the fault injection for the current K8s manifests.")
    selector: Selectors = LLMField(description="Adjust the scope (target) of the fault injection comparing the differeneces between the current and previous manifests. ")


#-------------------------------------------
# prompts & output for adjusting unit tests
#-------------------------------------------
SYS_ADJUST_UNITTEST = """\
You are a helpful AI assistant for Chaos Engineering.
Given the previous K8s manifests, a previous unit test to verify whether the steady state satisfies the threshold, and the reconfigured K8s manifests, you will determine whether the unit test requires adjustment to account for the changes in the reconfigured manifests, and adjust it as necessary.
Always keep the following rules:
- First, consider which K8s manifest resource is the target of the unit test. If there are changes to that manifest, update the unit test as necessary. If there are no changes, the unit test should not require modification.
- You may only make minor adjustments to K8s API, HTTP, or DNS request to account for changes in resource types, parameter seetings, metadata, etc.
- The reconfiguration was made so that the system satisfy the threshold value in the previous unit test, so the threshold value or other parameters must remain unchanged in the new unit test. For example, suppose the number of replicas was reconfigured from 1 to 3 in order to maintain a steady state with more than 1 active pod at all times. In such cases, changing the threshold value from 1 to 3 would alter the intent of this steady state, so the threshold value must remain unchanged (i.e., more than 1 active pod)."
- If redundancy has been newly added, the unit test should verify whether the steady state is maintained by the entire redundancy.
- If the unit test's content needs no changes and only function or variable names need to be changed, leave them as they are to save output costs.
- {format_instructions}"""

USER_ADJUST_UNITTEST = """\
# Here is the previous K8s manifests of my system:
{prev_k8s_yamls}

# Here is the reconfigured K8s manifests of my system:
{curr_k8s_yamls}

# Here is the unit test for the previous manifests.
{prev_unittest}

Now, please determine whether the unit test requires adjustment to account for the changes in the reconfigured manifests, and adjust it as necessary."""

USER_READJUST_UNITTEST = """\
Your current unittest cause errors when coducted.
The error message is as follows:
{error_message}

This unit test should be succeeded.
Please analyze the reason why the errors occur, then fix the errors.
Always keep the following rules:
- NEVER repeat the same fixes that have been made in the past.
- Fix only the parts related to the errors without changing the original intent.
- {format_instructions}"""

class AdjustedUnittest(LLMBaseModel):
    thought: str = LLMField(description="Describe your thought process for determining whether the unit test requires adjustment to account for the changes in the reconfigured manifests: First, consider which K8s manifest resource is the target of the unit test. If there are changes to that manifest, update the unit test as necessary. If there are no changes, the unit test should not require modification. If the unit test needs updating, describe also how you modify the inspection method according to the differences between the previous and reconfigured manifests. If the modification is not required, describe the reason.")
    code: Optional[str] = LLMField(description="If the unit test needs updating, write a new unit test code with the inspection method modified. Write only the content of the code without enclosing it in a code block. If not, this field is not required.")


#------------------
# agent definition
#------------------
class ExperimentRePlanAgent:
    def __init__(
        self,
        llm: LLM,
        ce_tool: CEToolBase,
        message_logger: MessageLogger,
        test_dir: str = "sandbox/unit_test",
        namespace: str = "chaos-eater",
        escalate_llm: Optional[LLM] = None,
        scope_cheap_llm: Optional[LLM] = None,
    ) -> None:
        # Phase llm for unittest / default replan. Cascade is scrope_adjustment-only:
        # scope_cheap_llm first → escalate_llm on invalid selector.
        self.llm = llm
        self.escalate_llm = escalate_llm
        self.scope_cheap_llm = scope_cheap_llm
        self.ce_tool = ce_tool
        self.message_logger = message_logger
        self.test_dir = test_dir
        self.namespace = namespace
        self.cascade_events: List[Dict[str, Any]] = []
        # Store base messages for retry support
        self.base_messages_scope: List[Tuple[str, str]] = [
            ("system", SYS_ADJUST_SCOPE),
            ("human", USER_ADJUST_SCOPE)
        ]
        self.base_messages_unittest: List[Tuple[str, str]] = [
            ("system", SYS_ADJUST_UNITTEST),
            ("human", USER_ADJUST_UNITTEST)
        ]

    def _record_scope_cascade(
        self,
        event: Dict[str, Any],
        work_dir: str,
        agent_logger: Optional[AgentLogger] = None,
    ) -> None:
        event.setdefault("agent", "scrope_adjustment")
        event.setdefault("phase", "experiment_replan")
        event.setdefault("criterion", "selector_nonempty_valid")
        if "reason" not in event:
            action = event.get("action")
            if action == "cheap_ok":
                event["reason"] = "selector produced by cheap model passed validation; no escalate"
            elif action == "expensive_ok":
                event["reason"] = "selector accepted after escalate to expensive model"
            elif action == "escalate":
                event["reason"] = "cheap model selector invalid/empty; escalate to expensive"
            else:
                event["reason"] = str(action)
        self.cascade_events.append(event)
        try:
            cycle_dir = Path(work_dir).resolve()
            # work_dir is cycle root for replan_experiment
            path = cycle_dir / "cascade_events.jsonl"
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
            cheap = self.scope_cheap_llm or self.llm
            summary = {
                "agent": "scrope_adjustment",
                "enabled": self.escalate_llm is not None,
                "cheap_model": llm_model_label(cheap),
                "expensive_model": llm_model_label(self.escalate_llm) if self.escalate_llm else None,
                "criterion": "selector_nonempty_valid",
                "events": list(self.cascade_events),
                "escalate_count": sum(1 for e in self.cascade_events if e.get("action") == "escalate"),
                "cheap_ok_count": sum(1 for e in self.cascade_events if e.get("action") == "cheap_ok"),
                "expensive_ok_count": sum(
                    1 for e in self.cascade_events if e.get("action") == "expensive_ok"
                ),
            }
            (cycle_dir / "cascade_summary_scrope_adjustment.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            if agent_logger is not None:
                agent_logger.add_cascade_judgment("experiment_replan", event)
        except Exception:
            pass

    @staticmethod
    def _selector_ok(selector: Any) -> Tuple[bool, str]:
        if selector is None:
            return False, "selector is None"
        if isinstance(selector, str):
            s = selector.strip()
            if not s or s.lower() in {"none", "null"}:
                return False, "selector string empty/null"
            return True, "selector string non-empty"
        if isinstance(selector, dict):
            if len(selector) == 0:
                return False, "selector dict empty"
            return True, "selector dict non-empty"
        # Pydantic / object from JSON agent
        try:
            data = selector.dict() if hasattr(selector, "dict") else dict(selector)
            if not data:
                return False, "selector object empty"
            return True, "selector object non-empty"
        except Exception:
            return True, "selector present (opaque)"

    def _escape_braces(self, text: str) -> str:
        """Escape curly braces for LangChain template."""
        return text.replace("{", "{{").replace("}", "}}")

    def _build_messages(self, base_messages: List[Tuple[str, str]], retry_context: Optional[dict] = None) -> List[Tuple[str, str]]:
        """Build message list, including retry history if present."""
        messages = base_messages.copy()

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

    def _build_agents(self, retry_context: Optional[dict] = None):
        """Build all agents, optionally with retry context."""
        scope_messages = self._build_messages(self.base_messages_scope, retry_context)
        unittest_messages = self._build_messages(self.base_messages_unittest, retry_context)

        self.scope_agent = build_json_agent(
            llm=self.llm,
            chat_messages=scope_messages,
            pydantic_object=NewScope,
            is_async=False,
        )
        self.unittest_agent = build_json_agent(
            llm=self.llm,
            chat_messages=unittest_messages,
            pydantic_object=AdjustedUnittest,
            is_async=False,
        )

    def replan(
        self,
        prev_k8s_yamls: List[File],
        prev_experiment,
        curr_k8s_yamls: List[File],
        kube_context: str,
        work_dir: str,
        max_retries: int = 3,
        agent_logger: Optional[AgentLogger] = None,
        retry_context: Optional[dict] = None
    ) -> dict:
        #-----------------
        # initialization
        #-----------------
        self._build_agents(retry_context)
        new_experiment_plan = copy.deepcopy(prev_experiment.plan)

        #------------------------
        # replan the fault scope
        #------------------------
        self.message_logger.write("#### Adjusting the scopes of fault injections")
        if self.escalate_llm is not None:
            cheap = self.scope_cheap_llm or self.llm
            self.message_logger.write(
                f"Research cascade on scrope_adjustment: "
                f"cheap={llm_model_label(cheap)} → "
                f"expensive={llm_model_label(self.escalate_llm)} on invalid selector"
            )
        self.replan_scope(
            experiment=prev_experiment,
            experiment_plan=new_experiment_plan,
            prev_k8s_yamls=prev_k8s_yamls,
            curr_k8s_yamls=curr_k8s_yamls,
            agent_logger=agent_logger,
            work_dir=work_dir,
        )

        #----------------------
        # replan the unit test
        #----------------------
        self.message_logger.write("#### Adjusting the unit tests ")
        self.replan_unittests(
            experiemnt_plan=new_experiment_plan,
            prev_k8s_yamls=prev_k8s_yamls,
            curr_k8s_yamls=curr_k8s_yamls,
            kube_context=kube_context,
            work_dir=work_dir,
            max_retries=max_retries,
            agent_logger=agent_logger
        )

        return ChaosExperimentPlan(**new_experiment_plan)
    
    def _stream_scope_once(
        self,
        *,
        llm: LLM,
        experiment,
        fault_injection: dict,
        prev_k8s_yamls: List[File],
        curr_k8s_yamls: List[File],
        agent_logger: Optional[AgentLogger],
    ) -> Any:
        scope_messages = self._build_messages(self.base_messages_scope, None)
        scope_agent = build_json_agent(
            llm=llm,
            chat_messages=scope_messages,
            pydantic_object=NewScope,
            is_async=False,
        )
        cb = agent_logger and agent_logger.get_callback(
            phase="experiment_replan",
            agent_name="scrope_adjustment",
            llm=llm,
        )
        self.message_logger.write("Current fault injection settings:")
        self.message_logger.write(f"{self.get_fault_str(fault_injection)}")
        selector = None
        text = ""
        for response in scope_agent.stream({
            "prev_k8s_yamls": file_list_to_str(prev_k8s_yamls),
            "experiment_plan": experiment.to_str(),
            "curr_k8s_yamls": file_list_to_str(curr_k8s_yamls),
            "curr_fault_injection": self.get_fault_str(fault_injection)},
            {"callbacks": [cb]} if cb else {}
        ):
            text = ""
            if (thought := response.get("thought")) is not None:
                text += f"{thought}\n"
            if (sel := response.get("selector")) is not None:
                selector = sel
                text += "Next fault injection scope:\n"
                text += f"{selector}"
            self.message_logger.stream(text or "")
        self.message_logger.stream(text or "", final=True)
        return selector

    def replan_scope(
        self,
        experiment,
        experiment_plan: dict,
        prev_k8s_yamls: List[File],
        curr_k8s_yamls: List[File],
        agent_logger: Optional[AgentLogger] = None,
        work_dir: str = "sandbox",
    ) -> None:
        fault_injections = experiment_plan["fault_injection"]["fault_injection"]
        cheap_llm = self.scope_cheap_llm or self.llm
        for idx, fault_injection in enumerate(fault_injections):
            # Cascade on: start cheap. Cascade off: phase llm only.
            active_llm = cheap_llm if self.escalate_llm is not None else self.llm
            escalated = False
            selector = self._stream_scope_once(
                llm=active_llm,
                experiment=experiment,
                fault_injection=fault_injection,
                prev_k8s_yamls=prev_k8s_yamls,
                curr_k8s_yamls=curr_k8s_yamls,
                agent_logger=agent_logger,
            )
            ok, detail = self._selector_ok(selector)
            if self.escalate_llm is not None and not ok and not escalated:
                escalated = True
                self._record_scope_cascade(
                    {
                        "ts": time.time(),
                        "action": "escalate",
                        "fault_index": idx,
                        "fault_name": fault_injection.get("name"),
                        "attempt": 1,
                        "from_model": llm_model_label(cheap_llm),
                        "to_model": llm_model_label(self.escalate_llm),
                        "model": llm_model_label(self.escalate_llm),
                        "escalated": True,
                        "selector_ok": False,
                        "detail": detail,
                    },
                    work_dir,
                    agent_logger=agent_logger,
                )
                self.message_logger.write(
                    f"Cascade escalate scrope_adjustment fault#{idx} → "
                    f"{llm_model_label(self.escalate_llm)} ({detail})"
                )
                active_llm = self.escalate_llm
                selector = self._stream_scope_once(
                    llm=active_llm,
                    experiment=experiment,
                    fault_injection=fault_injection,
                    prev_k8s_yamls=prev_k8s_yamls,
                    curr_k8s_yamls=curr_k8s_yamls,
                    agent_logger=agent_logger,
                )
                ok, detail = self._selector_ok(selector)
            if self.escalate_llm is not None:
                self._record_scope_cascade(
                    {
                        "ts": time.time(),
                        "action": "cheap_ok" if not escalated else ("expensive_ok" if ok else "expensive_fail"),
                        "fault_index": idx,
                        "fault_name": fault_injection.get("name"),
                        "attempt": 2 if escalated else 1,
                        "model": llm_model_label(active_llm),
                        "from_model": llm_model_label(cheap_llm),
                        "to_model": llm_model_label(self.escalate_llm) if escalated else None,
                        "escalated": escalated,
                        "selector_ok": ok,
                        "detail": detail,
                    },
                    work_dir,
                    agent_logger=agent_logger,
                )
            # Keep prior behavior if still invalid: assign whatever we got (may be None).
            fault_injection["params"]["selector"] = selector

    def get_fault_str(self, fault_injection: dict) -> str:
        fault_overview = self.get_task_overview_str([fault_injection], "fault_injection")
        params = dict_to_str(fault_injection["params"])
        return fault_overview + "\nParameters\n" + params

    def get_task_overview_str(
        self,
        tasks: List[dict],
        task_name: Literal["unittest", "fault_injection"]
    ) -> str:
        header = "Verified Steady State" if task_name == "unittest" else "Injected Faults"
        tasks_str = ""
        for i, task in enumerate(tasks):
            if (name := task.get("name")) is not None:
                tasks_str += f"- {header} #{i}: `{name}`  \n"
            if (workflow_name := task.get("workflow_name")) is not None:
                tasks_str += f"- Workflow Name: `{workflow_name}`  \n"
            if (grace_period := task.get("grace_period")) is not None:
                tasks_str += f"- Grace Period: `{grace_period}`  \n"
            if (duration := task.get("duration")) is not None:
                tasks_str += f"- Duration: `{duration}`  \n"
        return tasks_str
    
    def replan_unittests(
        self,
        experiemnt_plan: dict,
        prev_k8s_yamls: List[File],
        curr_k8s_yamls: List[File],
        kube_context: str,
        work_dir: str,
        max_retries: int = 3, 
        agent_logger: Optional[AgentLogger] = None
    ) -> None:
        # copy the base class
        copy_file(UNITTEST_BASE_PY_PATH, f"{work_dir}/unittest_base.py")

        # gather unittests
        unittests = []
        for phase_name in ["pre_validation", "fault_injection", "post_validation"]:
            unittests.extend(experiemnt_plan[phase_name]["unit_tests"])

        # adjust each unit test
        adjusted_result = {}
        for unittest in unittests:
            unittest_code = read_file(unittest["file_path"])
            #---------------------
            # adjust the unittest
            #---------------------
            if unittest["name"] not in adjusted_result:
                #----------------
                # initialization
                #----------------
                output_history = []
                error_history = []
                fname_prefix = f'unittest_{sanitize_filename(unittest["name"])}'
                if get_file_extension(unittest["file_path"]) == ".py":
                    language = "python"
                    tool_type = "k8s"
                else:
                    language = "javascript"
                    tool_type = "k6"

                #-----------------------------------------------------
                # generate an adjusted unittest if needed (first try)
                #-----------------------------------------------------
                cb = agent_logger and agent_logger.get_callback(
                    phase="experiment_replan",
                    agent_name="unittest_adjustment_0"
                )
                self.message_logger.write("Adjusted unittest")
                for response in self.unittest_agent.stream({
                    "prev_k8s_yamls": file_list_to_str(prev_k8s_yamls),
                    "prev_unittest": unittest_code,
                    "curr_k8s_yamls": file_list_to_str(curr_k8s_yamls)},
                    {"callbacks": [cb]} if cb else {}
                ):
                    text = ""
                    if (thought := response.get("thought")) is not None:
                        text += f"{thought}\n"
                    if (code := response.get("code")) is not None:
                        text += f"```{language} {os.path.basename(unittest['file_path'])}\n{code}\n```"
                    self.message_logger.stream(text)
                self.message_logger.stream(text, final=True)

                #-----------------------
                # validate the unittest
                #-----------------------
                mod_count = 0
                while(1):
                    assert mod_count < max_retries, f"MAX_MOD_COUNTS_EXCEEDED: {max_retries}"

                    # save the new unit test
                    file_path = f"{work_dir}/{fname_prefix}_mod{mod_count}"
                    file_path += ".py" if tool_type == "k8s" else ".js"
                    if code is not None and len(code) > 0 and code != "None" and code != "none" and code != "null":
                        unittest_code = code
                        write_file(file_path, code)
                        inspection_ = Inspection(
                            tool_type=tool_type,
                            duration="5s",
                            script=File(
                                path=file_path,
                                content=code,
                                work_dir=work_dir,
                                fname=os.path.basename(file_path)
                            )
                        )
                        output_history.append(response)
                    else:
                        write_file(file_path, unittest_code)
                        inspection_ = Inspection(
                            tool_type=tool_type,
                            duration="5s",
                            script=File(
                                path=file_path,
                                content=unittest_code,
                                work_dir=work_dir,
                                fname=os.path.basename(file_path)
                            )
                        )
                        output_history.append(f"The unit test remains unchanged and is as follows:\n{unittest_code}")

                    # run the unit test and validate it
                    returncode, console_log = run_pod(
                        inspection=inspection_,
                        work_dir=work_dir,
                        kube_context=kube_context,
                        namespace="chaos-eater"
                    )
                    
                    # validation
                    if returncode == 0:
                        break
                    error_history.append(console_log)
                    print(console_log)

                    # rewrite the unit test
                    response = self.debug_unittest(
                        filename=unittest["file_path"],
                        language=language,
                        unittest_code=unittest_code,
                        prev_k8s_yamls=prev_k8s_yamls,
                        curr_k8s_yamls=curr_k8s_yamls,
                        output_history=output_history,
                        error_history=error_history,
                        agent_logger=agent_logger
                    )
                    code = response["code"]

                    # increment count
                    mod_count += 1
                unittest["file_path"] = file_path
                adjusted_result[unittest["name"]] = file_path
            else:
                unittest["file_path"] = adjusted_result[unittest["name"]]
    
    def debug_unittest(
        self,
        filename: str,
        language: Literal["python", "javascript"],
        unittest_code: str,
        prev_k8s_yamls: List[File],
        curr_k8s_yamls: List[File],
        output_history: List[dict | str],
        error_history: List[str],
        agent_logger: Optional[AgentLogger] = None
    ) -> dict:
        #----------------
        # initialization
        #----------------
        cb = agent_logger and agent_logger.get_callback(
            phase="experiment_replan",
            agent_name=f"unittest_adjustment_{len(output_history)}"
        )

        #------------------------------------------
        # update chat messages & build a new agent
        #------------------------------------------
        # update chat messages
        chat_messages=[("system", SYS_ADJUST_UNITTEST), ("human", USER_ADJUST_UNITTEST)]
        for output, error in zip(output_history, error_history):
            if isinstance(output, dict):
                chat_messages.append(("ai", dict_to_str(output)))
            else:
                chat_messages.append(("human", remove_curly_braces(output)))
            chat_messages.append(("human", USER_READJUST_UNITTEST.replace("{error_message}", error.replace('{', '{{').replace('}', '}}'))))
        # build a new agent
        debugging_agent = build_json_agent(
            llm=self.llm,
            chat_messages=chat_messages,
            pydantic_object=AdjustedUnittest,
            is_async=False,
        )

        #----------------------------------
        # debugging the adjusted unit test
        #----------------------------------
        self.message_logger.write("Debugging:")
        for response in debugging_agent.stream({
            "prev_k8s_yamls": file_list_to_str(prev_k8s_yamls),
            "prev_unittest": unittest_code,
            "curr_k8s_yamls": file_list_to_str(curr_k8s_yamls)},
            {"callbacks": [cb]} if cb else {}
        ):
            text = ""
            if (thought := response.get("thought")) is not None:
                text += f"{thought}\n"
            if (code := response.get("code")) is not None:
                text += f"```{language} {os.path.basename(filename)}\n{code}\n```"
            self.message_logger.stream(text)
        self.message_logger.stream(text, final=True)
        return response