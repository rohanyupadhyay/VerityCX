"""Execute deterministic read-only queries only after authoritative ownership scoping.

Filters and exact aggregates operate over the entire authorized set before pagination.
At most two bounded sections expose allow-listed facts and explicit coverage limits.
"""

import hashlib
import json
from decimal import Decimal, localcontext

from veritycx.customers.models import CustomerLookup, CustomerRecord, LookupResult
from veritycx.knowledge.models import EvidenceSection


def _authorized(
    records: tuple[CustomerRecord, ...], customer_id: str, request: CustomerLookup
) -> tuple[list[CustomerRecord], int, bool]:
    """Require owner links and validate every supplied account link against its owner."""
    bank = {r.record_id for r in records if r.collection == "accounts" and r.user_id == customer_id}
    credit = {
        r.record_id
        for r in records
        if r.collection == "credit_card_accounts" and r.user_id == customer_id
    }
    result: list[CustomerRecord] = []
    missing_accounts = 0
    incomplete_linkage = False
    for record in records:
        if record.collection != request.collection or record.collection == "applications":
            continue
        owned_accounts = credit if record.account_kind == "credit" else bank
        if record.collection == "bank_transactions":
            if record.account_id not in bank or record.user_id not in {None, customer_id}:
                if record.user_id == customer_id or record.account_id is None:
                    incomplete_linkage = True
                continue
        elif record.user_id != customer_id:
            if record.user_id is None:
                incomplete_linkage = True
            continue
        elif record.account_id is not None and record.account_id not in owned_accounts:
            incomplete_linkage = True
            continue
        elif record.collection == "debit_cards" and record.account_id is None:
            incomplete_linkage = True
            continue
        if request.account_id is not None:
            if record.account_id is None:
                if record.collection == "credit_card_transactions" and _matches(record, request):
                    missing_accounts += 1
                continue
            if record.account_id != request.account_id:
                continue
        result.append(record)
    return result, missing_accounts, incomplete_linkage


def _string(record: CustomerRecord, *names: str) -> str | None:
    """Return the first present approved string for a fixed field precedence."""
    for name in names:
        value = record.value(name)
        if isinstance(value, str):
            return value
    return None


def _matches(record: CustomerRecord, request: CustomerLookup) -> bool:
    """Apply only declared filters, excluding rows that cannot support a requested field."""
    if request.record_id is not None and record.record_id != request.record_id:
        return False
    if request.status is not None:
        status = _string(record, "status", "account_status", "referral_status")
        if status is None or status.casefold() != request.status.casefold():
            return False
    if request.transaction_type is not None:
        transaction_type = _string(record, "type")
        if (
            transaction_type is None
            or transaction_type.casefold() != request.transaction_type.casefold()
        ):
            return False
    if request.start_date is not None or request.end_date is not None:
        date = _string(
            record,
            "transaction_date",
            "payment_date",
            "date",
            "order_date",
            "time_verified",
            "logged_at",
            "submitted_at",
            "date_opened",
            "date_of_account_open",
            "issue_date",
        )
        if date is None:
            return False
        day = date[:10]
        if request.start_date is not None and day < request.start_date:
            return False
        if request.end_date is not None and day > request.end_date:
            return False
    if request.text is not None:
        text = " ".join(
            value
            for name in (
                "merchant_name",
                "description",
                "name",
                "reason",
                "dispute_reason",
                "closure_reason",
                "card_type",
                "credit_card_type",
                "class",
                "level",
            )
            if (value := _string(record, name)) is not None
        )
        if request.text.casefold() not in text.casefold():
            return False
    return True


def _aggregate(records: list[CustomerRecord], request: CustomerLookup) -> dict[str, object]:
    """Sum exact decimals by source currency, never infer currency or mix denominations."""
    if request.aggregate != "sum":
        return {}
    amount_field = {
        "accounts": "current_holdings",
        "credit_card_accounts": "current_balance",
        "credit_card_transactions": "transaction_amount",
        "disputes": "partial_refund_amount",
        "credit_limit_increase_requests": "requested_limit",
    }.get(request.collection, "amount")
    grouped: dict[str | None, Decimal] = {}
    missing = 0
    # Source numeric strings are bounded to 100 places/digits; this precision covers
    # every possible sum within the bounded one-MiB source without rounding.
    with localcontext() as context:
        context.prec = 256
        for record in records:
            amount = _string(record, amount_field)
            if amount is None:
                missing += 1
                continue
            currency = _string(record, "currency")
            grouped[currency] = grouped.get(currency, Decimal(0)) + Decimal(amount)
    sums = [
        {"currency": currency, "sum": format(total, "f")}
        for currency, total in sorted(grouped.items(), key=lambda pair: pair[0] or "")
    ]
    result: dict[str, object] = {
        "aggregate_field": amount_field,
        "sums_by_currency": sums,
        "amounts_missing": missing,
    }
    if len(sums) == 1 and missing == 0:
        result.update(sums[0])
    else:
        result.update({"sum": None, "currency": None})
    return result


