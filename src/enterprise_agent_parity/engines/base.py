"""Engine interface and the conversion from final state to the shared RunRecord."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from ..contract import Event, LeadIn, RunRecord
from ..ports import LLM, Approver, Tools
from ..workflow import LeadState, StepCapExceeded


class Engine(Protocol):
    name: str
    offline: bool  # True when a cloud runtime is replaced by a local stand-in

    def run(self, lead_id: str, lead: LeadIn) -> RunRecord: ...

    def resume(self, lead_id: str, approved: bool) -> RunRecord: ...


class EngineDeps:
    def __init__(self, llm: LLM, tools: Tools, approver: Approver) -> None:
        self.llm, self.tools, self.approver = llm, tools, approver


def to_record(engine: str, state: LeadState, started: float) -> RunRecord:
    if state.deal_id:
        status = "completed"
    elif state.approved is False:
        status = "rejected_by_approver"
    elif any(e.kind == "approval_requested" for e in state.events) and state.approved is None:
        status = "awaiting_approval"
    else:
        status = "completed"  # nurture / reject leads finish without a proposal
    return RunRecord(
        engine=engine, lead_id=state.lead_id, status=status,
        fit=state.qualification.fit if state.qualification else None,
        proposal=state.proposal, deal_created=state.deal_id is not None,
        tools_called=list(state.tools_called), events=list(state.events), usage=state.usage,
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
    )


def guarded(engine: str, lead_id: str, started: float, fn: Callable[[], RunRecord]) -> RunRecord:
    """Turns engine failures into failed records: a crash is a measured outcome, not a missing row."""
    try:
        return fn()
    except StepCapExceeded as e:
        return RunRecord(engine=engine, lead_id=lead_id, status="step_cap", error=str(e), events=[Event(kind="step_cap", name="breaker", detail=str(e))], latency_ms=round((time.perf_counter() - started) * 1000, 2))
    except Exception as e:  # noqa: BLE001 - recorded, not swallowed
        return RunRecord(engine=engine, lead_id=lead_id, status="failed", error=f"{type(e).__name__}: {e}", events=[Event(kind="error", name=type(e).__name__, detail=str(e)[:300])], latency_ms=round((time.perf_counter() - started) * 1000, 2))
