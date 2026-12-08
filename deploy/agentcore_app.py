"""AgentCore Runtime entrypoint. NOT run from this repo yet: it needs an AWS account (see docs/deploy-agentcore.md).

Deploy with the AgentCore starter toolkit (`agentcore configure -e deploy/agentcore_app.py`, then
`agentcore launch`). The runtime runs `handle`, the same function the offline bench exercises.
"""

from __future__ import annotations

import os

from bedrock_agentcore.runtime import (
    BedrockAgentCoreApp,  # pip install bedrock-agentcore
)

from enterprise_agent_parity.engines.base import EngineDeps
from enterprise_agent_parity.engines.bedrock_engine import BedrockConverseLLM, handle
from enterprise_agent_parity.ports import MockTools, PolicyApprover

app = BedrockAgentCoreApp()
SESSIONS: dict[str, dict] = {}  # lives as long as the session's microVM; use AgentCore Memory for long waits
DEPS = EngineDeps(
    BedrockConverseLLM(os.environ["AWS_REGION"], {"haiku": os.environ["QUALIFY_MODEL_ID"], "sonnet": os.environ["DRAFT_MODEL_ID"]}),
    MockTools(),  # swap for CRM tools behind AgentCore Gateway; the approver lives with the caller, not here
    PolicyApprover(),
)


@app.entrypoint
def invoke(payload: dict, context) -> dict:
    return handle({**payload, "session_id": context.session_id}, SESSIONS, DEPS)


if __name__ == "__main__":
    app.run()
