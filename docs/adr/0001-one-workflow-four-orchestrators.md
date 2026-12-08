# ADR 0001: One workflow, four orchestrators

Status: accepted, 2026-12-08

## Context
Platform comparisons usually compare different prompts, tools and data. Any difference in results is then unexplainable.

## Decision
- The lead-to-proposal steps live once, in `workflow.py`: pure functions from `LeadState` to a new `LeadState`.
- The model, tools and approver are ports (`ports.py`).
- Each engine decides only sequencing, persistence and how a run pauses for a human.
- Every engine returns the same `RunRecord`, and the bench, the DeepEval metrics and Power BI read only that.
- The circuit breaker (`MAX_STEPS`) and the "no deal without approval" rule are enforced in the shared steps, not per engine. An engine cannot opt out.

## Consequences
- The parity tests (`tests/test_engines.py`) run one behaviour contract against all four engines.
- Platform-native features that do not fit the contract are left out on purpose: CrewAI delegation, Foundry built-in tools, AgentCore Code Interpreter. They are noted in the README matrix, not used.
