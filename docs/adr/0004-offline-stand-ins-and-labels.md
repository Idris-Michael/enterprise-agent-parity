# ADR 0004: Offline stand-ins, labelled in every result

Status: accepted, 2026-12-08

## Context
Live Bedrock AgentCore and Azure AI Foundry runs need cloud accounts this repo does not have yet.

## Decision
- **Local clients:** `LocalAgentCoreClient` and `LocalResponsesClient` take the same request and return the same response shape as the boto3 and Azure SDK calls. They run the same shared steps.
- **Labelling:** every engine has an `offline` flag. It is copied into each bench row, `summary.json` and `dim_engine` in Power BI. No offline number is presented as a platform measurement.
- **Model:** `ScriptedLLM` stands in for the model by default. Bench latency is then orchestration overhead, tokens are estimated (chars/4), and cost is modelled from `bench/prices.json`. The README says this wherever numbers appear.
- **Live adapters:** `live_client(...)` and `BedrockConverseLLM` are written against the SDKs but marked untested and excluded from coverage.

## Consequences
- Parity tests prove behaviour (pause, resume, reject, step cap, no unapproved deal), not platform performance.
- Swapping to live clients is a constructor argument, with no change to the engine code.
