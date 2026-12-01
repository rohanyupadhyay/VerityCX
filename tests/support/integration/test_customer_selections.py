"""Verify real PostgreSQL ticket consumption, immutable scope and deletion boundaries."""

import asyncio
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest

from tests.support.integration.test_chatwoot import configuration, prepare
from veritycx.customers.selections import SelectionStore, ticket_digest
from veritycx.customers.source import load_customers
from veritycx.handoff.client import ChatwootClient
from veritycx.handoff.events import ChatwootEvent
from veritycx.persistence.database import database_pool, transaction
from veritycx.persistence.maintenance import purge_expired
from veritycx.persistence.repository import Repository, RepositoryError, request_digest
from veritycx.service.runtime import run_async

pytestmark = pytest.mark.support_db


def test_selected_repository_creation_retains_owner_and_historical_digest(
    test_database_url: str,
) -> None:
    """Bind selected metadata without changing existing no-customer create replay semantics."""

    async def exercise() -> None:
        snapshot = load_customers("synthetic")
        customer = snapshot.customers[0]
        async with database_pool(test_database_url) as pool:
            repository = Repository(pool)
            owner, key = uuid4(), uuid4()
            parent = await repository.create(
                owner,
                key,
                "fixture-corpus",
                customer_id=customer.id,
                customer_source_id=snapshot.source_id,
                customer_name=customer.name,
            )
            assert parent.customer_id == customer.id and parent.customer_name == customer.name
            assert (
                await repository.create(
                    owner,
                    key,
                    "fixture-corpus",
                    customer_id=customer.id,
                    customer_source_id=snapshot.source_id,
                    customer_name=customer.name,
                )
            ).id == parent.id
            with pytest.raises(RepositoryError, match="idempotency_conflict"):
                await repository.create(owner, key, "fixture-corpus")
            with pytest.raises(RepositoryError, match="not_found"):
                await repository.get(uuid4(), parent.id)
            legacy_key = uuid4()
            legacy = await repository.create(owner, legacy_key, "fixture-corpus")
            assert legacy.customer_id is None
            async with transaction(pool) as conn:
                cursor = await conn.execute(
                    "SELECT request_digest FROM support_app.operations "
                    "WHERE owner_id=%s AND request_key=%s",
                    (owner, legacy_key),
                )
                row = await cursor.fetchone()
                assert row is not None and row["request_digest"] == request_digest(
                    "create", None, {"corpus": "fixture-corpus"}
                )

    run_async(exercise())


def test_ticket_atomic_claim_replay_and_concurrent_reuse(test_database_url: str) -> None:
    """Exactly one external owner consumes a ticket, with durable same-thread retries."""

    async def exercise() -> None:
        snapshot = load_customers("synthetic")
        customer = snapshot.customers[0]
        config = configuration()
        async with database_pool(test_database_url) as pool:
            selections = SelectionStore(pool, config)
            ticket = await selections.issue(
                42,
                customer_id=customer.id,
                customer_source_id=snapshot.source_id,
                customer_name=customer.name,
            )
            owners = (uuid4(), uuid4())
            keys = (uuid4(), uuid4())
            results = await asyncio.gather(
                selections.bind(ticket, 42, owners[0], keys[0], "fixture-corpus"),
                selections.bind(ticket, 42, owners[1], keys[1], "fixture-corpus"),
                return_exceptions=True,
            )
            failures = [item for item in results if isinstance(item, RepositoryError)]
            assert len(failures) == 1 and str(failures[0]) == "invalid_selection"
            winner = 0 if not isinstance(results[0], Exception) else 1
            original = results[winner]
            assert not isinstance(original, BaseException)
            replay = await selections.bind(ticket, 42, owners[winner], keys[winner], "new-corpus")
            assert replay.id == original.id and replay.customer_id == customer.id
            async with transaction(pool) as conn:
                cursor = await conn.execute(
                    "SELECT * FROM support_app.customer_selections WHERE ticket_hash=%s",
                    (ticket_digest(ticket),),
                )
                row = await cursor.fetchone()
                assert row is not None and ticket not in str(row)
                assert row["conversation_id"] == original.id

    run_async(exercise())


@pytest.mark.parametrize("mismatch", ["contact", "inbox", "origin", "expired", "source"])
def test_invalid_selection_cannot_create_or_downgrade(
    test_database_url: str,
    mismatch: str,
) -> None:
    """Reject invalid capabilities before a parent or accepted message can exist."""

    async def exercise() -> None:
        config = configuration()
        snapshot = load_customers("synthetic")
        customer = snapshot.customers[0]
        async with database_pool(test_database_url) as pool:
            store = SelectionStore(pool, config)
            ticket = await store.issue(
                42,
                customer_id=customer.id,
                customer_source_id="wrong-source" if mismatch == "source" else snapshot.source_id,
                customer_name=customer.name,
            )
            if mismatch == "expired":
                async with transaction(pool) as conn:
                    await conn.execute(
                        "UPDATE support_app.customer_selections SET expires_at="
                        "clock_timestamp()-interval '1 second' WHERE ticket_hash=%s",
                        (ticket_digest(ticket),),
                    )
            scope = (
                replace(config, inbox_id=config.inbox_id + 1)
                if mismatch == "inbox"
                else (
                    replace(config, base_url="https://example.invalid")
                    if mismatch == "origin"
                    else config
                )
            )
            owner, key = uuid4(), uuid4()
            with pytest.raises(RepositoryError, match="invalid_selection"):
                await SelectionStore(pool, scope).bind(
                    ticket, 99 if mismatch == "contact" else 42, owner, key, "fixture-corpus"
                )
            async with transaction(pool) as conn:
                cursor = await conn.execute(
                    "SELECT id FROM support_app.conversations WHERE owner_id=%s", (owner,)
                )
                assert await cursor.fetchone() is None

    run_async(exercise())


