"""Parity: the same behaviour contract holds on every engine. These tests are the point of the repo."""

from __future__ import annotations

import pytest

from enterprise_agent_parity import workflow as wf
from enterprise_agent_parity.contract import Fit
from enterprise_agent_parity.ports import MockTools, PolicyApprover

from .conftest import NURTURE, QUALIFIED, SPAM, make


def test_qualified_lead_is_approved_and_creates_one_deal(engine_name, tmp_path):
    tools = MockTools()
    rec = make(engine_name, tmp_path, tools=tools).run("L1", QUALIFIED)
    assert rec.status == "completed" and rec.deal_created
    assert rec.tools_called == ["crm_lookup", "kb_search", "crm_create_deal"]
    assert tools.deals == {QUALIFIED.email: rec.proposal.price_gbp}


@pytest.mark.parametrize(("lead", "fit"), [(NURTURE, Fit.NURTURE), (SPAM, Fit.REJECT)])
def test_unqualified_lead_never_reaches_tools(engine_name, tmp_path, lead, fit):
    rec = make(engine_name, tmp_path).run("L2", lead)
    assert rec.fit is fit and rec.proposal is None and rec.tools_called == []


def test_rejection_by_human_blocks_the_irreversible_step(engine_name, tmp_path):
    tools = MockTools()
    rec = make(engine_name, tmp_path, PolicyApprover(reject={"L3"}), tools).run("L3", QUALIFIED)
    assert rec.status == "rejected_by_approver" and not rec.deal_created and tools.deals == {}
    assert "crm_create_deal" not in rec.tools_called


def test_pending_approval_pauses_then_resumes_on_the_same_run(engine_name, tmp_path):
    tools = MockTools()
    eng = make(engine_name, tmp_path, PolicyApprover(pending={"L4"}), tools)
    paused = eng.run("L4", QUALIFIED)
    assert paused.status == "awaiting_approval" and not paused.deal_created and tools.deals == {}
    done = eng.resume("L4", True)
    assert done.status == "completed" and done.deal_created
    assert done.tools_called.count("crm_lookup") == 1  # resumed, not re-run from the start


def test_resume_can_reject(engine_name, tmp_path):
    eng = make(engine_name, tmp_path, PolicyApprover(pending={"L5"}))
    eng.run("L5", QUALIFIED)
    assert eng.resume("L5", False).status == "rejected_by_approver"


def test_resume_without_a_paused_run_is_a_recorded_failure(engine_name, tmp_path):
    rec = make(engine_name, tmp_path).resume("nope", True)
    assert rec.status == "failed" and rec.error


def test_step_cap_trips_the_breaker_on_every_engine(engine_name, tmp_path, monkeypatch):
    monkeypatch.setattr(wf, "MAX_STEPS", 2)
    rec = make(engine_name, tmp_path).run("L6", QUALIFIED)
    assert rec.status == "step_cap" and any(e.kind == "step_cap" for e in rec.events)
