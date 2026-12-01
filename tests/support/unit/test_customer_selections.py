"""Verify fresh widget validation and bounded selection metadata without real Chatwoot."""

import re
from dataclasses import replace

import httpx
import pytest

from tests.support.unit.test_chatwoot import environment, payload
from veritycx.handoff.client import ChatwootClient, ChatwootRemoteError
from veritycx.handoff.configuration import load_chatwoot_configuration
from veritycx.handoff.events import normalize_event
from veritycx.service.runtime import run_async


def test_selection_metadata_is_bounded_and_private() -> None:
    """Keep the opaque ticket transient and reject malformed selected metadata."""
    config = load_chatwoot_configuration(environment())
    assert config is not None
    raw = payload()
    raw["conversation"] = {
        "id": 7,
        "inbox_id": 2,
        "custom_attributes": {"veritycx_selection": "s" * 43},
    }
    event = normalize_event(raw, config)
    assert event is not None and event.selection_ticket == "s" * 43
    assert "s" * 43 not in repr(event)
    for invalid in ("", "bad", 1, None, "x" * 1000):
        raw["conversation"] = {
            "id": 7,
            "inbox_id": 2,
            "custom_attributes": {"veritycx_selection": invalid},
        }
        invalid_event = normalize_event(raw, config)
        assert invalid_event is not None and invalid_event.selection_invalid


