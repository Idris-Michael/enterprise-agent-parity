from __future__ import annotations

import json

import pytest

from enterprise_agent_parity.bench import approval_plan, run

from .conftest import ROOT


def test_bench_writes_one_row_per_engine_and_lead(tmp_path, leads):
    results, summary = run(["langgraph", "bedrock-agentcore"], ROOT / "bench/leads.json", ROOT / "bench/prices.json", tmp_path)
    rows = [json.loads(line) for line in results.read_text().splitlines()]
    assert len(rows) == 2 * len(leads)
    assert summary["bedrock-agentcore"]["offline"] is True and summary["langgraph"]["offline"] is False
    for s in summary.values():
        assert s["failed"] == 0 and s["unapproved_deals"] == 0
        assert s["paused_then_resumed"] == 1 and s["rejected_by_approver"] == 1
        assert s["cost_gbp_modelled"] > 0
    assert json.loads((tmp_path / "summary.json").read_text())["engines"].keys() == summary.keys()


def test_bench_refuses_unknown_engines(tmp_path):
    with pytest.raises(ValueError, match="unknown engines"):
        run(["autogen"], ROOT / "bench/leads.json", ROOT / "bench/prices.json", tmp_path)


def test_approval_plan_is_deterministic(leads):
    a, b = approval_plan(leads), approval_plan(leads)
    assert a == b and len(a.pending) == 1 and len(a.reject) == 1 and not a.pending & a.reject
