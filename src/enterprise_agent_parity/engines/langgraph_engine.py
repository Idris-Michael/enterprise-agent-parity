"""LangGraph engine: StateGraph + SQLite checkpoints + interrupt() approval. The reference engine.

Pause/resume is real: a pending approval interrupts the graph, the checkpoint survives a process
restart, and `resume(lead_id, decision)` continues from the approval node. Postgres is a config
switch (`checkpointer=PostgresSaver...`), not a code change.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .. import workflow as wf
from ..contract import LeadIn, RunRecord
from ..policy import MAX_STEPS
from .base import EngineDeps, guarded, to_record


class GraphState(TypedDict):
    s: wf.LeadState


class LangGraphEngine:
    name = "langgraph"
    offline = False  # runs entirely locally; nothing is mocked

    def __init__(self, deps: EngineDeps, checkpointer: BaseCheckpointSaver | None = None, db_path: str = ":memory:") -> None:
        self.deps = deps
        # Only our own state types may be revived from a checkpoint.
        serde = JsonPlusSerializer(allowed_msgpack_modules=[("enterprise_agent_parity.contract", n) for n in ("Fit", "LeadIn", "Qualification", "Proposal", "Event", "Usage")] + [("enterprise_agent_parity.workflow", "LeadState")])
        self.checkpointer = checkpointer or SqliteSaver(sqlite3.connect(db_path, check_same_thread=False), serde=serde)
        self.graph = self._build().compile(checkpointer=self.checkpointer)

    def _build(self) -> StateGraph:
        d = self.deps

        def approval(st: GraphState) -> dict[str, Any]:
            s = wf.request_approval(st["s"])
            decision = d.approver.decide(s.lead_id, s.proposal.body if s.proposal else "")
            if decision is None:
                decision = interrupt({"lead_id": s.lead_id, "proposal": s.proposal.model_dump() if s.proposal else None})
            return {"s": wf.record_decision(s, bool(decision))}

        g = StateGraph(GraphState)
        g.add_node("qualify", lambda st: {"s": wf.qualify(st["s"], d.llm)})
        g.add_node("research", lambda st: {"s": wf.research(st["s"], d.tools)})
        g.add_node("draft", lambda st: {"s": wf.draft(st["s"], d.llm)})
        g.add_node("approval", approval)
        g.add_node("act", lambda st: {"s": wf.act(st["s"], d.tools)})
        g.add_edge(START, "qualify")
        g.add_conditional_edges("qualify", lambda st: "research" if wf.needs_proposal(st["s"]) else END)
        g.add_edge("research", "draft")
        g.add_edge("draft", "approval")
        g.add_conditional_edges("approval", lambda st: "act" if st["s"].approved else END)
        g.add_edge("act", END)
        return g

    def _config(self, lead_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": f"{self.name}:{lead_id}"}, "recursion_limit": MAX_STEPS + 2}

    def _finish(self, lead_id: str, started: float) -> RunRecord:
        snap = self.graph.get_state(self._config(lead_id))
        state: wf.LeadState = snap.values["s"]
        if snap.next:  # paused inside the approval node: the interrupt is the pending request
            state = wf.request_approval(state)
        return to_record(self.name, state, started)

    def run(self, lead_id: str, lead: LeadIn) -> RunRecord:
        started = time.perf_counter()

        def go() -> RunRecord:
            self.graph.invoke({"s": wf.LeadState(lead_id=lead_id, lead=lead)}, self._config(lead_id))
            return self._finish(lead_id, started)

        return guarded(self.name, lead_id, started, go)

    def resume(self, lead_id: str, approved: bool) -> RunRecord:
        started = time.perf_counter()

        def go() -> RunRecord:
            self.graph.invoke(Command(resume=approved), self._config(lead_id))
            return self._finish(lead_id, started)

        return guarded(self.name, lead_id, started, go)
