"""Exercise authored customer records, bounded evidence and fail-closed source validation."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from veritycx.customers import source
from veritycx.customers.models import CustomerLookup
from veritycx.customers.source import CustomerDataError, load_customers
from veritycx.data_sources.tau3 import Tau3Config, Tau3PathConfig, Tau3UpstreamConfig

FIXTURE = Path(__file__).parents[1] / "fixtures" / "customers.json"


def content(customer: str, **filters: object) -> str:
    """Return only evidence published by the actual scoped adapter."""
    request = CustomerLookup.model_validate(filters)
    return "\n".join(
        section.content
        for section in load_customers("synthetic").lookup(customer, request).sections
    )


def test_directory_and_frozen_strict_lookup() -> None:
    """Publish name/ID pairs only and reject plan scope expansion or coercion."""
    snapshot = load_customers("synthetic")
    assert [(c.id, c.name) for c in snapshot.customers] == [
        ("alice", "Alice Example"),
        ("bob", "Bob Example"),
    ]
    assert snapshot.customer("alice").model_dump() == {"id": "alice", "name": "Alice Example"}
    for invalid in (
        {"collection": "arbitrary"},
        {"collection": "accounts", "customer_id": "bob"},
        {"collection": "accounts", "page_size": 6},
        {"collection": "accounts", "page": True},
        {"collection": "accounts", "page": "1"},
        {"collection": "accounts", "start_date": "2025-02-30"},
        {"collection": "accounts", "start_date": "2025-02-01", "end_date": "2025-01-01"},
    ):
        with pytest.raises(ValidationError):
            CustomerLookup.model_validate(invalid)
    with pytest.raises(ValidationError):
        snapshot.customer("alice").name = "changed"
    with pytest.raises(CustomerDataError, match="unknown_customer"):
        snapshot.customer("missing")


def test_ownership_and_sensitive_field_filtering() -> None:
    """Require real owner/account joins and never publish discarded secret fields."""
    accounts = content("alice", collection="accounts")
    assert "alice-bank" in accounts
    assert "bob-bank" not in accounts
    cards = content("alice", collection="debit_cards")
    assert "alice-card" in cards
    for forbidden in (
        "cvv",
        "777",
        "full_card_number",
        "4111111111111111",
        "contradictory-card",
        "bob-card",
    ):
        assert forbidden not in cards
    bank = content("alice", collection="bank_transactions")
    assert "alice-tx-7" in bank
    assert "bob-tx" not in bank
    assert "contradictory-tx" not in bank
    assert "bob-only" not in content("alice", collection="referrals")
    assert "alice-referral" in content("alice", collection="referrals")


def test_full_set_aggregates_filters_and_stable_pages() -> None:
    """Compute exact amounts before pagination over the full authorized filtered set."""
    snapshot = load_customers("synthetic")
    request = CustomerLookup(
        collection="bank_transactions",
        text="Market",
        status="posted",
        transaction_type="purchase",
        start_date="2025-01-01",
        end_date="2025-01-31",
        page_size=2,
        aggregate="sum",
    )
    result = snapshot.lookup("alice", request)
    assert result.total_count == 7
    assert result.displayed_count == 2
    assert result.next_page == 2
    assert result.partial
    assert '"sum":"0.7"' in "".join(s.content for s in result.sections)
    assert '"currency":null' in "".join(s.content for s in result.sections)
    assert len(result.sections) <= 2
    assert all(s.source_kind == "customer" and len(s.content) <= 2000 for s in result.sections)
    assert result == snapshot.lookup("alice", request)
    second = snapshot.lookup("alice", request.model_copy(update={"page": 2}))
    assert second.total_count == 7
    assert second.sections != result.sections
    assert "alice-tx-7" in result.sections[-1].content
    assert "alice-tx-7" not in second.sections[-1].content
    assert '"total_count":7' in result.sections[0].content
    assert '"displayed_count":2' in result.sections[0].content


def test_missing_account_links_and_unlinked_applications() -> None:
    """Keep user-only credit history customer-wide and never join application names."""
    broad = load_customers("synthetic").lookup(
        "alice", CustomerLookup(collection="credit_card_transactions")
    )
    assert broad.total_count == 2
    assert broad.partial
    assert "contradictory" in broad.sections[0].content
    scoped = load_customers("synthetic").lookup(
        "alice", CustomerLookup(collection="credit_card_transactions", account_id="alice-credit")
    )
    assert scoped.total_count == 1
    assert scoped.partial
    assert "missing account" in scoped.sections[0].content
    assert "alice-credit-unlinked" not in "".join(s.content for s in scoped.sections)
    applications = content("alice", collection="applications")
    assert "unavailable" in applications
    assert "name alone" in applications
    assert "application-secret" not in applications
    assert "No matching records" in content("alice", collection="cash_back_disputes")
    assert "bob-bank" not in content("alice", collection="accounts", account_id="bob-bank")


def test_all_supported_collections_and_record_filter() -> None:
    """Every supported category executes deterministically within the selected scope."""
    categories = (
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
    )
    for collection in categories:
        assert content("alice", collection=collection)
    assert "alice-tx-2" not in content(
        "alice", collection="bank_transactions", record_id="alice-tx-1"
    )


def test_source_digest_and_strict_json_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Distinguish changed snapshots and reject malformed input without reflecting data."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    target.write_bytes(FIXTURE.read_bytes())
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    first = load_customers("synthetic")
    target.write_bytes(target.read_bytes() + b"\n")
    assert first.source_id != load_customers("synthetic").source_id
    for raw in (
        b'{"users":{},"users":{}}',
        b'{"password":"do-not-reflect","accounts":NaN}',
        b"[]",
        b"\xff",
    ):
        target.write_bytes(raw)
        with pytest.raises(CustomerDataError, match="invalid_customer_source") as error:
            load_customers("synthetic")
        assert "do-not-reflect" not in str(error.value)
    target.unlink()
    target.symlink_to(FIXTURE)
    with pytest.raises(CustomerDataError):
        load_customers("synthetic")


def test_shape_validation_and_bounded_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject broken envelopes, duplicate identities and unsupported record value types."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    parsed: object = json.loads(FIXTURE.read_bytes())
    assert isinstance(parsed, dict)
    parsed["users"] = {
        "data": {"alice": {"user_id": "another", "name": "Alice Example"}},
        "notes": "authored",
    }
    target.write_text(json.dumps(parsed))
    with pytest.raises(CustomerDataError, match="invalid_customer_source"):
        load_customers("synthetic")
    target.write_bytes(b" " * (1024 * 1024 + 1))
    with pytest.raises(CustomerDataError):
        load_customers("synthetic")


def test_official_missing_source_never_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fail safely without acquiring data or silently substituting authored fixtures."""
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    with pytest.raises(CustomerDataError):
        load_customers("official")


