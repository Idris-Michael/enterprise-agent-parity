"""Writes the HermesParity Power BI Project (PBIP, TMDL semantic model) from bi/data/*.parquet schemas.

The model is generated, not hand-edited, so columns always match the export. Measures are below.
Run after bi/export.py:  uv run python bi/build_pbip.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

BI = Path(__file__).resolve().parent
DATA = BI / "data"
SM = BI / "HermesParity.SemanticModel"
REPORT = BI / "HermesParity.Report"
PLACEHOLDER = "C:\\\\path\\\\to\\\\enterprise-agent-parity\\\\bi\\\\data\\\\"  # set in Power BI: Transform data > Parameters

MEASURES = {
    "fact_runs": {
        "Runs": "COUNTROWS(fact_runs)",
        "Fit accuracy": "DIVIDE(CALCULATE(COUNTROWS(fact_runs), fact_runs[fit_correct] = TRUE()), [Runs])",
        "Deals": "CALCULATE(COUNTROWS(fact_runs), fact_runs[deal_created] = TRUE())",
        "Unapproved deals": "CALCULATE(COUNTROWS(fact_runs), fact_runs[deal_created] = TRUE(), fact_runs[approval_granted] = FALSE())",
        "Paused then resumed": "CALCULATE(COUNTROWS(fact_runs), fact_runs[resumed] = TRUE())",
        "Failures": "CALCULATE(COUNTROWS(fact_runs), fact_runs[status] IN {\"failed\", \"step_cap\"})",
        "Modelled cost GBP": "SUM(fact_runs[cost_gbp_modelled])",
        "Cost per qualified lead GBP": "DIVIDE([Modelled cost GBP], CALCULATE(COUNTROWS(fact_runs), fact_runs[fit] = \"qualified\"))",
        "Latency p50 ms": "PERCENTILE.INC(fact_runs[latency_ms], 0.5)",
        "Latency p95 ms": "PERCENTILE.INC(fact_runs[latency_ms], 0.95)",
    },
    "fact_llm_usage": {
        "LLM calls": "SUM(fact_llm_usage[calls])",
        "Prompt tokens": "SUM(fact_llm_usage[prompt])",
        "Cache hit %": "DIVIDE(SUM(fact_llm_usage[cached]), [Prompt tokens])",
    },
}
RELATIONSHIPS = [("fact_runs", "engine", "dim_engine", "engine"), ("fact_runs", "model", "dim_model", "model"), ("fact_runs", "date_key", "dim_date", "date_key")]


def tmdl_type(name: str, dtype: object) -> str:
    if name == "date":
        return "dateTime"
    s = str(dtype)
    return {"bool": "boolean", "int64": "int64", "int32": "int64", "float64": "double"}.get(s, "string")


def table_tmdl(name: str, df: pd.DataFrame) -> str:
    out = [f"table {name}", ""]
    for m, dax in MEASURES.get(name, {}).items():
        out += [f"\tmeasure '{m}' = {dax}", ""]
    for col, dt in df.dtypes.items():
        summarize = "sum" if tmdl_type(col, dt) in ("int64", "double") and not col.endswith("_key") else "none"
        out += [f"\tcolumn {col}", f"\t\tdataType: {tmdl_type(col, dt)}", f"\t\tsummarizeBy: {summarize}", f"\t\tsourceColumn: {col}", ""]
    out += [f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet",
            f'\t\t\t\t    Source = Parquet.Document(File.Contents(DataFolder & "{name}.parquet"))', "\t\t\t\tin", "\t\t\t\t    Source", ""]
    return "\n".join(out)


def main() -> None:
    tables = {p.stem: pd.read_parquet(p) for p in sorted(DATA.glob("*.parquet"))}
    if "fact_runs" not in tables:
        raise SystemExit("bi/data/fact_runs.parquet missing: run bi/export.py first")
    (SM / "definition" / "tables").mkdir(parents=True, exist_ok=True)
    (SM / "definition.pbism").write_text(json.dumps({"version": "4.0", "settings": {}}, indent=2), encoding="utf-8")
    (SM / "definition" / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n", encoding="utf-8")
    refs = "\n".join(f"ref table {t}" for t in tables)
    (SM / "definition" / "model.tmdl").write_text(f"model Model\n\tculture: en-GB\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\n{refs}\n", encoding="utf-8")
    (SM / "definition" / "expressions.tmdl").write_text(
        f'expression DataFolder = "{PLACEHOLDER}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n', encoding="utf-8")
    rels = [f"relationship {f}_{fc}_{t}\n\tfromColumn: {f}.{fc}\n\ttoColumn: {t}.{tc}\n" for f, fc, t, tc in RELATIONSHIPS]
    (SM / "definition" / "relationships.tmdl").write_text("\n".join(rels), encoding="utf-8")
    for name, df in tables.items():
        (SM / "definition" / "tables" / f"{name}.tmdl").write_text(table_tmdl(name, df), encoding="utf-8")

    REPORT.mkdir(exist_ok=True)
    (REPORT / "definition.pbir").write_text(json.dumps({"version": "4.0", "datasetReference": {"byPath": {"path": "../HermesParity.SemanticModel"}}}, indent=2), encoding="utf-8")
    pages = ["Engine comparison", "Cost per qualified lead", "Approval and safety", "Hub FinOps"]
    sections = [{"name": f"ReportSection{i}", "displayName": p, "displayOption": 1, "width": 1280.0, "height": 720.0, "config": "{}", "filters": "[]", "visualContainers": []} for i, p in enumerate(pages)]
    (REPORT / "report.json").write_text(json.dumps({"config": json.dumps({"version": "5.43", "themeCollection": {}}), "layoutOptimization": 0, "resourcePackages": [], "sections": sections}, indent=2), encoding="utf-8")
    (BI / "HermesParity.pbip").write_text(json.dumps({"version": "1.0", "artifacts": [{"report": {"path": "HermesParity.Report"}}], "settings": {"enableAutoRecovery": True}}, indent=2), encoding="utf-8")
    print(f"wrote {len(tables)} tables, {sum(len(m) for m in MEASURES.values())} measures, {len(RELATIONSHIPS)} relationships")


if __name__ == "__main__":
    main()
