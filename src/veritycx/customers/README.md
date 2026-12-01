# Read-only customer records

This package loads the configured synthetic banking state, publishes a persona directory, and
executes bounded record queries for a customer selected by the application. It does not authenticate
bank customers, mutate banking state, acquire upstream data, or expose a bulk financial-record API.
The public directory contains only synthetic names and identifiers.

## Files and interfaces

- [models.py](models.py): frozen, strict `CustomerSummary`, `CustomerLookup`, sanitized record/fact
  models, and `LookupResult`.
- [source.py](source.py): `load_customers(mode)`, `CustomerSnapshot`, and safe `CustomerDataError`.
- [lookup.py](lookup.py): deterministic ownership checks, filtering, aggregation, pagination, and
  customer evidence construction.
- [selections.py](selections.py): durable selection tickets and immutable conversation binding. Ticket
  consumers must validate the active source before assigning a customer to a new conversation.
- [\_\_init\_\_.py](__init__.py): public directory and lookup exports.

`load_customers('synthetic' | 'official')` returns an immutable snapshot with `source_id`, sorted
`customers: tuple[CustomerSummary, ...]`, `customer(id)`, and `lookup(customer_id, request)`. The
snapshot retains only sanitized frozen records. Its directory is sorted by case-folded name and ID.
Unknown customer IDs raise `CustomerDataError('unknown_customer')` without reflecting the supplied
identifier.

`CustomerLookup` supports `profile`, `accounts`, `debit_cards`, `credit_card_accounts`,
`bank_transactions`, `credit_card_transactions`, `payments`, `disputes`, `card_orders`, `referrals`,
`verification`, `closures`, `applications`, `cash_back_disputes`, `credit_card_account_flags`, and
`credit_limit_increase_requests`. It accepts optional `account_id`, `record_id`, inclusive ISO
`start_date`/`end_date`, `text`, `status`, and `transaction_type`, plus `page` (1–100000), `page_size`
(1–5), and `aggregate` (`none`, `count`, or `sum`). Unknown fields, unknown collections, coercion,
invalid dates, and reversed ranges fail validation. The plan cannot specify a customer, path, SQL,
write, or executable expression.

## Source boundary and configuration

The package uses the existing project-root configuration and existing Pydantic/source utilities;
there are no additional dependencies or environment variables.

Official mode reads only the database named by the reviewed
[configuration](../../../config/tau3-bench.toml). It verifies a standalone checkout's exact top level,
origin URL, commit and tag, clean database status, and exact pinned Git blob bytes. It rejects linked
path components and linked Git metadata, reads at most one MiB, and rechecks file identity and source
bytes. Git runs read-only with inherited Git configuration overrides and filesystem monitoring
disabled. No request or worker query downloads, repairs, or acquires a checkout, or reads evaluation
tasks. An unavailable official source never falls back to authored data.

Synthetic mode reads only the
[project-authored fixture](../../../tests/support/fixtures/customers.json). It contains two personas
and deliberately distinct records; no upstream record is copied into tracked files. Automated tests
use that fixture and temporary local Git repositories without remote acquisition.

Both modes reject invalid UTF-8, duplicate JSON keys, nonfinite values, unknown or missing collection
envelopes, malformed identifiers, and unsupported approved field types. The source parser requires
`data`/`notes` envelopes, discards source notes and all non-approved record fields, and never retains
CVVs or full card credentials. Decimal magnitudes and approved strings are bounded. Supported source
dates (`MM/DD/YYYY` and ISO dates, including the date prefix of verification timestamps) become ISO
dates before comparisons. Monetary formatting and explicit source currency symbols are parsed exactly;
`$` remains `$`, without assuming `USD`. A supplied currency field takes precedence over a symbol;
bare amounts retain an unknown currency.

`source_id` is a SHA-256 identity covering mode, reviewed pin, and exact bytes. A snapshot remains the
captured view; each later `load_customers` revalidates the source. Conversation callers must compare
the current `source_id` with the durable binding before reading records, and must reject source drift.
Policy-only requests need not load this package's data.

Safe error categories are `customer_source_unavailable`, `customer_source_changed`,
`invalid_customer_source`, and `unknown_customer`. Errors never contain source bodies or paths.

## Ownership, filtering and coverage

The server supplies customer identity from the conversation binding. A plan cannot expand it.
Bank transactions require an owned bank account; referrals use `referrer_id`; other linked records
require the authoritative user link. Whenever an account link is present it must also belong to the
same customer and correct account family. Missing or contradictory links produce explicit incomplete
coverage without revealing excluded identifiers. Applications are always unavailable for a
customer-specific query because a name alone is not an authoritative link.

Credit transactions with only a user link support customer-wide questions. An account filter excludes
those rows and reports the omitted matching count, without guessing an account from card type.
Empty supported collections explicitly report no matching records; unavailable linkage has a separate
coverage explanation. Text searches inspect only approved names, merchant/description, product and
reason fields, case-insensitively. Status and transaction type match supplied source values rather
than inferring a type. Ordering is newest date first with a deterministic descending identifier tie
break. Undated rows follow dated records.

Counts and exact decimal sums cover the full authorized filtered set before paging. Sums stay
separate by supplied currency or unknown currency; a combined sum is unavailable across differing
currencies or missing amounts. Source amounts are limited so the fixed decimal precision covers every
possible sum in the bounded source without rounding. Dataset records are historical; no current-date
or live-banking claim is implied.

Sum evidence names its `aggregate_field`: bank accounts use `current_holdings`, credit accounts use
`current_balance`, credit transactions use `transaction_amount`, disputes use `partial_refund_amount`,
limit requests use `requested_limit`, and other amount-bearing categories use `amount`. A sum does not
silently switch to a different numeric field such as an account's credit limit or reward points.

`LookupResult` exposes `sections`, `total_count`, `displayed_count`, `next_page`, and `partial`.
Each lookup publishes at most two 2,000-character `EvidenceSection` objects with
`source_kind='customer'`. References bind a source/customer/query digest and exact content hash.
Coverage states full match count, actual displayed count, page, next page, and limitations. Every row
on the requested page receives a bounded projection before the next page advances; no matched row is
skipped because its facts are large. Omitted fields are explicitly marked partial. An identifier whose
escaped form cannot fit its share receives a scoped opaque record reference. Callers can query a
record ID or use `page_size=1` for more detail. Customer evidence must remain separate from public
document listings and policy URLs. The
answer graph still enforces its combined evidence and citation limits.

## Usage and verification

From the repository root, with the existing `uv sync` environment:

```python
from veritycx.customers import CustomerLookup, load_customers

snapshot = load_customers("synthetic")
customer = snapshot.customer("alice")
result = snapshot.lookup(
    customer.id,
    CustomerLookup(collection="bank_transactions", aggregate="sum", page_size=2),
)
```

Run the authored source and lookup tests and strict checks from the repository root:

```bash
uv run pytest tests/support/unit/test_customers.py -q
uv run ruff check src/veritycx/customers tests/support/unit/test_customers.py
uv run mypy src/veritycx/customers tests/support/unit/test_customers.py
```

The tests exercise owner/account contradictions, absent account links, unlinked applications and other
rows, secret removal, full-set decimal sums, currency separation, stable pages, source drift, strict
JSON and shape failures, size/link limits, date normalization, bounded evidence, and local authored
Git origin/pin/tag/cleanliness checks. They do not claim live-provider or live-widget validation.
