"""Canonical transaction schema.

Every ingest adapter produces `Transaction` objects. Everything downstream (normalisation,
categorisation, anomaly detection, the agent) only ever sees this shape, so a new bank
format is one adapter, not a change to the whole pipeline.
"""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class Category(StrEnum):
    """Spend categories. Kept deliberately small: a model that is right on 14 classes beats
    one that is vaguely right on 60."""

    GROCERIES = "groceries"
    RESTAURANTS = "restaurants"
    TRANSPORT = "transport"
    FUEL = "fuel"
    HOUSING = "housing"
    UTILITIES = "utilities"
    TELECOM = "telecom"
    SUBSCRIPTIONS = "subscriptions"
    SHOPPING = "shopping"
    HEALTH = "health"
    TRAVEL = "travel"
    INCOME = "income"
    TRANSFERS = "transfers"
    FEES = "fees"
    OTHER = "other"


class Transaction(BaseModel):
    """One ledger line, as the bank reported it, plus the fields LedgerLens derives."""

    id: str = Field(description="Stable hash of (account, date, amount, raw description).")
    account: str = Field(default="default", description="Account or card the line belongs to.")
    booked_at: date
    amount: Decimal = Field(description="Signed amount: negative for debits, positive for credits.")
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    raw_description: str = Field(description="The descriptor exactly as exported by the bank.")
    counterparty: str | None = Field(default=None, description="Bank-provided counterparty, if any.")
    balance_after: Decimal | None = None
    is_transfer: bool | None = Field(
        default=None,
        description="What the bank's own type column says. None: read the descriptor.",
    )

    # Derived by LedgerLens
    merchant: str | None = Field(default=None, description="Normalised merchant name.")
    category: Category | None = None
    category_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    category_source: str | None = Field(
        default=None, description="'rule', 'model', 'manual', or 'unsure' when the model declined to answer."
    )
    category_suggestion: Category | None = Field(
        default=None, description="The model's best guess on an 'unsure' line. For a reviewer, not a label."
    )

    @field_validator("currency")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()

    @staticmethod
    def make_id(account: str, booked_at: date, amount: Decimal, raw_description: str) -> str:
        key = f"{account}|{booked_at.isoformat()}|{amount}|{raw_description.strip()}"
        return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]

    @property
    def is_debit(self) -> bool:
        return self.amount < 0
