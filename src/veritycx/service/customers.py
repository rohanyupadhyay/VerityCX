"""Expose only synthetic persona names and fresh-widget selection capabilities."""

from collections.abc import Callable
from typing import Literal

import httpx
from fastapi import FastAPI, Request
from pydantic import Field, SecretStr
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from veritycx.conversations.models import ClosedModel
from veritycx.customers.selections import SelectionStore
from veritycx.handoff.client import ChatwootClient, ChatwootRemoteError
from veritycx.handoff.configuration import ChatwootConfiguration
from veritycx.persistence.database import DatabasePool
from veritycx.service.routes import body_model


class SelectionInput(ClosedModel):
    """Accept a demo persona and ephemeral widget credential without persisting credentials."""

    customer_id: str | None = Field(max_length=200)
    widget_token: SecretStr = Field(min_length=16, max_length=4096)


def register_customers(
    app: FastAPI,
    configuration: ChatwootConfiguration | None,
    pool_getter: Callable[[], DatabasePool],
    *,
    corpus_mode: Literal["synthetic", "official"] = "synthetic",
) -> None:
    """Register public bounded directory and capability issuance routes with no browser storage."""

    @app.get("/chat/customers")
    def directory() -> JSONResponse:
        """Return only source availability and deterministically sorted synthetic names/IDs."""
        from veritycx.customers.source import CustomerDataError, load_customers

        try:
            snapshot = load_customers(corpus_mode)
            result: dict[str, object] = {
                "available": True,
                "source_id": snapshot.source_id,
                "customers": [
                    {"id": customer.id, "name": customer.name} for customer in snapshot.customers
                ],
            }
        except CustomerDataError:
            result = {"available": False, "source_id": None, "customers": []}
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/chat/selections")
    async def selection(request: Request) -> JSONResponse:
        """Verify a fresh native-widget contact before issuing a single-use selection ticket."""
        from veritycx.customers.source import CustomerDataError, load_customers

        headers = {"Cache-Control": "no-store"}
        if configuration is None:
            return JSONResponse({"error": "chatwoot_disabled"}, status_code=503, headers=headers)
        value = await body_model(request, SelectionInput)
        source_id: str | None = None
        name: str | None = None
        if value.customer_id is not None:
            try:
                snapshot = await run_in_threadpool(load_customers, corpus_mode)
                customer = snapshot.customer(value.customer_id)
                source_id, name = snapshot.source_id, customer.name
            except CustomerDataError:
                return JSONResponse(
                    {"error": "customer_unavailable"}, status_code=422, headers=headers
                )
        try:
            async with httpx.AsyncClient(
                trust_env=False, timeout=10, follow_redirects=False
            ) as http:
                contact_id = await ChatwootClient(configuration, http).fresh_contact(
                    value.widget_token.get_secret_value()
                )
        except ChatwootRemoteError as error:
            code = str(error)
            return JSONResponse(
                {"error": code},
                status_code=409
                if code == "widget_not_fresh"
                else 422
                if code == "invalid_widget_token"
                else 503,
                headers=headers,
            )
        ticket = await SelectionStore(pool_getter(), configuration).issue(
            contact_id,
            customer_id=value.customer_id,
            customer_source_id=source_id,
            customer_name=name,
        )
        return JSONResponse(
            {
                "ticket": ticket,
                "customer": {"id": value.customer_id, "name": name}
                if value.customer_id is not None
                else None,
            },
            headers=headers,
        )
