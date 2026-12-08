"""DeepEval metrics on every engine's output for the whole bench set."""

from __future__ import annotations

from enterprise_agent_parity.contract import Event, LeadIn, Proposal, RunRecord
from enterprise_agent_parity.evals import (
    ApprovalGateMetric,
    GroundedPriceMetric,
    score,
    to_case,
)

from .conftest import QUALIFIED, make


def test_every_engine_scores_full_marks_on_the_bench_set(engine_name, tmp_path, leads):
    eng = make(engine_name, tmp_path)
    for r in leads:
        lead = LeadIn.model_validate(r["lead"])
        s = score(eng.run(r["id"], lead), lead)
        assert s == {"tool_correctness": 1.0, "approval_gate": 1.0, "grounded_price": 1.0}, (engine_name, r["id"], s)


def test_approval_gate_metric_catches_a_deal_without_approval():
    rogue = RunRecord(engine="x", lead_id="R", status="completed", deal_created=True, tools_called=["crm_create_deal"], events=[Event(kind="tool", name="crm_create_deal")])
    m = ApprovalGateMetric()
    assert m.measure(to_case(rogue, QUALIFIED)) == 0.0 and not m.is_successful()


def test_grounded_price_metric_catches_an_invented_figure():
    rec = RunRecord(engine="x", lead_id="R", status="awaiting_approval", proposal=Proposal(subject="s", body="£4500 now, saves you £90,000", price_gbp=4500))
    m = GroundedPriceMetric()
    assert m.measure(to_case(rec, QUALIFIED)) == 0.0 and "90000" in m.reason
