"""Deterministic rules applied after the model, identical for every engine."""

from __future__ import annotations

import re

from .contract import Fit, LeadIn, Qualification

MIN_BUDGET_GBP = 1500
BASE_PRICE_GBP = {"automation": 4500, "analytics": 3000, "paid_ads": 2500, "web": 6000, "other": 3500}
MAX_STEPS = 12  # circuit breaker shared by every engine


def apply_policy(lead: LeadIn, q: Qualification) -> Qualification:
    """Code overrides the model where money is concerned: a stated budget under the floor never qualifies."""
    if q.fit is Fit.QUALIFIED and lead.budget_gbp is not None and lead.budget_gbp < MIN_BUDGET_GBP:
        return q.model_copy(update={"fit": Fit.NURTURE, "red_flags": [*q.red_flags, f"budget under £{MIN_BUDGET_GBP}"][:5]})
    return q


def price_for(lead: LeadIn, q: Qualification) -> int:
    base = BASE_PRICE_GBP[q.service_line]
    return min(base, lead.budget_gbp) if lead.budget_gbp else base


_MONEY = re.compile(r"£\s?(\d[\d,]*)")


def money_figures(text: str) -> set[int]:
    return {int(m.replace(",", "")) for m in _MONEY.findall(text)}


def ungrounded_figures(text: str, lead: LeadIn, price: int) -> set[int]:
    """Money figures in a draft that came from neither the lead nor our price: invented numbers."""
    allowed = {price} | ({lead.budget_gbp} if lead.budget_gbp else set())
    return money_figures(text) - allowed