def _json(value: object) -> str:
    """Serialize sanitized facts deterministically for digest binding and bounded output."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _display(record: CustomerRecord) -> dict[str, object]:
    """Render the approved projection with explicit identifiers but without owner discovery."""
    result: dict[str, object] = {"record_id": record.record_id}
    if record.account_id is not None:
        result["account_id"] = record.account_id
    result.update({fact.name: fact.value for fact in record.facts})
    return result


def _bounded_display(
    record: CustomerRecord, budget: int, source_id: str, customer_id: str
) -> tuple[dict[str, object], bool]:
    """Reserve a projection for every page row rather than skipping unshown records."""
    display = _display(record)
    if len(_json(display)) <= budget:
        return display, False
    projected: dict[str, object] = {"record_id": record.record_id, "fields_omitted": True}
    if len(_json(projected)) > budget:
        # Escaped or unusually long IDs may themselves exceed a row's fair share.
        # Keep a scoped opaque reference; a page_size=1 query can expose fuller detail.
        reference = hashlib.sha256(
            _json([source_id, customer_id, record.record_id]).encode()
        ).hexdigest()
        projected = {"record_reference": reference, "fields_omitted": True}
    for key, value in display.items():
        candidate = {**projected, key: value}
        if len(_json(candidate)) <= budget:
            projected[key] = value
    return projected, True


def execute_lookup(
    source_id: str, records: tuple[CustomerRecord, ...], customer_id: str, request: CustomerLookup
) -> LookupResult:
    """Return bounded cited facts for exactly one verified customer's immutable snapshot."""
    scoped, missing_accounts, incomplete_linkage = _authorized(records, customer_id, request)
    matched = sorted(
        (record for record in scoped if _matches(record, request)),
        key=lambda r: (
            _string(
                r,
                "transaction_date",
                "payment_date",
                "date",
                "order_date",
                "time_verified",
                "logged_at",
                "submitted_at",
            )
            or "",
            r.record_id,
        ),
        reverse=True,
    )
    start = (request.page - 1) * request.page_size
    page = matched[start : start + request.page_size]
    notes: list[str] = ["Historical dataset records; no live banking state is implied."]
    if request.collection == "applications":
        notes.append(
            "Customer-specific application status unavailable: "
            "applications cannot be linked by name alone."
        )
    elif not matched:
        notes.append("No matching records in this dataset.")
    if missing_accounts:
        notes.append(
            f"Incomplete account-level coverage: {missing_accounts} selected-customer "
            "credit transactions omitted for missing account IDs; their account cannot be inferred."
        )
    if incomplete_linkage:
        notes.append(
            "Some customer-specific records are unavailable because ownership links are "
            "missing or contradictory; no account or customer links were inferred."
        )
    aggregate = _aggregate(matched, request)
    if aggregate.get("amounts_missing"):
        notes.append(
            "Requested sum unavailable for records without an amount; "
            "per-currency sums cover only supplied amounts."
        )
    # Reserve an equal share of one records section for every row on the requested
    # page. Advancing by page_size is safe only when no row is silently skipped.
    displayed_records: list[dict[str, object]] = []
    omitted_fields = False
    row_budget = (2000 - len(_json({"records": []})) - max(0, len(page) - 1)) // max(1, len(page))
    for record in page:
        display, omitted = _bounded_display(record, row_budget, source_id, customer_id)
        displayed_records.append(display)
        omitted_fields = omitted_fields or omitted
    displayed = len(page)
    if omitted_fields:
        notes.append(
            "Partial evidence: some record facts exceed the evidence budget; "
            "query a record_id or use page_size=1 for more detail. "
            "Every requested page row is shown."
        )
    next_page = (
        request.page + 1
        if start + request.page_size < len(matched) and request.page < 100000
        else None
    )
    partial = bool(
        missing_accounts
        or incomplete_linkage
        or request.collection == "applications"
        or omitted_fields
        or start > 0
        or next_page is not None
        or aggregate.get("amounts_missing")
    )
    coverage: dict[str, object] = {
        "collection": request.collection,
        "total_count": len(matched),
        "displayed_count": displayed,
        "page": request.page,
        "page_size": request.page_size,
        "next_page": next_page,
        "partial": partial,
        "notes": notes,
        **aggregate,
    }
    # Bound aggregate metadata separately so many source currencies cannot consume
    # the records section or change which rows are reachable by the next page.
    if len(_json(coverage)) > 2000:
        coverage["sums_by_currency"] = []
        coverage["sum"] = None
        coverage["partial"] = True
        notes.append("Aggregate details exceed evidence budget; narrow the query.")
        partial = True
    contents = [_json(coverage)]
    if displayed_records:
        contents.append(_json({"records": displayed_records}))
    reference = hashlib.sha256(
        (source_id + "\0" + customer_id + "\0" + request.model_dump_json()).encode()
    ).hexdigest()
    sections = tuple(
        EvidenceSection(
            corpus_version=source_id,
            document_id=f"customer-query-{reference}",
            section_id=f"customer-{reference}-{index}",
            section_hash=hashlib.sha256(value.encode()).hexdigest(),
            title=f"Selected customer {request.collection.replace('_', ' ')}",
            content=value,
            source_kind="customer",
        )
        for index, value in enumerate(contents)
    )
    return LookupResult(
        sections=sections,
        total_count=len(matched),
        displayed_count=displayed,
        next_page=next_page,
        partial=partial,
    )