@pytest.mark.parametrize("existing", [False, True])
def test_widget_contact_validation_uses_auth_header_and_rejects_existing(existing: bool) -> None:
    """Authenticate both scoped widget reads, accepting only the pinned empty-thread shape."""

    async def exercise() -> None:
        config = load_chatwoot_configuration(environment())
        assert config is not None
        calls: list[httpx.Request] = []
        widget_token = "auth.fixture.signature"  # noqa: S105 - authored widget credential.

        def remote(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            assert request.headers["X-Auth-Token"] == widget_token
            assert "api_access_token" not in request.headers
            assert request.url.params["website_token"] == config.website_token
            assert widget_token not in str(request.url)
            if request.url.path == "/api/v1/widget/contact":
                return httpx.Response(200, json={"id": 42, "has_name": False})
            return httpx.Response(200, json={"id": 7, "inbox_id": 2} if existing else {})

        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as http:
            client = ChatwootClient(config, http)
            if existing:
                with pytest.raises(ChatwootRemoteError, match="widget_not_fresh"):
                    await client.fresh_contact(widget_token)
            else:
                assert await client.fresh_contact(widget_token) == 42
        assert [call.url.path for call in calls] == [
            "/api/v1/widget/contact",
            "/api/v1/widget/conversations",
        ]

    run_async(exercise())


@pytest.mark.parametrize("token", ["", " ", "bad\r\ninjected", "x" * 4097])
def test_widget_invalid_token_never_requests_upstream(token: str) -> None:
    """Reject unsafe headers before any external request."""

    async def exercise() -> None:
        config = load_chatwoot_configuration(environment())
        assert config is not None

        def remote(request: httpx.Request) -> httpx.Response:
            raise AssertionError("invalid credential must not leave the service")

        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as http:
            with pytest.raises(ChatwootRemoteError, match="invalid_widget_token"):
                await ChatwootClient(config, http).fresh_contact(token)

    run_async(exercise())


@pytest.mark.parametrize("field", ["account", "inbox", "contact"])
def test_selection_live_conversation_identity_rejects_mismatches(field: str) -> None:
    """Require the pinned privileged account/inbox/contact projection before ticket consumption."""

    async def exercise() -> None:
        config = load_chatwoot_configuration(environment())
        assert config is not None
        changed = replace(config, account_id=1)
        data: dict[str, object] = {
            "id": 7,
            "account_id": 1,
            "inbox_id": 2,
            "meta": {"sender": {"id": 42}},
        }
        if field == "account":
            data["account_id"] = 99
        elif field == "inbox":
            data["inbox_id"] = 99
        else:
            data["meta"] = {"sender": {"id": True}}

        def remote(request: httpx.Request) -> httpx.Response:
            assert request.headers["api_access_token"] == "private-api-token"  # noqa: S105
            return httpx.Response(200, json=data)

        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as http:
            with pytest.raises(ChatwootRemoteError, match="chatwoot_unavailable"):
                await ChatwootClient(changed, http).selection_contact(7)

    run_async(exercise())


def test_selection_token_digest_is_one_way_and_format_closed() -> None:
    """Keep random bearer material out of persistence while retaining stable retry identity."""
    from veritycx.customers.selections import new_ticket, ticket_digest

    first, second = new_ticket(), new_ticket()
    assert first != second and re.fullmatch(r"[A-Za-z0-9_-]{43}", first)
    assert re.fullmatch(r"[0-9a-f]{64}", ticket_digest(first))
    assert first not in ticket_digest(first)
    with pytest.raises(ValueError, match="invalid_selection"):
        ticket_digest("not-a-ticket")


def test_directory_failure_still_allows_no_customer_and_never_touches_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep public general-policy support available when only customer data is missing."""
    from fastapi import FastAPI

    from veritycx.customers import source
    from veritycx.persistence.database import DatabasePool
    from veritycx.service.customers import register_customers

    def unavailable(mode: str) -> object:
        raise source.CustomerDataError("customer_source_unavailable")

    def no_pool() -> DatabasePool:
        raise AssertionError("directory must not access persistence")

    monkeypatch.setattr(source, "load_customers", unavailable)

    async def exercise() -> None:
        app = FastAPI()
        register_customers(app, None, no_pool)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            response = await http.get("/chat/customers")
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            assert response.json() == {"available": False, "source_id": None, "customers": []}
            assert (
                await http.post(
                    "/chat/selections",
                    json={"customer_id": None, "widget_token": "auth.fixture.signature"},
                )
            ).status_code == 503

    run_async(exercise())


def test_directory_exposes_only_persona_identity() -> None:
    """The public directory contains no financial, profile or session fields."""
    from fastapi import FastAPI

    from veritycx.persistence.database import DatabasePool
    from veritycx.service.customers import register_customers

    def no_pool() -> DatabasePool:
        raise AssertionError("directory must not access persistence")

    async def exercise() -> None:
        app = FastAPI()
        register_customers(app, None, no_pool)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            response = await http.get("/chat/customers")
            data = response.json()
            assert data["available"] and len(data["customers"]) >= 2
            assert set(data) == {"available", "source_id", "customers"}
            assert all(set(customer) == {"id", "name"} for customer in data["customers"])
            assert response.headers["Cache-Control"] == "no-store"

    run_async(exercise())


def test_no_customer_selection_never_loads_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh no-customer chat still issues a capability when customer data cannot load."""
    from unittest.mock import Mock

    from fastapi import FastAPI

    from veritycx.customers import source
    from veritycx.customers.selections import SelectionStore
    from veritycx.persistence.database import DatabasePool
    from veritycx.service.customers import register_customers

    def forbidden(mode: str) -> object:
        raise AssertionError("no-customer must not read customer data")

    async def fresh(client: ChatwootClient, token: str) -> int:
        assert token == "auth.fixture.signature"  # noqa: S105 - authored widget credential.
        return 42

    issued: list[tuple[int, str | None, str | None, str | None]] = []

    async def issue(
        store: SelectionStore,
        contact: int,
        *,
        customer_id: str | None = None,
        customer_source_id: str | None = None,
        customer_name: str | None = None,
    ) -> str:
        issued.append((contact, customer_id, customer_source_id, customer_name))
        return "x" * 43

    monkeypatch.setattr(source, "load_customers", forbidden)
    monkeypatch.setattr(ChatwootClient, "fresh_contact", fresh)
    monkeypatch.setattr(SelectionStore, "issue", issue)

    async def exercise() -> None:
        config = load_chatwoot_configuration(environment())
        assert config is not None
        app = FastAPI()
        pool = Mock(spec=DatabasePool)
        register_customers(app, config, lambda: pool)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            response = await http.post(
                "/chat/selections",
                json={"customer_id": None, "widget_token": "auth.fixture.signature"},
            )
            assert response.status_code == 200
            assert response.json() == {"ticket": "x" * 43, "customer": None}
            assert response.headers["Cache-Control"] == "no-store"
        assert issued == [(42, None, None, None)]

    run_async(exercise())


def test_create_digest_rejects_partial_or_oversized_customer_binding() -> None:
    """Validate the complete immutable binding before persistence or digest construction."""
    from veritycx.persistence.repository import RepositoryError, create_digest, request_digest

    assert create_digest("corpus", None, None, None) == request_digest(
        "create", None, {"corpus": "corpus"}
    )
    assert create_digest("corpus", "customer", "source", "A" * 300)
    for binding in (
        ("customer", None, "Name"),
        ("x" * 201, "source", "Name"),
        ("customer", "s" * 201, "Name"),
        ("customer", "source", "N" * 301),
    ):
        with pytest.raises(RepositoryError, match="invalid_selection"):
            create_digest("corpus", *binding)
