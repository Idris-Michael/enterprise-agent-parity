# ADR 0002: Human approval uses each platform's own pause

Status: accepted, 2026-12-08

## Decision
| Engine | Pause | Resume |
| --- | --- | --- |
| LangGraph | `interrupt()` inside the approval node; checkpoint in SQLite | `invoke(Command(resume=decision))` on the same `thread_id` |
| CrewAI | Flow router returns `paused`; state saved with `SQLiteFlowPersistence` | load state, set the decision, `kickoff()` routes to `act` |
| Bedrock AgentCore | entrypoint returns `awaiting_approval` | second invoke with `{"decision": ...}` on the same `runtimeSessionId` |
| Azure AI Foundry | the agent calls the `request_approval` function tool | `function_call_output` with `previous_response_id` |
| Copilot (front end) | `confirmation` Adaptive Card on `decideApproval` | user confirms; API also checks the `Approvals.Decide` scope |

## Rules for every engine
- `act` refuses unless `approved is True`, because the check is in the shared step. A resume must continue the paused run, not restart it. The test asserts `crm_lookup` ran exactly once.
- Rejection is a final state (`rejected_by_approver`), not an error.

## Trade-offs
- LangGraph and CrewAI checkpoints survive a process restart, because they live in SQLite.
- The offline AgentCore stand-in keeps sessions in memory. The deployed form must use AgentCore Memory or DynamoDB for long waits; see `docs/deploy-agentcore.md`.
