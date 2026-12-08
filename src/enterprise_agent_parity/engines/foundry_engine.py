"""Azure AI Foundry Agent Service engine (also the runtime behind a Copilot Studio agent).

Foundry agents are invoked through the project's OpenAI-compatible Responses API with an agent
reference. Tools are function tools; when the agent calls one, the response contains a
`function_call` item and the caller sends back a `function_call_output` on the next request
(`previous_response_id`). Human approval is a function tool, `request_approval`, so the pause is
the platform's own mechanism, not a workaround.

Offline: `LocalResponsesClient` returns the same item shapes and runs the shared workflow steps.
The live adapter (`live_client`) is written against azure-ai-projects 2.x but has NOT been run
against a real Foundry project from this repo: that needs an Azure subscription.
"""

from __future__ import annotations

import itertools
import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from .. import workflow as wf
from ..contract import LeadIn, RunRecord
from .base import EngineDeps, guarded, to_record

AGENT_NAME = "lead-to-proposal"


@dataclass
class FunctionCall:
    call_id: str
    name: str
    arguments: str
    type: str = "function_call"


@dataclass
class Response:
    id: str
    output: list[Any] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class ResponsesClient(Protocol):
    def create(self, *, input: Any, previous_response_id: str | None = None, extra_body: dict[str, Any] | None = None) -> Response: ...


class LocalResponsesClient:
    """Stand-in for `project.get_openai_client().responses` with an agent reference."""

    def __init__(self, deps: EngineDeps) -> None:
        self.deps = deps
        self.pending: dict[str, wf.LeadState] = {}
        self._ids = itertools.count(1)

    def _id(self) -> str:
        return f"resp_{next(self._ids):06d}"

    def create(self, *, input: Any, previous_response_id: str | None = None, extra_body: dict[str, Any] | None = None) -> Response:
        if previous_response_id:
            s = self.pending.pop(previous_response_id)
            out = json.loads(next(i for i in input if i["type"] == "function_call_output")["output"])
            s = wf.record_decision(s, bool(out.get("approved")))
            if s.approved:
                s = wf.act(s, self.deps.tools)
            return Response(self._id(), metadata={"state": s.model_dump(mode="json")})
        req = json.loads(input)
        s = wf.qualify(wf.LeadState(lead_id=req["lead_id"], lead=LeadIn.model_validate(req["lead"])), self.deps.llm)
        if not wf.needs_proposal(s):
            return Response(self._id(), metadata={"state": s.model_dump(mode="json")})
        s = wf.request_approval(wf.draft(wf.research(s, self.deps.tools), self.deps.llm))
        rid = self._id()
        self.pending[rid] = s
        call = FunctionCall(call_id=f"call_{rid}", name="request_approval", arguments=json.dumps({"lead_id": s.lead_id, "proposal": s.proposal.model_dump() if s.proposal else None}))
        return Response(rid, output=[call], metadata={"state": s.model_dump(mode="json")})


class FoundryEngine:
    name = "azure-foundry"

    def __init__(self, deps: EngineDeps, client: ResponsesClient | None = None) -> None:
        self.deps = deps
        self.client = client or LocalResponsesClient(deps)
        self.offline = isinstance(self.client, LocalResponsesClient)
        self.paused: dict[str, tuple[str, str]] = {}  # lead_id -> (response id, call id)
        self.agent_ref = {"agent": {"name": AGENT_NAME, "type": "agent_reference"}}

    def _settle(self, lead_id: str, resp: Response, started: float) -> RunRecord:
        state = wf.LeadState.model_validate(resp.metadata["state"])
        call = next((o for o in resp.output if getattr(o, "type", "") == "function_call" and o.name == "request_approval"), None)
        if call is None:
            return to_record(self.name, state, started)
        decision = self.deps.approver.decide(lead_id, state.proposal.body if state.proposal else "")
        if decision is None:
            self.paused[lead_id] = (resp.id, call.call_id)
            return to_record(self.name, state, started)
        return self._answer(lead_id, resp.id, call.call_id, decision, started)

    def _answer(self, lead_id: str, response_id: str, call_id: str, approved: bool, started: float) -> RunRecord:
        out = [{"type": "function_call_output", "call_id": call_id, "output": json.dumps({"approved": approved})}]
        return self._settle(lead_id, self.client.create(input=out, previous_response_id=response_id, extra_body=self.agent_ref), started)

    def run(self, lead_id: str, lead: LeadIn) -> RunRecord:
        started = time.perf_counter()
        body = json.dumps({"lead_id": lead_id, "lead": lead.model_dump(mode="json")})
        return guarded(self.name, lead_id, started, lambda: self._settle(lead_id, self.client.create(input=body, extra_body=self.agent_ref), started))

    def resume(self, lead_id: str, approved: bool) -> RunRecord:
        started = time.perf_counter()

        def go() -> RunRecord:
            if lead_id not in self.paused:
                raise LookupError(f"no paused run for {lead_id}")
            rid, cid = self.paused.pop(lead_id)
            return self._answer(lead_id, rid, cid, approved, started)

        return guarded(self.name, lead_id, started, go)


def live_client(endpoint: str) -> ResponsesClient:  # pragma: no cover - needs an Azure Foundry project
    """Real Responses client for a Foundry project (Entra ID auth via DefaultAzureCredential). Untested live."""
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    return AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential()).get_openai_client().responses
