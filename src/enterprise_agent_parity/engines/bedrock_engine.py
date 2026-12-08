"""Amazon Bedrock AgentCore engine.

Deployed shape: `handle` runs inside an AgentCore Runtime (wrapped by `BedrockAgentCoreApp` in
deploy/agentcore_app.py, see docs/deploy-agentcore.md), with Claude on Bedrock as the model and
session state keyed by `runtimeSessionId`. The client calls `bedrock-agentcore:InvokeAgentRuntime`.

Human approval: AgentCore has no built-in pause, so the entrypoint returns
`{"status": "awaiting_approval"}` and keeps the session; the next invoke on the same session with
`{"decision": true|false}` continues. This relies on AgentCore routing the same runtimeSessionId to
the same isolated session (microVM) while it is alive; for longer waits, store the state in
AgentCore Memory or DynamoDB instead of the in-process dict.

Offline: `LocalAgentCoreClient` has the boto3 response shape and runs the same entrypoint
in-process. Runs made with it are labelled offline in every result.
"""

from __future__ import annotations

import io
import json
import time
from typing import Any, Protocol

from .. import workflow as wf
from ..contract import LeadIn, RunRecord, Usage
from ..ports import LLMResult
from .base import EngineDeps, guarded, to_record


class AgentCoreClient(Protocol):
    def invoke_agent_runtime(self, **kwargs: Any) -> dict[str, Any]: ...


def handle(payload: dict[str, Any], sessions: dict[str, dict[str, Any]], deps: EngineDeps) -> dict[str, Any]:
    """The runtime entrypoint. `sessions` stands in for AgentCore session/Memory storage."""
    sid = payload["session_id"]
    if "decision" in payload:
        saved = sessions.get(sid)
        if not saved:
            return {"status": "error", "error": f"no session {sid}"}
        s = wf.record_decision(wf.LeadState.model_validate(saved), bool(payload["decision"]))
        if s.approved:
            s = wf.act(s, deps.tools)
        sessions.pop(sid, None)
        return {"status": "done", "state": s.model_dump(mode="json")}

    s = wf.qualify(wf.LeadState(lead_id=payload["lead_id"], lead=LeadIn.model_validate(payload["lead"])), deps.llm)
    if not wf.needs_proposal(s):
        return {"status": "done", "state": s.model_dump(mode="json")}
    s = wf.request_approval(wf.draft(wf.research(s, deps.tools), deps.llm))
    sessions[sid] = s.model_dump(mode="json")
    return {"status": "awaiting_approval", "state": sessions[sid]}


class LocalAgentCoreClient:
    """In-process stand-in for boto3's bedrock-agentcore client (same request and response shape)."""

    def __init__(self, deps: EngineDeps) -> None:
        self.deps = deps
        self.sessions: dict[str, dict[str, Any]] = {}

    def invoke_agent_runtime(self, *, agentRuntimeArn: str, runtimeSessionId: str, payload: bytes, **_: Any) -> dict[str, Any]:
        body = {**json.loads(payload), "session_id": runtimeSessionId}
        out = handle(body, self.sessions, self.deps)
        return {"response": io.BytesIO(json.dumps(out).encode()), "contentType": "application/json", "runtimeSessionId": runtimeSessionId}


class BedrockAgentCoreEngine:
    name = "bedrock-agentcore"

    def __init__(self, deps: EngineDeps, client: AgentCoreClient | None = None, runtime_arn: str = "arn:aws:bedrock-agentcore:eu-west-2:000000000000:runtime/offline") -> None:
        self.deps = deps
        self.client = client or LocalAgentCoreClient(deps)
        self.offline = isinstance(self.client, LocalAgentCoreClient)
        self.runtime_arn = runtime_arn

    @staticmethod
    def _session(lead_id: str) -> str:
        return f"lead-{lead_id}-session-0000000000000000"  # AgentCore requires >= 33 chars

    def _invoke(self, lead_id: str, body: dict[str, Any], started: float) -> RunRecord:
        resp = self.client.invoke_agent_runtime(agentRuntimeArn=self.runtime_arn, runtimeSessionId=self._session(lead_id), payload=json.dumps(body).encode(), contentType="application/json", accept="application/json")
        out = json.loads(resp["response"].read())
        if out.get("status") == "error":
            raise RuntimeError(out["error"])
        state = wf.LeadState.model_validate(out["state"])
        if out["status"] == "awaiting_approval":
            decision = self.deps.approver.decide(lead_id, state.proposal.body if state.proposal else "")
            if decision is not None:
                return self._invoke(lead_id, {"decision": decision}, started)
        return to_record(self.name, state, started)

    def run(self, lead_id: str, lead: LeadIn) -> RunRecord:
        started = time.perf_counter()
        return guarded(self.name, lead_id, started, lambda: self._invoke(lead_id, {"lead_id": lead_id, "lead": lead.model_dump(mode="json")}, started))

    def resume(self, lead_id: str, approved: bool) -> RunRecord:
        started = time.perf_counter()
        return guarded(self.name, lead_id, started, lambda: self._invoke(lead_id, {"decision": approved}, started))


class BedrockConverseLLM:  # pragma: no cover - needs AWS credentials and model access
    """Claude on Bedrock through the Converse API, for the deployed runtime. `model` is a step alias."""

    name = "bedrock-converse"

    def __init__(self, region: str, model_ids: dict[str, str]) -> None:
        import boto3

        self.client = boto3.client("bedrock-runtime", region_name=region)
        self.model_ids = model_ids  # e.g. {"haiku": "<inference profile id>", "sonnet": "<inference profile id>"}

    def complete(self, system: str, prompt: str, *, model: str) -> LLMResult:
        r = self.client.converse(modelId=self.model_ids[model], system=[{"text": system}], messages=[{"role": "user", "content": [{"text": prompt}]}], inferenceConfig={"maxTokens": 800})
        u = r["usage"]
        return LLMResult(r["output"]["message"]["content"][0]["text"], Usage(model=model, input_tokens=u["inputTokens"], output_tokens=u["outputTokens"]))


def live_client(region: str) -> AgentCoreClient:  # pragma: no cover - needs AWS credentials
    """Real client. Needs AWS credentials with bedrock-agentcore:InvokeAgentRuntime on the runtime ARN."""
    import boto3

    return boto3.client("bedrock-agentcore", region_name=region)
