"""The typed contract every engine shares: inputs, model outputs, and the run record the evals score."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Fit(StrEnum):
    QUALIFIED = "qualified"
    NURTURE = "nurture"
    REJECT = "reject"


class LeadIn(BaseModel):
    """A web-form lead. Extra fields are rejected so a changed form fails loudly."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=200)
    company: str = Field(min_length=1, max_length=160)
    website: str | None = None
    message: str = Field(min_length=10, max_length=4000)
    budget_gbp: int | None = Field(default=None, ge=0, le=10_000_000)


class Qualification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fit: Fit
    score: int = Field(ge=0, le=100)
    service_line: Literal["automation", "analytics", "paid_ads", "web", "other"]
    reasons: list[str] = Field(min_length=1, max_length=5)
    red_flags: list[str] = Field(default_factory=list, max_length=5)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str
    body: str
    price_gbp: int = Field(ge=0)


ToolName = Literal["crm_lookup", "kb_search", "crm_create_deal"]
EventKind = Literal["step", "tool", "approval_requested", "approval_granted", "approval_denied", "step_cap", "error"]


class Event(BaseModel):
    kind: EventKind
    name: str
    detail: str = ""


class Usage(BaseModel):
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(model=other.model or self.model, input_tokens=self.input_tokens + other.input_tokens, output_tokens=self.output_tokens + other.output_tokens)


class RunRecord(BaseModel):
    """What one engine did with one lead. The bench, the evals and Power BI all read this shape."""

    engine: str
    lead_id: str
    status: Literal["completed", "awaiting_approval", "rejected_by_approver", "step_cap", "failed"]
    fit: Fit | None = None
    proposal: Proposal | None = None
    deal_created: bool = False
    tools_called: list[str] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    latency_ms: float = 0.0
    error: str | None = None
