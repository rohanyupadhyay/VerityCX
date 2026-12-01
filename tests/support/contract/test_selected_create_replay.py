"""Prove selected-create retries recover immutable bindings before consulting source data."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI, Request
from pydantic import SecretStr
from starlette.responses import JSONResponse

from veritycx.customers import source
from veritycx.persistence.database import DatabasePool
from veritycx.persistence.models import ConversationRow
from veritycx.persistence.repository import RepositoryError
from veritycx.service import routes
from veritycx.service.app import create_app
from veritycx.service.auth import init_demo, load_principals
from veritycx.service.configuration import RuntimeConfiguration, Settings
from veritycx.service.runtime import run_async


@pytest.fixture
def selected_create_http(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[FastAPI, Mock, ConversationRow, dict[str, str]]]:
    """Compose real authenticated HTTP routes around a mocked persistence boundary."""
    auth, first, _ = init_demo(tmp_path)
    principals = load_principals(auth)
    config = RuntimeConfiguration(Settings(), SecretStr("unused-fixture-database"), auth)
    now = datetime.now(UTC)
    parent = ConversationRow(
        id=uuid4(),
        owner_id=UUID(principals[0].owner_id),
        revision=1,
        corpus_version="original-policy",
        customer_id="alice",
        customer_source_id="original-source",
        customer_name="Alice Original",
        status="active",
        customer_count=0,
        created_at=now,
        activity_at=now,
        expires_at=now + timedelta(days=30),
    )
    repository = Mock()
    repository.selected_create_replay = AsyncMock(return_value=parent)
    repository.create = AsyncMock(return_value=parent)
    monkeypatch.setattr(routes, "Repository", lambda pool: repository)
    manifest = Mock(corpus_version="current-policy")
    monkeypatch.setattr(routes, "active_corpus", lambda mode: (manifest, []))
    app = FastAPI()

    async def safe_error(request: Request, error: Exception) -> JSONResponse:
        if isinstance(error, routes.ServiceError):
            return JSONResponse({"error": error.code}, status_code=error.status)
        return JSONResponse({"error": str(error)}, status_code=409)

    app.add_exception_handler(routes.ServiceError, safe_error)
    app.add_exception_handler(RepositoryError, safe_error)
    pool = Mock(spec=DatabasePool)
    routes.register_routes(app, config, principals, lambda: pool)
    headers = {
        "Authorization": "Bearer " + first.read_text().strip(),
        "Idempotency-Key": str(uuid4()),
    }
    yield app, repository, parent, headers


@pytest.mark.parametrize("unavailable", [False, True])
def test_identical_selected_retry_does_not_read_changed_or_missing_source(
    selected_create_http: tuple[FastAPI, Mock, ConversationRow, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    unavailable: bool,
) -> None:
    """Recover an acknowledged create's original metadata despite later source drift or loss."""
    app, repository, parent, headers = selected_create_http
    snapshot = source.load_customers("synthetic")
    reads: list[str] = []

    def changed(mode: str) -> source.CustomerSnapshot:
        reads.append(mode)
        if unavailable:
            raise source.CustomerDataError("customer_source_unavailable")
        return replace(snapshot, source_id="replacement-source")

    monkeypatch.setattr(source, "load_customers", changed)

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/conversations",
                headers=headers,
                json={"schema_version": 1, "customer_id": "alice"},
            )
        assert response.status_code == 201, response.text
        assert response.json()["conversation_id"] == str(parent.id)
        assert response.json()["customer_source_id"] == "original-source"
        assert response.json()["customer_name"] == "Alice Original"
        assert not reads
        repository.create.assert_not_awaited()

    run_async(exercise())