def test_source_dates_and_oversized_facts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Normalize known source date formats and label evidence that omits large facts."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    raw = FIXTURE.read_text().replace('"2025-01-01"', '"01/01/2025"')
    raw = raw.replace('"Market"', '"' + "x" * 3000 + '"')
    target.write_text(raw)
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    snapshot = load_customers("synthetic")
    result = snapshot.lookup(
        "alice",
        CustomerLookup(
            collection="bank_transactions", start_date="2025-01-01", end_date="2025-01-01"
        ),
    )
    assert result.total_count == 1
    assert result.partial
    assert all(len(section.content) <= 2000 for section in result.sections)
    assert "fields_omitted" in "".join(section.content for section in result.sections)
    assert "2025-01-01" in "".join(section.content for section in result.sections)


def test_source_rejects_invalid_dates_and_extreme_decimal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prevent malformed dates and unsafe numeric magnitudes from entering typed state."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    for raw in (
        FIXTURE.read_text().replace('"2025-01-01"', '"02/30/2025"'),
        FIXTURE.read_text().replace('"100.20"', '"1e999999"'),
        FIXTURE.read_text().replace(
            '"last_4_digits": "1111"', '"last_4_digits": "4111111111111111"'
        ),
        FIXTURE.read_text().replace(
            '"amount": 0.1,', '"amount": 0.1, "currency":"' + "X" * 1000 + '",', 1
        ),
    ):
        target.write_text(raw)
        with pytest.raises(CustomerDataError, match="invalid_customer_source"):
            load_customers("synthetic")


