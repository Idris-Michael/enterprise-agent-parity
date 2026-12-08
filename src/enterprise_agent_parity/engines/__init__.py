"""Engine registry. CrewAI is imported lazily: it is slow to import and pulls telemetry settings."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .base import Engine, EngineDeps


def _langgraph(deps: EngineDeps, **kw: Any) -> Engine:
    from .langgraph_engine import LangGraphEngine

    return LangGraphEngine(deps, **kw)


def _crewai(deps: EngineDeps, **kw: Any) -> Engine:
    from .crewai_engine import CrewAIEngine

    return CrewAIEngine(deps, **kw)


def _bedrock(deps: EngineDeps, **kw: Any) -> Engine:
    from .bedrock_engine import BedrockAgentCoreEngine

    return BedrockAgentCoreEngine(deps, **kw)


def _foundry(deps: EngineDeps, **kw: Any) -> Engine:
    from .foundry_engine import FoundryEngine

    return FoundryEngine(deps, **kw)


ENGINES: dict[str, Callable[..., Engine]] = {
    "langgraph": _langgraph,
    "crewai": _crewai,
    "bedrock-agentcore": _bedrock,
    "azure-foundry": _foundry,
}

# What each platform uses for state, pause and identity: the README matrix and dim_engine read this.
PLATFORM = {
    "langgraph": {"vendor": "LangChain (OSS)", "state": "SqliteSaver / PostgresSaver checkpoint", "hitl": "interrupt() + Command(resume)", "identity": "your app's"},
    "crewai": {"vendor": "CrewAI (OSS)", "state": "Flow state + SQLiteFlowPersistence", "hitl": "router gate + persisted flow state", "identity": "your app's"},
    "bedrock-agentcore": {"vendor": "AWS", "state": "AgentCore Runtime session (runtimeSessionId)", "hitl": "return awaiting_approval, continue same session", "identity": "IAM / AgentCore Identity"},
    "azure-foundry": {"vendor": "Microsoft", "state": "Responses chain (previous_response_id)", "hitl": "function_call -> function_call_output", "identity": "Entra ID"},
}

__all__ = ["ENGINES", "PLATFORM", "Engine", "EngineDeps"]
