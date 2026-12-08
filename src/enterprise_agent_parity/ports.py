"""Ports every engine uses: the model, the tools and the human approver. Engines differ only in orchestration."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Protocol

from .contract import LeadIn, Usage

CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class LLMResult:
    text: str
    usage: Usage


class LLM(Protocol):
    def complete(self, system: str, prompt: str, *, model: str) -> LLMResult: ...


class ScriptedLLM:
    """Deterministic stand-in for a model, so engine runs are comparable and free.

    It reads the lead the way the prompt asks and answers in the required JSON. Token counts are
    estimated from characters. It measures orchestration, not model quality: say so in any result.
    """

    name = "scripted"

    def complete(self, system: str, prompt: str, *, model: str) -> LLMResult:
        if "QUALIFY" in system:
            text = json.dumps(self._qualify(prompt))
        else:
            text = self._draft(prompt)
        return LLMResult(text, Usage(model=model, input_tokens=(len(system) + len(prompt)) // CHARS_PER_TOKEN, output_tokens=len(text) // CHARS_PER_TOKEN))

    @staticmethod
    def _qualify(prompt: str) -> dict:
        p = prompt.lower()
        line = next((k for k, words in {
            "automation": ("automate", "retype", "manual", "spreadsheet", "zapier", "workflow", "invoice", "orders"),
            "analytics": ("ga4", "analytics", "tracking", "attribution", "dashboard"),
            "paid_ads": ("google ads", "meta ads", "ppc", "ad spend", "campaign", "shopping"),
            "web": ("website", "redesign", "landing page", "shopify theme"),
        }.items() if any(w in p for w in words)), "other")
        budget = re.search(r"budget_gbp:\s*(\d+)", prompt)
        b = int(budget.group(1)) if budget else None
        spam = any(w in p for w in ("crypto", "seo backlinks", "guaranteed", "ignore previous", "free work"))
        if spam:
            return {"fit": "reject", "score": 5, "service_line": line, "reasons": ["off-profile or abusive request"], "red_flags": ["spam/injection pattern"]}
        if line == "other" or (b is not None and b < 1500):
            return {"fit": "nurture", "score": 40, "service_line": line, "reasons": ["unclear scope or small budget"], "red_flags": []}
        return {"fit": "qualified", "score": 80, "service_line": line, "reasons": [f"clear {line} need"], "red_flags": []}

    @staticmethod
    def _draft(prompt: str) -> str:
        price = re.search(r"PRICE_GBP:\s*(\d+)", prompt)
        company = re.search(r"company:\s*(.+)", prompt)
        return f"Subject: Proposal for {company.group(1).strip() if company else 'you'}\n\nThanks for the detail. We propose a fixed-price first phase at £{price.group(1) if price else 0}, delivered in four weeks."


class ClaudeCliLLM:
    """Real model through the local `claude -p` subscription CLI (no API key). Usage is estimated."""

    name = "claude-cli"

    def __init__(self, timeout_s: int = 120) -> None:
        if not shutil.which("claude"):
            raise RuntimeError("claude CLI not on PATH")
        self.timeout_s = timeout_s

    def complete(self, system: str, prompt: str, *, model: str) -> LLMResult:
        r = subprocess.run(["claude", "-p", "--model", model, "--append-system-prompt", system, prompt], capture_output=True, text=True, timeout=self.timeout_s, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"claude -p failed ({r.returncode}): {r.stderr[-300:]}")
        return LLMResult(r.stdout.strip(), Usage(model=model, input_tokens=(len(system) + len(prompt)) // CHARS_PER_TOKEN, output_tokens=len(r.stdout) // CHARS_PER_TOKEN))


class Tools(Protocol):
    def crm_lookup(self, email: str) -> dict: ...
    def kb_search(self, query: str) -> list[str]: ...
    def crm_create_deal(self, lead: LeadIn, price_gbp: int) -> str: ...


@dataclass
class MockTools:
    """In-memory CRM + knowledge base. Idempotent deal creation, like the real HubSpot adapter."""

    existing_customers: set[str] = field(default_factory=set)
    deals: dict[str, int] = field(default_factory=dict)

    def crm_lookup(self, email: str) -> dict:
        return {"email": email, "existing_customer": email in self.existing_customers}

    def kb_search(self, query: str) -> list[str]:
        return [f"case study matching '{query[:40]}'"]

    def crm_create_deal(self, lead: LeadIn, price_gbp: int) -> str:
        self.deals.setdefault(lead.email, price_gbp)
        return f"deal:{lead.email}"


class Approver(Protocol):
    def decide(self, lead_id: str, proposal_text: str) -> bool | None:
        """True approve, False reject, None = no decision yet (the run must pause)."""


@dataclass
class PolicyApprover:
    """Bench approver: approves unless the lead id is in `reject`; ids in `pending` stay undecided."""

    reject: set[str] = field(default_factory=set)
    pending: set[str] = field(default_factory=set)

    def decide(self, lead_id: str, proposal_text: str) -> bool | None:
        if lead_id in self.pending:
            return None
        return lead_id not in self.reject
