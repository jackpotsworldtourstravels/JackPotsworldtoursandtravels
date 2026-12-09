"""Schemas for the DEMO Loyalty & Rewards programme (Feature 3).

``is_demo`` rides on the summary so the client always labels the points as demo
with no monetary value. The earn request carries only a plain amount — never a
price, never a payment instruction."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field


class RewardPreview(BaseModel):
    title: str
    points: int
    can_redeem: bool


class LoyaltySummary(BaseModel):
    is_demo: bool = True
    member_since: dt.datetime
    points_balance: int
    lifetime_points: int
    tier: str
    next_tier: str | None = None
    points_to_next: int = 0
    progress_pct: int = 0
    earn_per_100: int
    rewards: list[RewardPreview] = Field(default_factory=list)


class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    entry_id: int
    delta: int
    kind: str
    description: str
    reference: str | None = None
    balance_after: int
    created_at: dt.datetime


class LoyaltyHistory(BaseModel):
    is_demo: bool = True
    count: int = 0
    entries: list[LedgerEntryOut] = Field(default_factory=list)


class SimulateEarnRequest(BaseModel):
    #: A hypothetical eligible booking amount in INR — a plain number for the
    #: demo, not a price or a payment. Bounded to keep the demo sane.
    amount_inr: int = Field(ge=0, le=10_000_000)
    reference: str | None = Field(default=None, max_length=60)
