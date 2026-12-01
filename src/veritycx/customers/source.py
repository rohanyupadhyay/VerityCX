"""Load only fixed, verified customer sources and discard non-approved fields.

Official reads validate the reviewed Git origin, tag, pin and database bytes without
acquisition or evaluation-task reads. Synthetic data is separately project-authored.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from veritycx.conversations.models import reject_constant, unique_object
from veritycx.customers.models import (
    Collection,
    CustomerFact,
    CustomerLookup,
    CustomerRecord,
    CustomerSummary,
    LookupResult,
)
from veritycx.data_sources.tau3 import Tau3OperationError, load_tau3_config, resolve_tau3_paths
from veritycx.policy.sources import SourceError, verified_bytes
from veritycx.service.configuration import PROJECT_ROOT as PROJECT_ROOT

ErrorCategory = Literal[
    "customer_source_unavailable",
    "customer_source_changed",
    "invalid_customer_source",
    "unknown_customer",
]

# Only these source envelopes are accepted. Each row crosses a closed field projection.
_COLLECTIONS: dict[str, tuple[Collection, str]] = {
    "users": ("profile", "user_id"),
    "accounts": ("accounts", "account_id"),
    "debit_cards": ("debit_cards", "card_id"),
    "credit_card_accounts": ("credit_card_accounts", "account_id"),
    "bank_account_transaction_history": ("bank_transactions", "transaction_id"),
    "credit_card_transaction_history": ("credit_card_transactions", "transaction_id"),
    "payment_history": ("payments", "payment_id"),
    "transaction_disputes": ("disputes", "dispute_id"),
    "credit_card_orders": ("card_orders", "order_id"),
    "debit_card_orders": ("card_orders", "order_id"),
    "referrals": ("referrals", "referral_id"),
    "verification_history": ("verification", ""),
    "credit_card_closure_reasons": ("closures", "record_id"),
    "credit_card_applications": ("applications", "application_id"),
    "cash_back_disputes": ("cash_back_disputes", "dispute_id"),
    "credit_card_account_flags": ("credit_card_account_flags", "record_id"),
    "credit_limit_increase_requests": ("credit_limit_increase_requests", "request_id"),
}
_FIELDS: dict[Collection, frozenset[str]] = {
    "profile": frozenset(
        {"name", "address", "email", "phone_number", "date_of_birth", "rho_bank_plus_subscription"}
    ),
    "accounts": frozenset(
        {"class", "level", "date_opened", "status", "current_holdings", "currency"}
    ),
    "debit_cards": frozenset(
        {
            "cardholder_name",
            "last_4_digits",
            "status",
            "issue_date",
            "expiration_date",
            "issue_reason",
        }
    ),
    "credit_card_accounts": frozenset(
        {
            "card_type",
            "status",
            "date_of_account_open",
            "current_balance",
            "reward_points",
            "credit_limit",
            "account_status",
            "past_due_amount",
            "currency",
        }
    ),
    "bank_transactions": frozenset({"date", "description", "amount", "type", "status", "currency"}),
    "credit_card_transactions": frozenset(
        {
            "credit_card_type",
            "merchant_name",
            "transaction_amount",
            "transaction_date",
            "category",
            "status",
            "rewards_earned",
            "currency",
            "type",
        }
    ),
    "payments": frozenset({"payment_date", "amount", "status", "currency"}),
    "disputes": frozenset(
        {
            "transaction_id",
            "card_action",
            "card_last_4_digits",
            "contacted_merchant",
            "purchase_date",
            "issue_noticed_date",
            "dispute_reason",
            "resolution_requested",
            "partial_refund_amount",
            "eligible_for_provisional_credit",
            "provisional_credit_given",
            "submitted_at",
            "status",
        }
    ),
    "card_orders": frozenset(
        {
            "shipping_address",
            "reason",
            "expedited_shipping",
            "order_date",
            "expected_delivery",
            "status",
        }
    ),
    "referrals": frozenset({"referred_account_type", "referral_status", "date"}),
    "verification": frozenset(
        {"name", "address", "email", "phone_number", "date_of_birth", "time_verified"}
    ),
    "closures": frozenset({"closure_reason", "logged_at", "status"}),
    "applications": frozenset({"card_type", "status", "date"}),
    "cash_back_disputes": frozenset({"transaction_id", "status", "amount", "currency", "date"}),
    "credit_card_account_flags": frozenset({"flag", "reason", "status", "date"}),
    "credit_limit_increase_requests": frozenset({"requested_limit", "status", "date", "currency"}),
}
_BOOL_FIELDS = frozenset(
    {
        "rho_bank_plus_subscription",
        "contacted_merchant",
        "eligible_for_provisional_credit",
        "provisional_credit_given",
        "expedited_shipping",
    }
)
_MONEY_FIELDS = frozenset(
    {
        "amount",
        "transaction_amount",
        "current_holdings",
        "current_balance",
        "credit_limit",
        "past_due_amount",
        "partial_refund_amount",
        "requested_limit",
    }
)
_DATE_FIELDS = frozenset(
    {
        "date",
        "date_opened",
        "date_of_account_open",
        "date_of_birth",
        "issue_date",
        "expiration_date",
        "transaction_date",
        "payment_date",
        "purchase_date",
        "issue_noticed_date",
        "order_date",
        "expected_delivery",
        "time_verified",
        "logged_at",
        "submitted_at",
    }
)


class CustomerDataError(ValueError):
    """Expose only a fixed failure category; source bodies and paths never escape."""

    category: ErrorCategory

    def __init__(self, category: ErrorCategory) -> None:
        """Construct a safe adapter error from a declared fixed category."""
        self.category = category
        super().__init__(category)


@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    """Keep validated immutable records attached to the exact captured source bytes."""

    source_id: str
    customers: tuple[CustomerSummary, ...]
    _records: tuple[CustomerRecord, ...]

    def customer(self, id: str) -> CustomerSummary:
        """Resolve a selected persona or fail without reflecting the supplied identifier."""
        for customer in self.customers:
            if customer.id == id:
                return customer
        raise CustomerDataError("unknown_customer")

    def lookup(self, customer_id: str, request: CustomerLookup) -> LookupResult:
        """Execute only within this snapshot's selected customer's authoritative links."""
        from veritycx.customers.lookup import execute_lookup

        self.customer(customer_id)
        return execute_lookup(self.source_id, self._records, customer_id, request)


def _mapping(value: object) -> dict[str, object]:
    """Validate an external JSON object into a string-keyed boundary dictionary."""
    if not isinstance(value, dict):
        raise CustomerDataError("invalid_customer_source")
    result: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise CustomerDataError("invalid_customer_source")
        result[key] = item
    return result


def _link(row: dict[str, object], key: str) -> str | None:
    """Reject malformed owner/identifier links instead of broadening their scope."""
    value = row.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value or len(value) > 200:
        raise CustomerDataError("invalid_customer_source")
    return value


def _fact(name: str, value: object) -> CustomerFact:
    """Validate approved scalar types and exact decimal values at the adapter boundary."""
    if value is None:
        return CustomerFact(name=name, value=None)
    if name in _BOOL_FIELDS:
        if not isinstance(value, bool):
            raise CustomerDataError("invalid_customer_source")
        return CustomerFact(name=name, value=value)
    if name in _MONEY_FIELDS:
        number, _ = _money(value)
        return CustomerFact(name=name, value=str(number))
    if not isinstance(value, str) or len(value) > 10000:
        raise CustomerDataError("invalid_customer_source")
    if name in {"last_4_digits", "card_last_4_digits"} and re.fullmatch(r"[0-9]{4}", value) is None:
        raise CustomerDataError("invalid_customer_source")
    if name == "currency" and (not value.strip() or len(value) > 20):
        raise CustomerDataError("invalid_customer_source")
    if name in _DATE_FIELDS:
        try:
            day = (
                datetime.strptime(value[:10], "%m/%d/%Y").date()
                if "/" in value[:10]
                else date.fromisoformat(value[:10])
            )
        except ValueError:
            raise CustomerDataError("invalid_customer_source") from None
        value = day.isoformat() + value[10:]
    return CustomerFact(name=name, value=value)


def _money(value: object) -> tuple[Decimal, str | None]:
    """Parse exact source numbers and explicit symbols without inferring a currency code."""
    if isinstance(value, bool) or not isinstance(value, str | int | Decimal):
        raise CustomerDataError("invalid_customer_source")
    if len(str(value)) > 100:
        raise CustomerDataError("invalid_customer_source")
    symbol: str | None = None
    number_text = str(value)
    if isinstance(value, str):
        formatted = re.fullmatch(
            r"(-?)([$€£])?((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)",
            value,
        )
        if formatted is not None:
            symbol = formatted.group(2)
            number_text = formatted.group(1) + formatted.group(3).replace(",", "")
    try:
        number = Decimal(number_text)
    except ArithmeticError:
        raise CustomerDataError("invalid_customer_source") from None
    exponent = number.as_tuple().exponent
    if (
        not number.is_finite()
        or abs(number.adjusted()) > 100
        or len(number.as_tuple().digits) > 100
        or not isinstance(exponent, int)
        or abs(exponent) > 100
    ):
        raise CustomerDataError("invalid_customer_source")
    return number, symbol


def _summary(record: CustomerRecord) -> CustomerSummary:
    """Require an explicit source name for every persona directory entry."""
    name = record.value("name")
    if not isinstance(name, str):
        raise CustomerDataError("invalid_customer_source")
    return CustomerSummary(id=record.record_id, name=name)


def _record(
    source: str, collection: Collection, id_field: str, key: str, row: dict[str, object]
) -> CustomerRecord:
    """Project a known row, discarding CVVs and every non-approved source field."""
    if not key or len(key) > 200 or (id_field and _link(row, id_field) != key):
        raise CustomerDataError("invalid_customer_source")
    owner = _link(row, "referrer_id" if collection == "referrals" else "user_id")
    account = _link(row, "account_id")
    credit_account = _link(row, "credit_card_account_id")
    if account is not None and credit_account is not None:
        raise CustomerDataError("invalid_customer_source")
    kind: Literal["bank", "credit"] | None = None
    if credit_account is not None or collection == "credit_card_accounts":
        kind = "credit"
    elif account is not None:
        kind = "bank"
    # A credit transaction account_id is a credit link if future pinned rows supply it.
    if collection == "credit_card_transactions" and account is not None:
        kind = "credit"
    if source == "debit_card_orders":
        kind = "bank"
    facts = tuple(_fact(name, row[name]) for name in sorted(_FIELDS[collection]) if name in row)
    symbols = {
        symbol
        for name in _MONEY_FIELDS & _FIELDS[collection]
        if name in row and row[name] is not None
        if (symbol := _money(row[name])[1]) is not None
    }
    if len(symbols) > 1:
        raise CustomerDataError("invalid_customer_source")
    if symbols and row.get("currency") is None:
        facts = (
            *(fact for fact in facts if fact.name != "currency"),
            CustomerFact(name="currency", value=next(iter(symbols))),
        )
    return CustomerRecord(
        collection=collection,
        record_id=key,
        user_id=owner,
        account_id=credit_account or account,
        account_kind=kind,
        facts=facts,
    )


def _parse(raw: bytes, source_id: str) -> CustomerSnapshot:
    """Require known complete collection envelopes and immutable supported record shapes."""
    try:
        parsed: object = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
            parse_float=Decimal,
        )
        root = _mapping(parsed)
        if set(root) != set(_COLLECTIONS):
            raise CustomerDataError("invalid_customer_source")
        records: list[CustomerRecord] = []
        for source, (collection, id_field) in _COLLECTIONS.items():
            envelope = _mapping(root[source])
            if set(envelope) != {"data", "notes"} or not isinstance(envelope["notes"], str):
                raise CustomerDataError("invalid_customer_source")
            rows = _mapping(envelope["data"])
            for key, raw_row in rows.items():
                records.append(_record(source, collection, id_field, key, _mapping(raw_row)))
        customers = tuple(
            sorted(
                (_summary(r) for r in records if r.collection == "profile"),
                key=lambda c: (c.name.casefold(), c.id),
            )
        )
        if not customers:
            raise CustomerDataError("invalid_customer_source")
        return CustomerSnapshot(source_id, customers, tuple(records))
    except (ValueError, UnicodeError, ValidationError, RecursionError, ArithmeticError):
        raise CustomerDataError("invalid_customer_source") from None


def _git(checkout: Path, *arguments: str) -> str:
    """Run a fixed read-only Git query with inherited Git overrides disabled."""
    executable = shutil.which("git")
    if executable is None:
        raise CustomerDataError("customer_source_unavailable")
    environment = {
        key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")
    }
    environment.update(
        {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0"}
    )
    try:
        result = subprocess.run(  # noqa: S603 - resolved executable, fixed non-shell queries.
            [executable, "-c", "core.fsmonitor=false", "-C", str(checkout), *arguments],
            capture_output=True,
            check=True,
            text=True,
            timeout=10,
            env=environment,
        )
    except (OSError, subprocess.SubprocessError):
        raise CustomerDataError("customer_source_changed") from None
    return result.stdout.strip()


def _official_bytes() -> tuple[bytes, str]:
    """Verify configured provenance and exact clean pinned blob before returning bytes."""
    config = load_tau3_config(PROJECT_ROOT)
    paths = resolve_tau3_paths(PROJECT_ROOT, config)
    relative = paths.database.relative_to(paths.checkout).as_posix()
    # Check paths before invoking Git so repository/path links are never followed.
    raw = verified_bytes(paths.checkout, relative)
    try:
        metadata = (paths.checkout / ".git").lstat()
    except OSError:
        raise CustomerDataError("customer_source_changed") from None
    if not stat.S_ISDIR(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
        raise CustomerDataError("customer_source_changed")
    expected = config.upstream.commit_sha
    if (
        Path(_git(paths.checkout, "rev-parse", "--show-toplevel")).resolve()
        != paths.checkout.resolve()
        or _git(paths.checkout, "rev-parse", "HEAD") != expected
        or _git(paths.checkout, "rev-parse", f"refs/tags/{config.upstream.tag}^{{commit}}")
        != expected
        or _git(paths.checkout, "config", "--get-all", "remote.origin.url")
        != config.upstream.repository_url
        or _git(paths.checkout, "status", "--porcelain", "--untracked-files=all", "--", relative)
    ):
        raise CustomerDataError("customer_source_changed")
    # Compare with the pinned blob even when assume-unchanged hides worktree edits.
    blob = hashlib.sha1(
        b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw, usedforsecurity=False
    ).hexdigest()
    if _git(paths.checkout, "rev-parse", f"{expected}:{relative}") != blob:
        raise CustomerDataError("customer_source_changed")
    if (
        raw != verified_bytes(paths.checkout, relative)
        or _git(paths.checkout, "rev-parse", "HEAD") != expected
    ):
        raise CustomerDataError("customer_source_changed")
    return raw, expected


def load_customers(mode: Literal["synthetic", "official"]) -> CustomerSnapshot:
    """Read only the fixed requested mode, never download, repair or fall back.

    Callers compare source_id with the conversation binding before using lookup evidence.
    A snapshot remains a frozen view; a later load revalidates the source and its identity.
    """
    try:
        if mode == "synthetic":
            raw = verified_bytes(PROJECT_ROOT, "tests/support/fixtures/customers.json")
            pin = "authored-v1"
        elif mode == "official":
            raw, pin = _official_bytes()
        else:
            raise CustomerDataError("invalid_customer_source")
        digest = hashlib.sha256(mode.encode() + b"\0" + pin.encode() + b"\0" + raw).hexdigest()
        return _parse(raw, f"customer-v1-{digest}")
    except Tau3OperationError:
        raise CustomerDataError("customer_source_unavailable") from None
    except SourceError as error:
        category: ErrorCategory = (
            "customer_source_changed"
            if str(error) == "corpus_changed"
            else "invalid_customer_source"
        )
        raise CustomerDataError(category) from None