def test_source_currency_symbols_and_separate_currency_sums(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Parse explicit formatted source symbols without inventing a currency code."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    raw = FIXTURE.read_text().replace('"2.10"', '"$1,234.10"').replace('"3.20"', '"$0.20"')
    raw = raw.replace('"amount": 0.1,', '"amount": 0.1, "currency":"EUR",', 1)
    target.write_text(raw)
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    snapshot = load_customers("synthetic")
    credit = snapshot.lookup(
        "alice", CustomerLookup(collection="credit_card_transactions", aggregate="sum")
    )
    text = "".join(s.content for s in credit.sections)
    assert '"sum":"1234.30"' in text
    assert '"currency":"$"' in text
    assert "USD" not in text
    bank = snapshot.lookup("alice", CustomerLookup(collection="bank_transactions", aggregate="sum"))
    text = "".join(s.content for s in bank.sections)
    assert '"sum":null' in text
    assert '"currency":"EUR","sum":"0.1"' in text
    assert '"currency":null,"sum":"0.6"' in text


def test_unlinked_rows_are_not_reported_as_complete_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Distinguish unavailable ownership coverage from an entirely empty supported category."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    raw = FIXTURE.read_text().replace(
        '"payment_history": {\n    "data": {},',
        '"payment_history": {\n    "data": {"unlinked-payment":'
        '{"payment_id":"unlinked-payment","amount":"5.00"}},',
    )
    target.write_text(raw)
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    result = load_customers("synthetic").lookup("alice", CustomerLookup(collection="payments"))
    assert result.total_count == 0
    assert result.partial
    assert "unavailable" in result.sections[0].content
    assert "unlinked-payment" not in result.sections[0].content


def test_account_balance_aggregates_name_the_amount_field() -> None:
    """Sum bank holdings and credit balances using explicit collection amount semantics."""
    snapshot = load_customers("synthetic")
    bank = snapshot.lookup("alice", CustomerLookup(collection="accounts", aggregate="sum"))
    credit = snapshot.lookup(
        "alice", CustomerLookup(collection="credit_card_accounts", aggregate="sum")
    )
    assert '"sum":"100.20"' in bank.sections[0].content
    assert '"aggregate_field":"current_holdings"' in bank.sections[0].content
    assert '"sum":"10.00"' in credit.sections[0].content
    assert '"aggregate_field":"current_balance"' in credit.sections[0].content


def test_oversized_pages_keep_every_row_reachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Display every requested row before advancing past its page, even with huge facts."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    raw = FIXTURE.read_text().replace(
        '"description": "Market"', '"description": "' + "x" * 1300 + '"'
    )
    target.write_text(raw)
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    snapshot = load_customers("synthetic")
    seen: set[str] = set()
    page_number: int | None = 1
    while page_number is not None:
        result = snapshot.lookup(
            "alice",
            CustomerLookup(collection="bank_transactions", page=page_number, aggregate="sum"),
        )
        text = "".join(section.content for section in result.sections)
        assert result.displayed_count == (5 if page_number == 1 else 2)
        assert result.total_count == 7
        assert '"sum":"0.7"' in text
        assert len(result.sections) <= 2
        assert all(len(section.content) <= 2000 for section in result.sections)
        assert result.partial
        assert "fields_omitted" in text
        seen.update(f"alice-tx-{i}" for i in range(1, 8) if f"alice-tx-{i}" in text)
        page_number = result.next_page
    assert seen == {f"alice-tx-{i}" for i in range(1, 8)}
    detail = snapshot.lookup(
        "alice", CustomerLookup(collection="bank_transactions", record_id="alice-tx-1", page_size=1)
    )
    assert "x" * 1300 in "".join(section.content for section in detail.sections)


