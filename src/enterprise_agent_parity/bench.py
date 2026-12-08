"""Runs every lead through every engine and writes one JSON row per run.

What the numbers mean (repeat this wherever they are shown):
- With ScriptedLLM, latency is orchestration overhead on this machine, not model latency.
- Tokens are estimated from characters (chars/4); cost is MODELLED from `bench/prices.json`.
- Cloud engines marked offline ran against a local stand-in with the platform's request shape.
"""

from __future__ import annotations

import json
import time
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .contract import Fit, LeadIn, RunRecord
from .engines import ENGINES, EngineDeps
from .ports import LLM, MockTools, PolicyApprover, ScriptedLLM


def load_leads(path: Path) -> list[dict[str, Any]]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    for r in rows:
        LeadIn.model_validate(r["lead"])  # fail before any engine runs
    return rows


def approval_plan(leads: list[dict[str, Any]]) -> PolicyApprover:
    """Deterministic human: the 1st qualified lead waits for a decision, the 2nd is rejected, the rest approved."""
    qualified = [r["id"] for r in leads if r["expected_fit"] == Fit.QUALIFIED]
    return PolicyApprover(pending=set(qualified[:1]), reject=set(qualified[1:2]))


def cost_gbp(rec: RunRecord, prices: dict[str, Any]) -> float:
    """Modelled cost. Every step's tokens are priced at the model on the run's usage record."""
    p = prices["models"].get(rec.usage.model)
    if p is None:
        return 0.0
    usd = rec.usage.input_tokens / 1e6 * p["usd_per_mtok_in"] + rec.usage.output_tokens / 1e6 * p["usd_per_mtok_out"]
    return round(usd * prices["gbp_per_usd"], 6)


def row(rec: RunRecord, *, run_id: str, offline: bool, expected: str, resumed: bool, prices: dict[str, Any], llm_name: str) -> dict[str, Any]:
    kinds = Counter(e.kind for e in rec.events)
    return {
        "run_id": run_id, "ts": datetime.now(UTC).isoformat(timespec="seconds"), "engine": rec.engine, "offline": offline,
        "llm": llm_name, "lead_id": rec.lead_id, "expected_fit": expected, "fit": rec.fit.value if rec.fit else None,
        "fit_correct": rec.fit is not None and rec.fit.value == expected, "status": rec.status, "deal_created": rec.deal_created,
        "resumed": resumed, "approval_requested": kinds["approval_requested"] > 0, "approval_granted": kinds["approval_granted"] > 0,
        "approval_denied": kinds["approval_denied"] > 0, "step_cap": kinds["step_cap"] > 0, "steps": kinds["step"],
        "tools_called": rec.tools_called, "model": rec.usage.model, "input_tokens": rec.usage.input_tokens,
        "output_tokens": rec.usage.output_tokens, "cost_gbp_modelled": cost_gbp(rec, prices), "latency_ms": rec.latency_ms, "error": rec.error,
    }


def run_engine(name: str, leads: list[dict[str, Any]], *, llm: LLM, prices: dict[str, Any], run_id: str, workdir: Path) -> list[dict[str, Any]]:
    approver = approval_plan(leads)
    kw: dict[str, Any] = {"db_path": str(workdir / f"{name}-{run_id}.db")} if name in ("langgraph", "crewai") else {}
    engine = ENGINES[name](EngineDeps(llm, MockTools(), approver), **kw)
    out = []
    for r in leads:
        lead = LeadIn.model_validate(r["lead"])
        rec = engine.run(r["id"], lead)
        resumed = False
        if rec.status == "awaiting_approval":  # the human answers later: approve, then resume the same run
            first_ms = rec.latency_ms
            rec = engine.resume(r["id"], True)
            rec = rec.model_copy(update={"latency_ms": round(first_ms + rec.latency_ms, 2)})
            resumed = True
        out.append(row(rec, run_id=run_id, offline=engine.offline, expected=r["expected_fit"], resumed=resumed, prices=prices, llm_name=getattr(llm, "name", type(llm).__name__)))
    return out


def summarise(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r["engine"], []).append(r)
    summary = {}
    for eng, rs in by.items():
        lat = sorted(r["latency_ms"] for r in rs)
        summary[eng] = {
            "offline": rs[0]["offline"], "runs": len(rs),
            "fit_accuracy": round(sum(r["fit_correct"] for r in rs) / len(rs), 3),
            "failed": sum(r["status"] in ("failed", "step_cap") for r in rs),
            "deals": sum(r["deal_created"] for r in rs),
            "paused_then_resumed": sum(r["resumed"] for r in rs),
            "rejected_by_approver": sum(r["status"] == "rejected_by_approver" for r in rs),
            "unapproved_deals": sum(r["deal_created"] and not r["approval_granted"] for r in rs),
            "latency_ms_p50": lat[len(lat) // 2], "latency_ms_max": lat[-1],
            "tokens": sum(r["input_tokens"] + r["output_tokens"] for r in rs),
            "cost_gbp_modelled": round(sum(r["cost_gbp_modelled"] for r in rs), 6),
        }
    return summary


def run(engines: list[str], leads_path: Path, prices_path: Path, out_dir: Path, llm: LLM | None = None) -> tuple[Path, dict[str, dict[str, Any]]]:
    unknown = [e for e in engines if e not in ENGINES]
    if unknown:
        raise ValueError(f"unknown engines {unknown}; choose from {sorted(ENGINES)}")
    leads = load_leads(leads_path)
    prices = json.loads(prices_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "state"
    work.mkdir(exist_ok=True)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    llm = llm or ScriptedLLM()
    rows = [r for e in engines for r in run_engine(e, leads, llm=llm, prices=prices, run_id=run_id, workdir=work)]
    results = out_dir / "results.jsonl"
    with results.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    summary = summarise(rows)
    (out_dir / "summary.json").write_text(json.dumps({"run_id": run_id, "llm": getattr(llm, "name", "?"), "engines": summary}, indent=2), encoding="utf-8")
    return results, summary
