from __future__ import annotations

import pytest
from pydantic import ValidationError

from enterprise_agent_parity import workflow as wf
from enterprise_agent_parity.contract import Fit, Qualification, Usage
from enterprise_agent_parity.policy import (
    apply_policy,
    money_figures,
    price_for,
    ungrounded_figures,
)
from enterprise_agent_parity.ports import LLMResult, MockTools, ScriptedLLM

from .conftest import QUALIFIED


def _qualified() -> wf.LeadState:
    return wf.qualify(wf.LeadState(lead_id="W1", lead=QUALIFIED), ScriptedLLM())


def test_steps_return_new_state_and_never_mutate():
    s0 = wf.LeadState(lead_id="W1", lead=QUALIFIED)
    s1 = wf.qualify(s0, ScriptedLLM())
    assert s0.qualification is None and s0.steps == 0
    assert s1.qualification.fit is Fit.QUALIFIED and s1.steps == 1
    with pytest.raises(ValidationError):  # frozen model
        s1.steps = 9  # type: ignore[misc]


def test_act_refuses_without_human_approval():
    s = wf.draft(wf.research(_qualified(), MockTools()), ScriptedLLM())
    with pytest.raises(PermissionError):
        wf.act(s, MockTools())
    with pytest.raises(PermissionError):
        wf.act(wf.record_decision(s, False), MockTools())


def test_draft_rejects_invented_money_figures():
    class Liar:
        def complete(self, system: str, prompt: str, *, model: str) -> LLMResult:
            return LLMResult("Subject: x\n\nPrice £4500, and clients saved £250,000 last year.", Usage(model=model))

    s = wf.research(_qualified(), MockTools())
    with pytest.raises(ValueError, match="invented"):
        wf.draft(s, Liar())


def test_draft_before_qualify_is_an_error():
    with pytest.raises(ValueError):
        wf.draft(wf.LeadState(lead_id="W2", lead=QUALIFIED), ScriptedLLM())


def test_usage_accumulates_across_model_calls():
    s = wf.draft(wf.research(_qualified(), MockTools()), ScriptedLLM())
    assert s.usage.input_tokens > 0 and s.usage.output_tokens > 0 and s.usage.model == wf.DRAFT_MODEL


def test_policy_downgrades_small_budgets_and_grounds_prices():
    q = Qualification(fit=Fit.QUALIFIED, score=90, service_line="automation", reasons=["x"])
    small = QUALIFIED.model_copy(update={"budget_gbp": 500})
    assert apply_policy(small, q).fit is not Fit.QUALIFIED
    price = price_for(QUALIFIED, q)
    assert money_figures(f"£{price:,} and £ 12") == {price, 12}
    assert ungrounded_figures(f"£{price}", QUALIFIED, price) == set()


def test_existing_customer_is_noted_in_research():
    tools = MockTools(existing_customers={QUALIFIED.email})
    assert "existing customer" in wf.research(_qualified(), tools).research
