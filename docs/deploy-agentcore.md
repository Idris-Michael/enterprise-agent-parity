# Deploying the Bedrock AgentCore engine

Status: **not deployed from this repo.** The offline bench runs the same `handle` function through `LocalAgentCoreClient`. A live run needs the items below.

## Needs
- An AWS account with Bedrock model access for one Haiku-class and one Sonnet-class Claude model in your region. Use their inference profile IDs.
- IAM: the runtime role needs `bedrock:InvokeModel` on those profiles. The caller needs `bedrock-agentcore:InvokeAgentRuntime` on the runtime ARN, and nothing else.
- `pip install bedrock-agentcore bedrock-agentcore-starter-toolkit`.

## Steps
1. `agentcore configure -e deploy/agentcore_app.py`, setting `AWS_REGION`, `QUALIFY_MODEL_ID` and `DRAFT_MODEL_ID`.
2. `agentcore launch`, then note the runtime ARN.
3. Point the engine at it:
   ```python
   from enterprise_agent_parity.engines.bedrock_engine import BedrockAgentCoreEngine, live_client
   engine = BedrockAgentCoreEngine(deps, client=live_client("eu-west-2"), runtime_arn="<arn>")
   ```
   `engine.offline` is then `False`, and bench rows say so.

## Approval across invocations
The first invoke returns `awaiting_approval`. The decision arrives as a second invoke on the same `runtimeSessionId`. In-process session state lasts only while that session is alive. For approvals that wait hours, persist `LeadState` to AgentCore Memory or DynamoDB, keyed by session ID.
