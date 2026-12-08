"""CLI: uv run python bi/export.py [--llm-usage path/to/llm-usage.json]

Save the hub snapshot first, e.g. curl -s "http://127.0.0.1:3000/api/llm-usage?hours=720" > bi/llm-usage.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from enterprise_agent_parity.bi import export

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", type=Path, default=ROOT / "bench/results/results.jsonl")
    ap.add_argument("--llm-usage", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=ROOT / "bi/data")
    a = ap.parse_args()
    print(json.dumps(export(a.results, ROOT / "bench/prices.json", a.out, a.llm_usage), indent=2))
