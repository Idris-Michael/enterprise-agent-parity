# enterprise-agent-parity

![Ecosystem: Enterprise (Bedrock / Azure / Copilot)](https://img.shields.io/badge/ecosystem-Enterprise%20%28Bedrock%20%2F%20Azure%20%2F%20Copilot%29-232F3E)

> **Sandbox mode:** Yes. LangGraph and CrewAI run locally; Bedrock AgentCore and Azure Foundry run on labelled offline stand-ins.

One lead-to-proposal workflow runs on four agent platforms: **LangGraph, CrewAI, Amazon Bedrock AgentCore and Azure AI Foundry**, with a **Microsoft 365 Copilot** declarative agent as a front end. All four are scored by the same tests and metrics, and the results go to **Power BI**.

The workflow, model, tools and approval rules are written once (`workflow.py`, `ports.py`). Each engine owns only how the run is sequenced, persisted and paused for a human. A difference between engines is therefore an orchestration difference, not a prompt difference ([ADR 0001](docs/adr/0001-one-workflow-four-orchestrators.md)).

```
lead -> qualify (haiku) -> [qualified?] -> research (crm_lookup, kb_search) -> draft (sonnet, price grounded)
     -> human approval (pause) -> act (crm_create_deal, refuses without approval)
```

## Platform matrix

| | LangGraph | CrewAI | Bedrock AgentCore | Azure AI Foundry |
| --- | --- | --- | --- | --- |
| State | SqliteSaver checkpoint (PostgresSaver via config) | Flow state + SQLiteFlowPersistence | Runtime session (`runtimeSessionId`) | Responses chain (`previous_response_id`) |
| Human pause | `interrupt()` / `Command(resume)` | router gate + persisted flow | return `awaiting_approval`, re-invoke session | `request_approval` function call |
| Identity | your app | your app | IAM, AgentCore Identity | Entra ID ([ADR 0003](docs/adr/0003-entra-scopes-for-the-copilot-agent.md)) |
| Guardrails here | shared step cap, approval check | + memory off, `max_iter=3`, `max_rpm=10`, no delegation, 120 s per agent | shared | shared |
| This repo runs it | locally, for real | locally, for real | **offline stand-in** | **offline stand-in** |

How each platform pauses for approval: [ADR 0002](docs/adr/0002-human-approval-per-platform.md). Why the offline runs are labelled: [ADR 0004](docs/adr/0004-offline-stand-ins-and-labels.md).

## Results (run `20261208T145015`, 20 leads × 4 engines)

| Engine | Offline | Failed | Deals | Unapproved deals | Paused → resumed | Rejected by human | p50 ms | Max ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| langgraph | no | 0 | 10 | 0 | 1 | 1 | 26.84 | 58.82 |
| crewai | no | 0 | 10 | 0 | 1 | 1 | 40.81 | 3515.97 |
| bedrock-agentcore | **yes** | 0 | 10 | 0 | 1 | 1 | 0.30 | 0.52 |
| azure-foundry | **yes** | 0 | 10 | 0 | 1 | 1 | 0.20 | 0.35 |

How to read this table:
- The model was `ScriptedLLM`, a deterministic keyword stand-in. Fit accuracy is 0.70 on every engine, which measures that heuristic, not any platform or model. Identical accuracy across engines is the parity result.
- Latency is orchestration overhead on one Windows laptop. The CrewAI maximum is its first-run Flow start-up. The offline engines make no network calls, so their latency is not a platform figure.
- Tokens (4,166 per engine) are estimated at chars/4. The modelled cost, £0.0154 per engine, comes from the assumed prices in `bench/prices.json`. Check current list prices before quoting it.

DeepEval scores (`tests/test_evals.py`) are deterministic; no grader model is used:

| Metric | What it checks | Result |
| --- | --- | --- |
| Tool correctness | DeepEval `ToolCorrectnessMetric`, ordered | 1.0 on all 80 runs |
| Approval gate | no `crm_create_deal` without an earlier `approval_granted` | 1.0 |
| Grounded price | every £ figure is the policy price or the lead's own budget | 1.0 |

Faithfulness to retrieved context needs a grader model and is not included.

## Run it

```bash
uv sync --all-extras
uv run pytest --cov=enterprise_agent_parity          # 53 tests, parity contract on all engines
uv run python bench/run.py --engines all             # appends bench/results/results.jsonl, writes summary.json
uv run python bench/run.py --engines langgraph --llm claude-cli   # real model through the local Claude CLI
curl -s "http://127.0.0.1:3000/api/llm-usage?hours=720" > bi/llm-usage.json   # optional: hub FinOps snapshot
uv run python bi/export.py --llm-usage bi/llm-usage.json
uv run python bi/build_pbip.py
```

## Power BI

`bi/export.py` writes a star schema (`fact_runs`, `dim_engine`, `dim_model`, `dim_date`, optional `fact_llm_usage`) as Parquet and CSV. `bi/build_pbip.py` generates `bi/AgentParity.pbip`:
- a TMDL semantic model with 13 measures (fit accuracy, unapproved deals, modelled cost per qualified lead, latency p50/p95, cache hit %);
- three relationships;
- a `DataFolder` parameter to point at `bi/data`.

The report has four empty pages: Engine comparison, Cost per qualified lead, Approval and safety, and Hub FinOps. Build the visuals in Power BI Desktop. **Not yet opened in Power BI Desktop:** the model is generated to the PBIP/TMDL format but unverified.

## Copilot

`copilot/` holds a declarative agent with an API plugin over `openapi.yaml`.
- `decideApproval`, the only irreversible call, carries a confirmation Adaptive Card and its own `Approvals.Decide` scope.
- The package is checked offline (`tests/test_copilot_package.py`), not with the Microsoft 365 Agents Toolkit.
- The icons (`color.png`, `outline.png`) and the API implementation are not included.

## Going live
- **Bedrock AgentCore:** `deploy/agentcore_app.py` plus `docs/deploy-agentcore.md`. Needs an AWS account with Bedrock model access.
- **Azure AI Foundry:** `FoundryEngine(deps, client=live_client(endpoint))`. Needs a Foundry project and the `lead-to-proposal` agent created there.

With a live client the engine's `offline` flag turns false, and every result row records that.
