"""Issue hashed fresh-widget capabilities and atomically bind immutable customer context."""

import re
import secrets
from hashlib import sha256
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field
from starlette.concurrency import run_in_threadpool

from veritycx.conversations.models import ClosedModel
from veritycx.handoff.configuration import ChatwootConfiguration
from veritycx.persistence.database import DatabasePool, transaction
from veritycx.persistence.models import ConversationRow
from veritycx.persistence.repository import RepositoryError, insert_parent, key_lock, live_parent


class SelectionRow(ClosedModel):
    """Validate the persisted capability projection without any plaintext session credential."""

    ticket_hash: str
    base_url: str
    account_id: int
    inbox_id: int
    contact_id: int
    customer_id: str | None
    customer_source_id: str | None
    customer_name: str | None
    conversation_id: UUID | None
    created_at: AwareDatetime
    expires_at: AwareDatetime
    unexpired: bool = Field(exclude=True)


def new_ticket() -> str:
    """Create a 256-bit opaque bearer value for transient browser metadata."""
    return secrets.token_urlsafe(32)


def ticket_digest(ticket: str) -> str:
    """Validate a closed bearer format and return only its irreversible storage identity."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", ticket):
        raise RepositoryError("invalid_selection")
    return sha256(ticket.encode("ascii")).hexdigest()


class SelectionStore:
    """Persist ticket bindings using short transactions with owner-first serialization."""

    def __init__(self, pool: DatabasePool, configuration: ChatwootConfiguration) -> None:
        """Retain trusted integration scope and the verified runtime database pool."""
        self.pool = pool
        self.config = configuration

    async def issue(
        self,
        contact_id: int,
        *,
        customer_id: str | None = None,
        customer_source_id: str | None = None,
        customer_name: str | None = None,
    ) -> str:
        """Store verified fresh-contact scope and selected persona, retaining only a token hash."""
        from veritycx.persistence.repository import create_digest

        create_digest("selection", customer_id, customer_source_id, customer_name)
        ticket = new_ticket()
        async with transaction(self.pool) as conn:
            await conn.execute(
                "INSERT INTO support_app.customer_selections "
                "(ticket_hash,base_url,account_id,inbox_id,contact_id,customer_id,"
                "customer_source_id,customer_name) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    ticket_digest(ticket),
                    self.config.base_url,
                    self.config.account_id,
                    self.config.inbox_id,
                    contact_id,
                    customer_id,
                    customer_source_id,
                    customer_name,
                ),
            )
        return ticket

    async def bind(
        self,
        ticket: str,
        contact_id: int,
        owner: UUID,
        key: UUID,
        corpus: str,
        mode: Literal["synthetic", "official"] = "synthetic",
    ) -> ConversationRow:
        """Consume one capability and insert its durable parent in the same transaction."""
        digest = ticket_digest(ticket)
        async with transaction(self.pool) as conn:
            await key_lock(conn, owner, key)
            # Existing conversations are authoritative even if later metadata is edited.
            cursor = await conn.execute(
                "SELECT conversation_id FROM support_app.operations "
                "WHERE owner_id=%s AND request_key=%s AND kind='create'",
                (owner, key),
            )
            previous = await cursor.fetchone()
            if previous is not None:
                conversation_id = previous.get("conversation_id")
                if not isinstance(conversation_id, UUID):
                    raise RepositoryError("incompatible_state")
                return await live_parent(conn, conversation_id, owner)
            cursor = await conn.execute(
                "SELECT *,expires_at>clock_timestamp() AS unexpired "
                "FROM support_app.customer_selections WHERE ticket_hash=%s FOR UPDATE",
                (digest,),
            )
            raw = await cursor.fetchone()
            if raw is None:
                raise RepositoryError("invalid_selection")
            selection = SelectionRow.model_validate(raw)
            if (
                not selection.unexpired
                or selection.conversation_id is not None
                or selection.base_url != self.config.base_url
                or selection.account_id != self.config.account_id
                or selection.inbox_id != self.config.inbox_id
                or selection.contact_id != contact_id
            ):
                raise RepositoryError("invalid_selection")
            if selection.customer_id is not None:
                from veritycx.customers.source import CustomerDataError, load_customers

                try:
                    snapshot = await run_in_threadpool(load_customers, mode)
                    customer = snapshot.customer(selection.customer_id)
                    if (
                        snapshot.source_id != selection.customer_source_id
                        or customer.name != selection.customer_name
                    ):
                        raise RepositoryError("invalid_selection")
                except CustomerDataError:
                    raise RepositoryError("invalid_selection") from None
            parent = await insert_parent(
                conn,
                owner,
                key,
                corpus,
                selection.customer_id,
                selection.customer_source_id,
                selection.customer_name,
            )
            await conn.execute(
                "UPDATE support_app.customer_selections SET conversation_id=%s "
                "WHERE ticket_hash=%s",
                (parent.id, digest),
            )
            return parent