def test_escaped_record_ids_keep_scoped_references_within_page_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retain an opaque row reference when an escaped identifier exceeds its budget."""
    target = tmp_path / "tests" / "support" / "fixtures" / "customers.json"
    target.parent.mkdir(parents=True)
    raw = FIXTURE.read_text()
    for index in range(1, 8):
        raw = raw.replace(json.dumps(f"alice-tx-{index}"), json.dumps("\x01" * 195 + str(index)))
    target.write_text(raw)
    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    result = load_customers("synthetic").lookup(
        "alice", CustomerLookup(collection="bank_transactions")
    )
    assert result.displayed_count == 5
    assert result.next_page == 2
    assert result.sections[-1].content.count('"record_reference":') == 5
    assert result.partial
    assert all(len(section.content) <= 2000 for section in result.sections)


def _git(directory: Path, *arguments: str) -> str:
    """Run local fixture Git commands without a network remote or shell."""
    executable = shutil.which("git")
    assert executable is not None
    return subprocess.run(  # noqa: S603 - local authored fixture, no shell or acquisition.
        [executable, "-C", str(directory), *arguments],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()


def _official_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a standalone local source from authored rows; never acquire upstream data."""
    checkout = tmp_path / ".cache" / "source"
    checkout.mkdir(parents=True)
    target = checkout / "db.json"
    target.write_bytes(FIXTURE.read_bytes())
    _git(checkout, "init")
    _git(checkout, "config", "user.email", "fixture@example.invalid")
    _git(checkout, "config", "user.name", "Fixture")
    _git(checkout, "config", "remote.origin.url", "https://example.invalid/reviewed.git")
    _git(checkout, "add", "db.json")
    _git(checkout, "commit", "-m", "Authored customer fixture")
    _git(checkout, "tag", "reviewed")
    config = Tau3Config(
        1,
        Tau3UpstreamConfig(
            "https://example.invalid/reviewed.git",
            "MIT",
            "reviewed",
            _git(checkout, "rev-parse", "HEAD"),
        ),
        Tau3PathConfig(
            ".cache/source",
            ".cache/source/documents",
            ".cache/source/db.json",
            ".cache/source/tasks",
        ),
    )

    def configured(_root: Path) -> Tau3Config:
        """Supply the already-validated test pin without changing production configuration."""
        return config

    monkeypatch.setattr(source, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(source, "load_tau3_config", configured)
    return checkout


@pytest.mark.parametrize(
    "tamper", ["origin", "revision", "tag", "dirty", "hidden_dirty", "git_link"]
)
def test_official_provenance_and_clean_pinned_blob(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tamper: str
) -> None:
    """Require origin, exact revision/tag and bytes even when Git hides a dirty file."""
    checkout = _official_fixture(tmp_path, monkeypatch)
    assert len(load_customers("official").customers) == 2
    match tamper:
        case "origin":
            _git(checkout, "config", "remote.origin.url", "https://example.invalid/other.git")
        case "revision":
            _git(checkout, "commit", "--allow-empty", "-m", "Different revision")
        case "tag":
            _git(checkout, "tag", "-d", "reviewed")
        case "dirty" | "hidden_dirty":
            if tamper == "hidden_dirty":
                _git(checkout, "update-index", "--assume-unchanged", "db.json")
            with (checkout / "db.json").open("ab") as stream:
                stream.write(b"\n")
        case "git_link":
            metadata = checkout / ".git"
            moved = checkout.parent / "moved-git"
            metadata.rename(moved)
            metadata.symlink_to(moved, target_is_directory=True)
    with pytest.raises(CustomerDataError, match="customer_source_changed"):
        load_customers("official")
