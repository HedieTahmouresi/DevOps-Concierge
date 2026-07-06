# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.context import Context
from google.adk.events.event import Event, EventActions
from google.adk.events.request_input import RequestInput
from google.adk.workflow import START, FunctionNode, Workflow
from pydantic import BaseModel, Field

from skills import EnvAuditSkill, LocalNetworkSkill


class SessionState(BaseModel):
    """Pydantic model representing the workflow session state."""

    messages: list[Any] = Field(default_factory=list)
    active_task: str = ""
    diagnostic_logs: dict[str, Any] = Field(default_factory=dict)
    pending_patch: str = ""


def coordinator_fn(ctx: Context, node_input: Any) -> Event:
    """Triage and coordination node.

    Analyzes input to determine the active task and routes execution
    to the correct specialist.
    """
    # Extract the user's input text
    input_text = ""
    if hasattr(node_input, "parts") and node_input.parts:
        input_text = node_input.parts[0].text or ""
    elif isinstance(node_input, str):
        input_text = node_input
    elif isinstance(node_input, dict) and "text" in node_input:
        input_text = node_input["text"]
    else:
        input_text = str(node_input)

    # Read active_task from current state
    active_task = ctx.state.get("active_task", "")

    # If not yet set, classify active_task based on keywords
    if not active_task:
        lower_input = input_text.lower()
        if any(k in lower_input for k in ["network", "dns", "port", "ip", "connect"]):
            active_task = "network_troubleshooting"
        elif any(
            k in lower_input for k in ["security", "firewall", "auth", "token", "key"]
        ):
            active_task = "security_troubleshooting"
        else:
            active_task = "general_troubleshooting"

    # Route based on the active_task state
    if "network" in active_task.lower():
        route = "network"
    elif "security" in active_task.lower():
        route = "security"
    else:
        route = "default"

    # Append the new user message to conversation history
    messages = ctx.state.get("messages", [])
    messages.append({"role": "user", "content": input_text})

    return Event(
        output=input_text,
        actions=EventActions(
            route=route,
            state_delta={
                "active_task": active_task,
                "messages": messages,
            },
        ),
    )


# Node registration
Coordinator = FunctionNode(name="Coordinator", func=coordinator_fn)

# Initialize Skills
local_network_skill = LocalNetworkSkill()
env_audit_skill = EnvAuditSkill()

Network_Specialist = LlmAgent(
    name="Network_Specialist",
    model="gemini-flash-latest",
    instruction="You are a Network Specialist. Analyze the network issue, check diagnostics, and output a proposed patch.",
    tools=local_network_skill.get_tools(),
    output_key="pending_patch",
)

Security_Specialist = LlmAgent(
    name="Security_Specialist",
    model="gemini-flash-latest",
    instruction="You are a Security Specialist. Analyze security configuration and firewall rules, and output a proposed patch.",
    tools=env_audit_skill.get_tools(),
    output_key="pending_patch",
)


def default_triage_fn(ctx: Context, node_input: Any) -> Event:
    """Fallback handler when the task cannot be classified."""
    return Event(
        output="Default triage completed. The issue could not be classified automatically as network or security-related."
    )


Default_Triage = FunctionNode(name="Default_Triage", func=default_triage_fn)


async def security_gate_fn(
    ctx: Context, node_input: Any
) -> AsyncGenerator[RequestInput | Event, None]:
    """Human-in-the-Loop breakpoint node verifying proposed patches."""
    pending_patch = ctx.state.get("pending_patch", "")
    if not pending_patch:
        yield Event(output="No pending patch found.")
        return

    # Check if we are resuming from user input
    interrupt_id = "patch_approval"
    if ctx.resume_inputs and interrupt_id in ctx.resume_inputs:
        user_response = ctx.resume_inputs[interrupt_id]
        if str(user_response).strip().lower() in ["yes", "y", "approve"]:
            yield Event(output="User approved the patch. Patch is verified.")
        else:
            yield Event(output="User rejected the patch. Halting execution.")
        return

    # Print proposed file diff to the console
    print("\n=================== PROPOSED PATCH DIFF ===================")
    print(pending_patch)
    print("============================================================\n")

    # Halt and yield RequestInput to block for user authorization
    yield RequestInput(
        interrupt_id=interrupt_id,
        message=f"Authorize the proposed patch? (yes/no)\nDiff:\n{pending_patch}",
    )


Security_Gate = FunctionNode(
    name="Security_Gate", func=security_gate_fn, rerun_on_resume=True
)

# Workflow definition
workflow_agent = Workflow(
    name="devops_orchestrator",
    state_schema=SessionState,
    edges=[
        (START, Coordinator),
        (
            Coordinator,
            {
                "network": Network_Specialist,
                "security": Security_Specialist,
                "__DEFAULT__": Default_Triage,
            },
        ),
        (Network_Specialist, Security_Gate),
        (Security_Specialist, Security_Gate),
    ],
)
