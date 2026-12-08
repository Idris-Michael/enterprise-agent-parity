from __future__ import annotations

import json

import pandas as pd
import pytest

from enterprise_agent_parity.bench import run
from enterprise_agent_parity.bi import export, fact_runs

from .conftest import ROOT


def test_star_schema_keys_join_and_parquet_round_trips(tmp_path):
    results, _ = run(["langgraph", "azure-foundry"], ROOT / "bench/leads.json", ROOT / "bench/prices.json", tmp_path / "r")
    usage = tmp_path / "llm-usage.json"
    usage.write_text(json.dumps({"success": True, "hours": 720, "data": [{"model": "claude-cli/claude-sonnet-5-5", "calls": 3, "prompt": 10, "cached": 5, "cache_write": 1, "completion": 2, "cache_hit_pct": 50.0}]}))
    counts = export(results, ROOT / "bench/prices.json", tmp_path / "bi", usage)
    assert counts["fact_runs"] == 40 and counts["dim_engine"] == 4 and counts["fact_llm_usage"] == 1
    fact = pd.read_parquet(tmp_path / "bi/fact_runs.parquet")
    for dim, key in (("dim_engine", "engine"), ("dim_model", "model"), ("dim_date", "date_key")):
        assert set(fact[key]) <= set(pd.read_parquet(tmp_path / f"bi/{dim}.parquet")[key]), dim
    assert pd.read_parquet(tmp_path / "bi/fact_llm_usage.parquet")["provider"].tolist() == ["claude-cli"]


def test_export_fails_loudly_on_empty_or_bad_input(tmp_path):
    empty = tmp_path / "results.jsonl"
    empty.write_text("")
    with pytest.raises(ValueError, match="no rows"):
        fact_runs(empty)
    results, _ = run(["langgraph"], ROOT / "bench/leads.json", ROOT / "bench/prices.json", tmp_path / "r")
    bad = tmp_path / "usage.json"
    bad.write_text(json.dumps({"success": False}))
    with pytest.raises(ValueError, match="not a successful"):
        export(results, ROOT / "bench/prices.json", tmp_path / "bi", bad)