def test_selected_chatwoot_binding_ignores_later_metadata_and_cascades(
    test_database_url: str,
) -> None:
    """Verify a privileged contact read, immutable selected parent and ticket deletion cascade."""

    async def exercise() -> None:
        config = configuration()
        snapshot = load_customers("synthetic")
        first, second = snapshot.customers[:2]
        async with database_pool(test_database_url) as pool:
            # Prepare/migrate the independent Chatwoot schema without sharing the selected thread.
            store, legacy = await prepare(pool, config)
            selections = SelectionStore(pool, config)
            ticket = await selections.issue(
                42,
                customer_id=first.id,
                customer_source_id=snapshot.source_id,
                customer_name=first.name,
            )
            replacement = await selections.issue(
                42,
                customer_id=second.id,
                customer_source_id=snapshot.source_id,
                customer_name=second.name,
            )
            reads = 0

            def remote(request: httpx.Request) -> httpx.Response:
                nonlocal reads
                reads += 1
                return httpx.Response(
                    200,
                    json={
                        "id": 8,
                        "account_id": config.account_id,
                        "inbox_id": config.inbox_id,
                        "meta": {"sender": {"id": 42}},
                    },
                )

            async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as http:
                client = ChatwootClient(config, http)
                # Status-before-message must not establish an unselected parent.
                await store.persist(ChatwootEvent("status:first", 8, None, None), "fixture-corpus")
                await store.persist(
                    ChatwootEvent("message:81", 8, 81, "Profile?", ticket),
                    "fixture-corpus",
                    client=client,
                )
                await store.persist(
                    ChatwootEvent("message:82", 8, 82, "Profile?", replacement),
                    "fixture-corpus",
                    client=client,
                )
            assert reads == 1
            selected = next(
                thread for thread in await store.candidates() if thread.external_id == 8
            )
            parent = await store.repository.get(selected.owner_id, selected.conversation_id)
            assert (
                parent.customer_id == first.id and parent.customer_source_id == snapshot.source_id
            )
            assert (
                await store.repository.get(legacy.owner_id, legacy.conversation_id)
            ).customer_id is None
            # Even a valid later ticket cannot upgrade the historical policy-only parent.
            await store.persist(
                ChatwootEvent("message:10", 7, 10, "Profile?", replacement), "fixture-corpus"
            )
            assert (
                await store.repository.get(legacy.owner_id, legacy.conversation_id)
            ).customer_id is None
            await store.repository.delete(selected.owner_id, selected.conversation_id, uuid4())
            assert await purge_expired(pool, target=selected.conversation_id) == 1
            async with transaction(pool) as conn:
                cursor = await conn.execute(
                    "SELECT ticket_hash FROM support_app.customer_selections WHERE ticket_hash=%s",
                    (ticket_digest(ticket),),
                )
                assert await cursor.fetchone() is None
                await conn.execute(
                    "UPDATE support_app.customer_selections SET expires_at="
                    "clock_timestamp()-interval '1 second' WHERE ticket_hash=%s",
                    (ticket_digest(replacement),),
                )
            await purge_expired(pool, target=uuid4())
            async with transaction(pool) as conn:
                cursor = await conn.execute(
                    "SELECT ticket_hash FROM support_app.customer_selections WHERE ticket_hash=%s",
                    (ticket_digest(replacement),),
                )
                assert await cursor.fetchone() is None

    run_async(exercise())


def test_fresh_customer_a_b_and_no_customer_are_independent(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resetting the native session creates separate immutable A, B and general-policy parents."""
    from veritycx.customers import source

    async def exercise() -> None:
        snapshot = load_customers("synthetic")
        first, second = snapshot.customers[:2]
        async with database_pool(test_database_url) as pool:
            selections = SelectionStore(pool, configuration())
            parents = []
            for contact, customer in ((41, first), (42, second)):
                ticket = await selections.issue(
                    contact,
                    customer_id=customer.id,
                    customer_source_id=snapshot.source_id,
                    customer_name=customer.name,
                )
                parents.append(await selections.bind(ticket, contact, uuid4(), uuid4(), "corpus"))

            def forbidden(mode: str) -> object:
                raise AssertionError("no-customer binding must not load the customer source")

            monkeypatch.setattr(source, "load_customers", forbidden)
            ticket = await selections.issue(43)
            parents.append(await selections.bind(ticket, 43, uuid4(), uuid4(), "corpus"))
            assert [parent.customer_id for parent in parents] == [first.id, second.id, None]
            assert len({parent.id for parent in parents}) == 3
            assert parents[2].customer_source_id is None and parents[2].customer_name is None

    run_async(exercise())