def test_changed_selection_conflicts_before_source_access(
    selected_create_http: tuple[FastAPI, Mock, ConversationRow, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same idempotency key cannot rebind its durable parent to another persona."""
    app, repository, _, headers = selected_create_http
    repository.selected_create_replay.side_effect = RepositoryError("idempotency_conflict")

    def forbidden(mode: str) -> source.CustomerSnapshot:
        raise AssertionError("conflicting replay must not consult customer data")

    monkeypatch.setattr(source, "load_customers", forbidden)

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/conversations", headers=headers, json={"schema_version": 1, "customer_id": "bob"}
            )
        assert response.status_code == 409
        repository.create.assert_not_awaited()

    run_async(exercise())


@pytest.mark.parametrize("source_fails", [False, True])
def test_concurrent_selected_commit_recovers_after_initial_lookup_miss(
    selected_create_http: tuple[FastAPI, Mock, ConversationRow, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    source_fails: bool,
) -> None:
    """A concurrent committed identical request wins over a stale source read or create digest."""
    app, repository, parent, headers = selected_create_http
    repository.selected_create_replay.side_effect = [None, parent]
    repository.create.side_effect = RepositoryError("idempotency_conflict")
    if source_fails:

        def missing(mode: str) -> source.CustomerSnapshot:
            raise source.CustomerDataError("customer_source_unavailable")

        monkeypatch.setattr(source, "load_customers", missing)

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/conversations",
                headers=headers,
                json={"schema_version": 1, "customer_id": "alice"},
            )
        assert response.status_code == 201, response.text
        assert response.json()["customer_source_id"] == "original-source"
        assert repository.selected_create_replay.await_count == 2

    run_async(exercise())


def test_no_customer_retry_keeps_existing_corpus_digest_rules(
    selected_create_http: tuple[FastAPI, Mock, ConversationRow, dict[str, str]],
) -> None:
    """No-customer creates continue through the original corpus-bound repository operation."""
    app, repository, _, headers = selected_create_http
    repository.create.side_effect = RepositoryError("idempotency_conflict")

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/conversations", headers=headers, json={"schema_version": 1}
            )
        assert response.status_code == 409
        repository.selected_create_replay.assert_not_awaited()
        repository.create.assert_awaited_once()

    run_async(exercise())


@pytest.mark.support_db
def test_selected_http_retry_retains_original_binding_and_owner(
    tmp_path: Path,
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real rows recover lost create responses without source reads, rebinds or owner leaks."""
    auth, first, second = init_demo(tmp_path)
    app = create_app(RuntimeConfiguration(Settings(), SecretStr(test_database_url), auth))
    snapshot = source.load_customers("synthetic")
    reads: list[str] = []

    def missing(mode: str) -> source.CustomerSnapshot:
        reads.append(mode)
        raise source.CustomerDataError("customer_source_unavailable")

    async def exercise() -> None:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            key = str(uuid4())
            headers = {
                "Authorization": "Bearer " + first.read_text().strip(),
                "Idempotency-Key": key,
            }
            original = await client.post(
                "/conversations",
                headers=headers,
                json={"schema_version": 1, "customer_id": "alice"},
            )
            assert original.status_code == 201, original.text
            monkeypatch.setattr(source, "load_customers", missing)
            replay = await client.post(
                "/conversations",
                headers=headers,
                json={"schema_version": 1, "customer_id": "alice"},
            )
            assert replay.status_code == 201 and replay.json() == original.json()
            assert replay.json()["customer_source_id"] == snapshot.source_id and not reads
            changed = await client.post(
                "/conversations", headers=headers, json={"schema_version": 1, "customer_id": "bob"}
            )
            assert changed.status_code == 409 and not reads
            no_customer = await client.post(
                "/conversations", headers=headers, json={"schema_version": 1}
            )
            assert no_customer.status_code == 409 and not reads
            foreign = await client.post(
                "/conversations",
                headers={
                    "Authorization": "Bearer " + second.read_text().strip(),
                    "Idempotency-Key": key,
                },
                json={"schema_version": 1, "customer_id": "alice"},
            )
            assert foreign.status_code == 422 and reads == ["synthetic"]
            assert UUID(original.json()["conversation_id"])

    run_async(exercise())
