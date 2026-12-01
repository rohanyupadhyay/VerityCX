<!-- Documents the persistence responsibility boundary and its planned implementation. -->

# persistence

## Rewrite ledger and migrations

The additive 002_query_rewrites.sql migration creates one turn-owned rewrite
reservation/result row, independent of answer attempts. The migration runner now
validates and applies a checksummed ordered prefix; already applied migration
bytes remain immutable. Runtime readiness requires the complete current inventory.
RewriteLedger uses existing parent/fence locks, the original database-time deadline,
and cascading turn deletion. It records separate usage/latency/failure metadata
and text-free retrieval diagnostics; completed queries remain private conversation
content. A reserved call whose response was lost cannot be replayed.

Durable application records, fencing, guarded checkpoints, escalation control and retention.
Implemented interfaces are listed below.

Dependencies and boundaries: native PostgreSQL 18.6, Psycopg and the pinned checkpoint saver. Configuration comes from root
`config/support.toml` and the documented environment inputs, never customer content.
See the [configuration contract](../../../../specs/002-durable-knowledge-support/contracts/configuration.md)
and [design](../../../../specs/002-durable-knowledge-support/plan.md) for the interface contracts.

From the repository root, install with `uv sync --locked --link-mode=copy` and check
with `uv run ruff check src/veritycx/persistence` and `uv run mypy`.
Feature tests live in `tests/support/`; database cases require dedicated credentials.
Missing configuration, invalid external values and unavailable storage fail safely.

## Category diagnostics and prompt provenance

Migration 003 extends the immutable 001/002 prefix with rewrite prompt 2, category
selection mode, requested category keys and measured document coverage. Historical
rows keep null scope/coverage rather than invented measurements. New focused rows
have empty category keys and no category coverage. New overview rows record counts,
including empty selection. All updates retain the same parent/fence guard.

Audit rows retain the actual answer prompt version when a new result is committed.
Historical unknown provenance stays unknown during recovery/export; it is never
relabelled using the newest worker's prompt. Answer attempts remain capped at two.
Native fresh-install and v2-upgrade tests own temporary foreground PostgreSQL
clusters; they never downgrade or reset the shared dedicated database.

Migration 004 permits rewrite prompt 3 without changing any historical rewrite or
answer row. Fresh installs and upgrades from both the 002 and 003 prefixes retain
historical provenance. Apply it administratively before starting the new worker;
runtime credentials cannot perform the upgrade.

## Implemented Typed Contracts

`models.py` implements strict driver-row models for conversations, turns, jobs, operations,
attempts, escalations, audit and heartbeat. SQL operations use explicit transactions and parent-before-job locks.

## Implemented Migration and Connections

`migrate.migrate(admin_dsn, runtime_role)` owns version/checksum validation, application SQL and
administrative saver setup. `verify_schema` performs read-only readiness checks. The runtime role
has DML but no schema creation or migration-ledger mutation rights. Migration SQL is versioned in
`migrations/`; never edit an applied file. Existing databases are preserved.

`database.database_pool` creates a pool capped at 20 connections with autocommit outside explicit
transactions, fixed search path and validated schema. `database.transaction` borrows one connection
for an atomic unit and rolls back errors. Use `service.runtime.run_async` before opening connections.
Migration and runtime DSNs remain separate and must not be logged. Real migration/privilege tests
run with `uv run pytest tests/support/integration/test_migrations.py` and dedicated test credentials.

## Acceptance and Guarded Checkpoints

`Repository` provides owner-scoped create/read/accept, canonical request digests, atomic audit/job
acceptance, fenced claims, renewals and worker heartbeat. `worker_guard` locks parent before job and
rejects deleted/expired parents, obsolete tokens, expired leases and old fences. Claims preserve the
first processing deadline. New work conflicts while an active job remains.

`GuardedSaver` wraps one borrowed connection. Each async checkpoint/pending write holds the same
parent/fence transaction as its mutation; checkpoint pointer publication commits atomically.
A per-saver lock prevents concurrent coroutines from interleaving transactions on that connection.
Restore uses the approved pointer and validates conversation/job/corpus binding and restricted types.
Workers cannot delete threads; `maintenance.py` owns maintenance authorization.

Run `uv run pytest tests/support` with dedicated database credentials for native rollback, stale-worker,
missing/expired/deleted parent and concurrency tests. Additional integration and subprocess tests exercise graph recovery,
provider budgets, retention and end-to-end acceptance. Hosted/live release acceptance is separate.

## Implemented Continuity

`maintenance.purge_expired` uses a separate deletion-only guard for deleted/expired parents. It invalidates fences and atomically deletes saver/application children before the parent. Runtime DELETE blocks access immediately; retained identical owner retries return acknowledgment. Corrupt checkpoint jobs retain operator-required state and prevent new work from bypassing it.

## Immutable synthetic customer selection

Additive [migration 005](./migrations/005_customer_support.sql) adds nullable customer
ID, source identity and display name to conversations, plus one-use selection rows.
The three parent fields are either all absent or all present. Customer-aware create
operations include the selection in their digest; no-customer operations retain the
original digest and response behavior. Authenticated owners remain independent from
the selected synthetic persona.

[SelectionStore](../customers/selections.py) retains SHA-256 hashes of random 256-bit
tickets, verified contact/origin/account/inbox scope and a 15-minute unclaimed expiry.
Owner-key serialization and a ticket row lock make consumption and parent creation
atomic; competing external threads cannot consume the same ticket. Claimed tickets
cascade with their parent, and maintenance purges expired unclaimed tickets. Neither
plaintext tickets nor widget credentials are written to the database. Migration 005
also permits version 4 answer/rewrite provenance while retaining versions 1–3.
