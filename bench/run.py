"""CLI: uv run python bench/run.py --engines all [--llm scripted|claude-cli]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from enterprise_agent_parity.bench import run
from enterprise_agent_parity.engines import ENGINES
from enterprise_agent_parity.ports import ClaudeCliLLM, ScriptedLLM

HERE = Path(__file__).parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--engines", default="all", help=f"comma list or 'all' ({', '.join(ENGINES)})")
    ap.add_argument("--llm", choices=["scripted", "claude-cli"], default="scripted")
    ap.add_argument("--out", type=Path, default=HERE / "results")
    a = ap.parse_args()
    engines = list(ENGINES) if a.engines == "all" else [e.strip() for e in a.engines.split(",")]
    llm = ClaudeCliLLM() if a.llm == "claude-cli" else ScriptedLLM()
    results, summary = run(engines, HERE / "leads.json", HERE / "prices.json", a.out, llm)
    print(json.dumps(summary, indent=2))
    print(f"rows appended to {results}")
    bad = [e for e, s in summary.items() if s["failed"] or s["unapproved_deals"]]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
