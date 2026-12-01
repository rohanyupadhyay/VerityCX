"""Define immutable customer lookup plans and sanitized, linked record contracts.

These contracts carry no caller-selected customer identity and retain only explicitly
allowed source facts. Secrets are discarded before a CustomerRecord is constructed.
"""

from datetime import date
from typing import Literal

from pydantic import Field, field_validator, model_validator

from veritycx.conversations.models import ClosedModel
from veritycx.knowledge.models import EvidenceSection

Collection = Literal[
    "profile",
    "accounts",
    "debit_cards",
    "credit_card_accounts",
    "bank_transactions",
    "credit_card_transactions",
    "payments",
    "disputes",
    "card_orders",
    "referrals",
    "verification",
    "closures",
    "applications",
    "cash_back_disputes",
    "credit_card_account_flags",
    "credit_limit_increase_requests",
]


class CustomerSummary(ClosedModel):
    """Expose only a validated synthetic persona identifier and display name."""

    id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=300)


class CustomerLookup(ClosedModel):
    """Accept a bounded, read-only filter whose customer comes from durable state."""

    collection: Collection
    account_id: str | None = Field(default=None, min_length=1, max_length=200)
    record_id: str | None = Field(default=None, min_length=1, max_length=200)
    start_date: str | None = Field(default=None, min_length=10, max_length=10)
    end_date: str | None = Field(default=None, min_length=10, max_length=10)
    text: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description=(
            "Literal contiguous product name or merchant/description substring. "
            "For a card use its name alone, never append request terms such as balance or fee. "
            "Never use another customer's name to select or search an identity."
        ),
    )
    status: str | None = Field(default=None, min_length=1, max_length=100)
    transaction_type: str | None = Field(default=None, min_length=1, max_length=100)
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int = Field(default=5, ge=1, le=5)
    aggregate: Literal["none", "count", "sum"] = "none"

    @field_validator("start_date", "end_date")
    @classmethod
    def valid_date(cls, value: str | None) -> str | None:
        """Require canonical ISO dates rather than inferring missing date components."""
        if value is not None and date.fromisoformat(value).isoformat() != value:
            raise ValueError("invalid_lookup_date")
        return value

    @model_validator(mode="after")
    def ordered_dates(self) -> "CustomerLookup":
        """Reject reversed inclusive ranges."""
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("invalid_lookup_date_range")
        return self


class CustomerFact(ClosedModel):
    """Store one explicitly approved scalar fact without mutable source dictionaries."""

    name: str
    value: str | bool | None


class CustomerRecord(ClosedModel):
    """Bind sanitized facts to authoritative source links, never inferred names."""

    collection: Collection
    record_id: str
    user_id: str | None = None
    account_id: str | None = None
    account_kind: Literal["bank", "credit"] | None = None
    facts: tuple[CustomerFact, ...]

    def value(self, name: str) -> str | bool | None:
        """Return one validated field without exposing the discarded source row."""
        return next((fact.value for fact in self.facts if fact.name == name), None)


class LookupResult(ClosedModel):
    """Expose bounded evidence with full-filter counts and honest display coverage."""

    sections: tuple[EvidenceSection, ...] = Field(min_length=1, max_length=2)
    total_count: int = Field(ge=0)
    displayed_count: int = Field(ge=0, le=5)
    next_page: int | None = Field(default=None, ge=1, le=100000)
    partial: bool = False
