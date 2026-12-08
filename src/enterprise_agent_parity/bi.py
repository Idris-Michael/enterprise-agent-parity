"""Star schema for Power BI: fact_runs + dim_engine + dim_model + dim_date, and an optional
fact_llm_usage table from an LLM gateway's /api/llm-usage snapshot (FinOps across the stack).

Parquet is the model's source; CSV copies are written for quick inspection and diffs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .engines import PLATFORM

FACT_COLUMNS = [
    "run_id", "date_key", "engine", "model", "lead_id", "expected_fit", "fit", "fit_correct", "status", "deal_created",
    "resumed", "approval_requested", "approval_granted", "approval_denied", "step_cap", "steps", "input_tokens",
    "output_tokens", "cost_gbp_modelled", "latency_ms", "offline", "llm",
]
USAGE_COLUMNS = ["snapshot_date", "provider", "model", "calls", "prompt", "cached", "cache_write", "completion", "cache_hit_pct"]


def fact_runs(results: Path) -> pd.DataFrame:
    rows = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError(f"{results} has no rows: run bench/run.py first")
    df = pd.DataFrame(rows)
    df["date_key"] = pd.to_datetime(df["ts"]).dt.strftime("%Y%m%d").astype(int)
    return df[FACT_COLUMNS]


def dim_engine(fact: pd.DataFrame) -> pd.DataFrame:
    offline = fact.groupby("engine")["offline"].max()
    return pd.DataFrame([{"engine": e, **PLATFORM[e], "offline_stand_in": bool(offline.get(e, False))} for e in PLATFORM])


def dim_model(prices: dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame([{"model": m, "provider": "anthropic", **p, "gbp_per_usd_assumed": prices["gbp_per_usd"]} for m, p in prices["models"].items()])


def dim_date(keys: pd.Series) -> pd.DataFrame:
    d = pd.to_datetime(keys.drop_duplicates().astype(str), format="%Y%m%d")
    return pd.DataFrame({"date_key": d.dt.strftime("%Y%m%d").astype(int), "date": d.dt.date, "year": d.dt.year, "month": d.dt.month, "iso_week": d.dt.isocalendar().week.astype(int)}).sort_values("date_key")


def fact_llm_usage(snapshot: Path) -> pd.DataFrame:
    """`snapshot` is a saved /api/llm-usage response; its file date is the snapshot date."""
    body = json.loads(snapshot.read_text(encoding="utf-8"))
    if not body.get("success"):
        raise ValueError(f"{snapshot} is not a successful /api/llm-usage response")
    df = pd.DataFrame(body["data"], columns=USAGE_COLUMNS[2:])
    df.insert(0, "provider", df["model"].str.split("/").str[0])
    df.insert(0, "snapshot_date", pd.Timestamp(snapshot.stat().st_mtime, unit="s").date())
    return df[USAGE_COLUMNS]


def export(results: Path, prices_path: Path, out_dir: Path, llm_usage: Path | None = None) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    fact = fact_runs(results)
    tables = {"fact_runs": fact, "dim_engine": dim_engine(fact), "dim_model": dim_model(json.loads(prices_path.read_text(encoding="utf-8"))), "dim_date": dim_date(fact["date_key"])}
    if llm_usage:
        tables["fact_llm_usage"] = fact_llm_usage(llm_usage)
    for name, df in tables.items():
        df.to_parquet(out_dir / f"{name}.parquet", index=False)
        df.to_csv(out_dir / f"{name}.csv", index=False)
    return {k: len(v) for k, v in tables.items()}
