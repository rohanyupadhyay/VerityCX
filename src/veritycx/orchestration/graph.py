"""Execute policy and scoped read-only record answers under authoritative application rows."""

import asyncio
from functools import partial
from typing import Literal
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from veritycx.conversations.models import TurnResult
from veritycx.customers.models import CustomerLookup, LookupResult
from veritycx.customers.source import CustomerDataError, load_customers
from veritycx.knowledge.category_retrieval import select_scoped_evidence
from veritycx.knowledge.configuration import active_corpus
from veritycx.knowledge.retrieval import RetrievalSelection, recent_context
from veritycx.knowledge.scope import category_hints
from veritycx.observability.audit import commit_result
from veritycx.orchestration.customer_evidence import combine_evidence
from veritycx.orchestration.inference import InferenceCapacityError
from veritycx.orchestration.rag import RAGServices
from veritycx.orchestration.router import route_intent
from veritycx.orchestration.state import ConversationState
from veritycx.persistence.attempts import AttemptLedger, BudgetError
from veritycx.persistence.checkpoints import GuardedSaver
from veritycx.persistence.database import DatabasePool, transaction
from veritycx.persistence.escalations import (
    consumed_pause,
    ensure_pause,
    fail_resume,
    finalize_resume,
)
from veritycx.persistence.models import TurnRow, WorkJob
from veritycx.persistence.repository import RepositoryError, worker_guard
from veritycx.persistence.rewrites import RewriteLedger
from veritycx.policy.outputs import validate_result
from veritycx.policy.sources import SourceError
from veritycx.providers.execution import invoke_provider
from veritycx.providers.protocol import (
    ContextMessage,
    KnowledgeProvider,
    ProviderError,
    ProviderRequest,
)
from veritycx.providers.rewrite import (
    REWRITE_RETRY_TEXT,
    ClarifyRewrite,
    RewriteRequest,
    RewriteResult,
    SearchRewrite,
    clarification_text,
)
from veritycx.providers.rewrite_execution import invoke_rewriter
from veritycx.service.configuration import Settings


async def execute_job(
    pool: DatabasePool,
    job: WorkJob,
    settings: Settings,
    provider: KnowledgeProvider,
    *,
    rag: RAGServices,
) -> None:
    """Execute or restore one fenced graph; HTTP state and provider output grant no authority."""
    async with transaction(pool) as conn:
        parent = await worker_guard(conn, job)
        cursor = await conn.execute("SELECT * FROM support_app.turns WHERE id=%s", (job.turn_id,))
        turn = TurnRow.model_validate(await cursor.fetchone())
        cursor = await conn.execute(
            "SELECT correlation_id FROM support_app.audit WHERE turn_id=%s", (turn.id,)
        )
        audit = await cursor.fetchone()
        correlation = audit.get("correlation_id") if audit else None
        if not isinstance(correlation, UUID):
            raise RepositoryError("incompatible_state")
        cursor = await conn.execute(
            "SELECT * FROM support_app.turns WHERE conversation_id=%s "
            "AND sequence<%s AND status='completed' ORDER BY sequence",
            (parent.id, turn.sequence),
        )
        history = [TurnRow.model_validate(row) for row in await cursor.fetchall()]
        previous_lookups: tuple[CustomerLookup, ...] = ()
        if history:
            cursor = await conn.execute(
                "SELECT result_json FROM support_app.query_rewrites WHERE turn_id=%s "
                "AND status='succeeded'",
                (history[-1].id,),
            )
            previous_row = await cursor.fetchone()
            previous_json = previous_row.get("result_json") if previous_row else None
            if isinstance(previous_json, str):
                try:
                    previous_rewrite = RewriteResult.model_validate_json(previous_json)
                    if isinstance(previous_rewrite.result, SearchRewrite):
                        previous_lookups = previous_rewrite.result.customer_lookups
                except ValueError:
                    # Historical incompatible plans cannot grant lookup or paging authority.
                    previous_lookups = ()
    if turn.status in {"completed", "failed"} and (
        turn.result is None or turn.result.kind != "escalation"
    ):
        return
    context: list[ContextMessage] = []
    for previous in history:
        context.append(ContextMessage(role="user", text=previous.text))
        if previous.result:
            context.append(ContextMessage(role="assistant", text=previous.result.text))
    initial: ConversationState = {
        "schema_version": 1,
        "conversation_id": str(parent.id),
        "job_id": str(job.id),
        "turn_id": str(turn.id),
        "corpus_version": parent.corpus_version,
        "route": "pending",
        "evidence_ids": [],
        "provider_result_id": None,
        "pause_id": None,
        "input_context": [message.model_dump() for message in recent_context(context)],
    }

    async def security(state: ConversationState) -> ConversationState:
        """Recheck current database authority before any retrieval or provider execution."""
        async with transaction(pool) as connection:
            await worker_guard(connection, job)
        return state

    async def router(state: ConversationState) -> ConversationState:
        """Route accepted application input deterministically without any provider call."""
        return {**state, "route": route_intent(turn.text)}

    knowledge_phase = "sources"
    answer_prompt_version: Literal[3, 4] = 3

    def customer_lookups(requests: tuple[CustomerLookup, ...]) -> tuple[LookupResult, ...]:
        """Read only the durable customer's verified source, off the worker event loop."""
        if parent.customer_id is None or parent.customer_source_id is None:
            raise CustomerDataError("unknown_customer")
        snapshot = load_customers(settings.corpus_mode)
        if snapshot.source_id != parent.customer_source_id:
            raise CustomerDataError("customer_source_changed")
        return tuple(snapshot.lookup(parent.customer_id, request) for request in requests)

    async def knowledge_flow(state: ConversationState) -> ConversationState:
        """Retrieve only reviewed evidence and use the durable provider attempt ledger."""
        nonlocal knowledge_phase, answer_prompt_version
        try:
            manifest, corpus = await rag.inference.run(partial(active_corpus, settings.corpus_mode))
            if manifest.corpus_version != parent.corpus_version:
                raise SourceError("corpus_changed")
            if (
                manifest.retrieval_resources != rag.normalizer.identity
                or manifest.catalog_index is None
            ):
                raise SourceError("retrieval_upgrade_required")
            rewrite_ledger = RewriteLedger(pool)
            knowledge_phase = "rewrite"
            try:
                rewrite = await invoke_rewriter(
                    rag.rewriter,
                    rewrite_ledger,
                    job,
                    RewriteRequest(
                        question=turn.text,
                        context=recent_context(context),
                        correlation_id=str(correlation),
                        corpus_version=parent.corpus_version,
                        remaining_seconds=60.0,
                        available_categories=category_hints(manifest.catalog_index),
                        prompt_version=4,
                        customer_selected=parent.customer_id is not None,
                        selected_customer_name=parent.customer_name,
                        previous_customer_lookups=previous_lookups,
                    ),
                    settings.effective_rewrite_model,
                )
            except (ProviderError, BudgetError) as error:
                category = error.category if isinstance(error, ProviderError) else str(error)
                await commit_result(
                    pool,
                    job,
                    TurnResult(
                        kind="error",
                        text=REWRITE_RETRY_TEXT,
                        failure_category="rewrite_" + category,
                    ),
                    "knowledge",
                )
                return state
            if isinstance(rewrite.result, ClarifyRewrite):
                await commit_result(
                    pool,
                    job,
                    TurnResult(
                        kind="clarify",
                        text=clarification_text(
                            turn.text,
                            rewrite.result,
                            customer_selected=parent.customer_id is not None,
                        ),
                    ),
                    "knowledge",
                )
                return state
            knowledge_phase = "retrieval"
            plan = rewrite.result
            if plan.customer_lookups and parent.customer_id is None:
                await commit_result(
                    pool,
                    job,
                    TurnResult(
                        kind="clarify",
                        text=(
                            "Start a new chat and select a customer to ask about their records. "
                            "You can continue asking general policy questions here."
                        ),
                    ),
                    "knowledge",
                )
                return state
            selection = (
                await rag.inference.run(
                    partial(
                        select_scoped_evidence,
                        turn.text,
                        rewrite.result.query,
                        corpus,
                        search_scope=rewrite.result.search_scope(),
                        catalog_index=manifest.catalog_index,
                        normalizer=rag.normalizer,
                        expander=rag.expander,
                    )
                )
                if plan.policy_search
                else RetrievalSelection((), "empty")
            )
            evidence_partial = False
            if plan.customer_lookups:
                try:
                    records = await rag.inference.run(
                        partial(customer_lookups, plan.customer_lookups)
                    )
                except CustomerDataError as error:
                    await commit_result(
                        pool,
                        job,
                        TurnResult(
                            kind="unavailable",
                            text=(
                                "The selected customer's records are unavailable or the dataset "
                                "has changed. Start a new chat after the customer data "
                                "is available. "
                                "General policy questions remain supported."
                            ),
                            failure_category=str(error),
                        ),
                        "knowledge",
                    )
                    return state
                selection, evidence_partial = combine_evidence(selection, records)
                answer_prompt_version = 4
            await rewrite_ledger.record_retrieval(job, selection)
            selected = selection.sections
            if not selected:
                needs_narrower_scope = (
                    selection.context is not None
                    and selection.context.coverage is not None
                    and selection.context.coverage.eligible_document_count > 0
                )
                await commit_result(
                    pool,
                    job,
                    TurnResult(
                        kind="clarify" if needs_narrower_scope else "abstain",
                        text=(
                            "Please narrow the category or policy question so I can cite "
                            "the relevant sources."
                        )
                        if needs_narrower_scope
                        else "The approved sources do not support an answer.",
                    ),
                    "knowledge",
                )
                return state
            knowledge_phase = "answer"
            request = ProviderRequest(
                correlation_id=str(correlation),
                question=turn.text,
                rewritten_query=rewrite.result.query,
                context=recent_context(context),
                evidence=tuple(selected),
                remaining_seconds=60.0,
                search_context=selection.context,
                prompt_version=answer_prompt_version,
                evidence_partial=evidence_partial,
                selected_customer_name=parent.customer_name,
            )
            result = await invoke_provider(provider, AttemptLedger(pool), job, request)
            await commit_result(
                pool,
                job,
                validate_result(request, result),
                "knowledge",
                result,
                prompt_version=request.prompt_version,
            )
            return {
                **state,
                "evidence_ids": [item.section_id for item in selected],
                "provider_result_id": str(turn.id),
            }
        except (SourceError, ProviderError, BudgetError, InferenceCapacityError) as error:
            category = error.category if isinstance(error, ProviderError) else str(error)
            await commit_result(
                pool,
                job,
                TurnResult(
                    kind="error",
                    text=(
                        "An answer could not be completed. "
                        "You may submit a new question to try again."
                    ),
                    failure_category=category,
                ),
                "knowledge",
                prompt_version=answer_prompt_version if knowledge_phase == "answer" else None,
            )
            return state

    async def knowledge(state: ConversationState) -> ConversationState:
        """Apply the original database-time deadline to source checks and NLP as well."""
        nonlocal knowledge_phase
        knowledge_phase = "sources"
        async with transaction(pool) as connection:
            await worker_guard(connection, job)
            cursor = await connection.execute(
                "SELECT EXTRACT(EPOCH FROM (deadline_at-clock_timestamp()))::double precision "
                "AS remaining FROM support_app.turns WHERE id=%s AND status='running'",
                (job.turn_id,),
            )
            budget = await cursor.fetchone()
        remaining = budget.get("remaining") if budget else None
        if not isinstance(remaining, float):
            raise RepositoryError("incompatible_state")
        try:
            if remaining <= 0:
                raise TimeoutError
            async with asyncio.timeout(min(60.0, remaining)):
                return await knowledge_flow(state)
        except TimeoutError:
            rewriting = knowledge_phase == "rewrite"
            await commit_result(
                pool,
                job,
                TurnResult(
                    kind="error",
                    text=REWRITE_RETRY_TEXT
                    if rewriting
                    else (
                        "An answer could not be completed. "
                        "You may submit a new question to try again."
                    ),
                    failure_category="rewrite_timeout" if rewriting else "timeout",
                ),
                "knowledge",
                prompt_version=answer_prompt_version if knowledge_phase == "answer" else None,
            )
            return state

    async def limited(state: ConversationState) -> ConversationState:
        """Explain unsupported intents without inventing an account action or human notification."""
        route = state["route"]
        if route == "clarify":
            result = TurnResult(
                kind="clarify", text="Please clarify the banking policy you want explained."
            )
        elif route == "human":
            result = TurnResult(
                kind="unavailable",
                text="Human escalation is not implemented yet. Nobody has been notified.",
            )
        else:
            result = TurnResult(
                kind="unavailable",
                text=(
                    "Account and transaction operations are unavailable. "
                    "No banking records were changed."
                ),
            )
        await commit_result(pool, job, result, route)
        return state

    async def human(state: ConversationState) -> ConversationState:
        """Persist a truthful pause and accept only a server-authorized continuation."""
        pause = (
            (await consumed_pause(pool, job))[0]
            if job.kind == "resume"
            else await ensure_pause(pool, job)
        )
        decision = interrupt({"pause_id": str(pause.pause_id), "delivery": "not_connected"})
        if job.kind != "resume" or decision != {
            "pause_id": str(pause.pause_id),
            "continue_automation": True,
        }:
            raise RepositoryError("incompatible_state")
        return {**state, "job_id": str(job.id), "route": "resumed", "pause_id": None}

    def branch(state: ConversationState) -> str:
        """Choose only a reviewed node; state cannot select arbitrary graph commands."""
        return state["route"] if state["route"] in {"knowledge", "human"} else "limited"

    graph = StateGraph(ConversationState)
    graph.add_node("security", security)
    graph.add_node("route", router)
    graph.add_node("knowledge", knowledge)
    graph.add_node("limited", limited)
    graph.add_node("human", human)
    graph.add_edge(START, "security")
    graph.add_edge("security", "route")
    graph.add_conditional_edges(
        "route", branch, {"knowledge": "knowledge", "limited": "limited", "human": "human"}
    )
    graph.add_edge("knowledge", END)
    graph.add_edge("limited", END)
    graph.add_edge("human", END)
    pause_origin = await consumed_pause(pool, job) if job.kind == "resume" else None
    async with pool.connection() as connection:
        saver = GuardedSaver(
            connection, job, parent.corpus_version, pause_origin[1] if pause_origin else None
        )
        with tracing_context(enabled=False):
            compiled = graph.compile(checkpointer=saver)
            config: RunnableConfig = {
                "configurable": {"thread_id": str(parent.id), "checkpoint_ns": ""}
            }
            if pause_origin:
                if not job.checkpoint_id:
                    await compiled.ainvoke(initial, config=config)
                snapshot = await compiled.aget_state(config)
                if snapshot.values.get("route") != "resumed":
                    if not snapshot.interrupts:
                        await fail_resume(pool, job)
                        return
                    expected = {
                        "pause_id": str(pause_origin[0].pause_id),
                        "delivery": "not_connected",
                    }
                    if len(snapshot.interrupts) != 1 or snapshot.interrupts[0].value != expected:
                        raise RepositoryError("incompatible_state")
                    await compiled.ainvoke(
                        Command(
                            resume={
                                "pause_id": str(pause_origin[0].pause_id),
                                "continue_automation": True,
                            }
                        ),
                        config=config,
                    )
                final = await compiled.aget_state(config)
                if final.next or final.interrupts or final.values.get("route") != "resumed":
                    raise RepositoryError("incompatible_state")
            else:
                await compiled.ainvoke(None if job.checkpoint_id else initial, config=config)
    if pause_origin:
        await finalize_resume(pool, job)
