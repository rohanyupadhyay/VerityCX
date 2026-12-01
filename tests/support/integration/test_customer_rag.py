"""Exercise customer-scoped rewriting, evidence and continuity through real worker boundaries."""

from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from veritycx.conversations.models import TurnResult
from veritycx.customers import source
from veritycx.customers.models import CustomerLookup
from veritycx.customers.source import load_customers
from veritycx.knowledge.configuration import active_corpus
from veritycx.orchestration import graph
from veritycx.orchestration.rag import deterministic_rag
from veritycx.orchestration.worker import process_job
from veritycx.persistence.database import DatabasePool, database_pool
from veritycx.persistence.models import ConversationRow, TurnRow
from veritycx.persistence.repository import Repository
from veritycx.providers.protocol import Claim, ProviderRequest, ProviderResult
from veritycx.providers.rewrite import RewriteRequest, RewriteResult, SearchRewrite
from veritycx.service.configuration import Settings
from veritycx.service.runtime import run_async

pytestmark = pytest.mark.support_db


class CustomerRewrite:
    """Record trusted rewrite inputs while returning a finite authored lookup plan."""

    def __init__(self, *lookups: CustomerLookup, policy_search: bool = False) -> None:
        """Choose fixed fixture lookups without introducing customer identity into the plan."""
        self.lookups = lookups
        self.policy_search = policy_search
        self.calls: list[RewriteRequest] = []

    async def rewrite(self, request: RewriteRequest) -> RewriteResult:
        """Return one closed focused plan and preserve the actual current rewrite request."""
        self.calls.append(request)
        return RewriteResult(
            result=SearchRewrite(
                disposition="search",
                query="Cedar card replacement fee" if self.policy_search else request.question,
                scope="focused",
                categories=(),
                customer_lookups=self.lookups,
                policy_search=self.policy_search,
            ),
            model="customer-rewrite-fixture",
        )


class CustomerAnswer:
    """Capture only authored evidence and cite every selected section through the real validator."""

    def __init__(self) -> None:
        """Start an empty inventory of synthetic answer requests."""
        self.calls: list[ProviderRequest] = []

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        """Build bounded fixture claims using only references supplied by the worker."""
        self.calls.append(request)
        return ProviderResult(
            disposition="answer",
            claims=tuple(
                Claim(text="Fixture evidence: " + section.title, evidence_ids=(section.section_id,))
                for section in request.evidence
            ),
            model="customer-answer-fixture",
        )


async def selected_parent(repository: Repository, owner: UUID, customer_id: str) -> ConversationRow:
    """Bind one authored persona to the active policy corpus through the real repository."""
    manifest, _ = active_corpus("synthetic")
    snapshot = load_customers("synthetic")
    customer = snapshot.customer(customer_id)
    return await repository.create(
        owner,
        uuid4(),
        manifest.corpus_version,
        customer_id=customer.id,
        customer_source_id=snapshot.source_id,
        customer_name=customer.name,
    )


async def customer_turn(
    pool: DatabasePool,
    repository: Repository,
    parent: ConversationRow,
    question: str,
    rewrite: CustomerRewrite,
    answer: CustomerAnswer,
) -> tuple[UUID, TurnResult]:
    """Accept, claim and process one actual durable turn and return its validated public result."""
    turn = await repository.accept(parent.owner_id, parent.id, uuid4(), question)
    job = await repository.claim(uuid4(), conversation_id=parent.id)
    assert job is not None
    await process_job(
        pool, job, Settings(), answer, rag=replace(deterministic_rag(), rewriter=rewrite)
    )
    async with pool.connection() as conn:
        row = await (
            await conn.execute(
                "SELECT * FROM support_app.turns WHERE id=%s",
                (turn.id,),
            )
        ).fetchone()
    assert row is not None
    completed = TurnRow.model_validate(row)
    assert completed.result is not None
    return turn.id, completed.result


def forbid_customer_reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Make any attempted source read visible through either supported import binding."""
    reads: list[str] = []

    def forbidden(mode: str) -> source.CustomerSnapshot:
        reads.append(mode)
        raise source.CustomerDataError("customer_source_unavailable")

    monkeypatch.setattr(source, "load_customers", forbidden)
    monkeypatch.setattr(graph, "load_customers", forbidden, raising=False)
    return reads


@pytest.mark.parametrize(
    "customer_id,owned_account,foreign_account,owned_balance,foreign_balance",
    [
        ("alice", "alice-bank", "bob-bank", "100.20", "999.00"),
        ("bob", "bob-bank", "alice-bank", "999.00", "100.20"),
    ],
)
def test_selected_worker_reads_only_durable_customer(
    test_database_url: str,
    customer_id: str,
    owned_account: str,
    foreign_account: str,
    owned_balance: str,
    foreign_balance: str,
) -> None:
    """The same record plan produces only the durable parent's customer evidence and citations."""

    async def exercise() -> None:
        async with database_pool(test_database_url) as pool:
            repository = Repository(pool)
            parent = await selected_parent(repository, uuid4(), customer_id)
            rewrite, answer = (
                CustomerRewrite(CustomerLookup(collection="accounts")),
                CustomerAnswer(),
            )
            _, result = await customer_turn(
                pool, repository, parent, "What is my account balance?", rewrite, answer
            )
            assert len(rewrite.calls) == 1 and rewrite.calls[0].customer_selected
            assert rewrite.calls[0].prompt_version == 4
            assert rewrite.calls[0].selected_customer_name == parent.customer_name
            assert len(answer.calls) == 1 and answer.calls[0].prompt_version == 4
            assert answer.calls[0].selected_customer_name == parent.customer_name
            evidence = answer.calls[0].evidence
            facts = "\n".join(section.content for section in evidence)
            assert owned_account in facts and owned_balance in facts
            assert foreign_account not in facts and foreign_balance not in facts
            assert evidence and all(section.source_kind == "customer" for section in evidence)
            assert result.kind == "answer" and result.citations
            assert all(citation.source_kind == "customer" for citation in result.citations)
            assert {citation.section_id for citation in result.citations} == {
                section.section_id for section in evidence
            }

    run_async(exercise())


def test_no_customer_personal_question_skips_records_and_answer_provider(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unselected record question asks for a fresh selection without source access."""

    async def exercise() -> None:
        manifest, _ = active_corpus("synthetic")
        async with database_pool(test_database_url) as pool:
            repository = Repository(pool)
            parent = await repository.create(uuid4(), uuid4(), manifest.corpus_version)
            reads = forbid_customer_reads(monkeypatch)
            rewrite, answer = (
                CustomerRewrite(CustomerLookup(collection="accounts")),
                CustomerAnswer(),
            )
            _, result = await customer_turn(
                pool, repository, parent, "What is my balance?", rewrite, answer
            )
            assert len(rewrite.calls) == 1 and not rewrite.calls[0].customer_selected
            assert not reads and not answer.calls
            assert result.kind in {"clarify", "unavailable"}
            assert "select" in result.text.casefold() and "customer" in result.text.casefold()
            assert not result.citations

    run_async(exercise())


def test_selected_policy_question_survives_unavailable_customer_source(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pure policy support never opens customer data even when the parent has a customer binding."""

    async def exercise() -> None:
        async with database_pool(test_database_url) as pool:
            repository = Repository(pool)
            parent = await selected_parent(repository, uuid4(), "alice")
            reads = forbid_customer_reads(monkeypatch)
            rewrite, answer = CustomerRewrite(policy_search=True), CustomerAnswer()
            _, result = await customer_turn(
                pool, repository, parent, "What is the Cedar card replacement fee?", rewrite, answer
            )
            assert not reads
            assert len(rewrite.calls) == 1 and rewrite.calls[0].customer_selected
            assert len(answer.calls) == 1 and result.kind == "answer"
            assert answer.calls[0].evidence
            assert all(section.source_kind == "policy" for section in answer.calls[0].evidence)
            assert result.citations and all(
                citation.source_kind == "policy" for citation in result.citations
            )

    run_async(exercise())


@pytest.mark.parametrize("unavailable", [False, True])
def test_customer_record_source_drift_or_loss_stops_before_answer(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    unavailable: bool,
) -> None:
    """Missing or changed records fail explicitly without substituting another source/customer."""

    async def exercise() -> None:
        manifest, _ = active_corpus("synthetic")
        snapshot = load_customers("synthetic")
        alice = snapshot.customer("alice")
        async with database_pool(test_database_url) as pool:
            repository = Repository(pool)
            parent = await repository.create(
                uuid4(),
                uuid4(),
                manifest.corpus_version,
                customer_id=alice.id,
                customer_name=alice.name,
                customer_source_id=snapshot.source_id if unavailable else "changed-source",
            )
            if unavailable:
                reads = forbid_customer_reads(monkeypatch)
            else:
                reads = []
            rewrite, answer = (
                CustomerRewrite(CustomerLookup(collection="accounts")),
                CustomerAnswer(),
            )
            _, result = await customer_turn(
                pool, repository, parent, "What is my account balance?", rewrite, answer
            )
            assert len(rewrite.calls) == 1 and rewrite.calls[0].customer_selected
            assert not answer.calls and not result.citations
            assert result.kind == "unavailable"
            assert result.failure_category in {
                "customer_source_changed",
                "customer_source_unavailable",
            }
            if unavailable:
                assert reads
            stored = await repository.get(parent.owner_id, parent.id)
            assert (
                stored.customer_id == alice.id
                and stored.customer_source_id == parent.customer_source_id
            )

    run_async(exercise())


def test_mixed_worker_evidence_respects_combined_bounds_and_source_kinds(
    test_database_url: str,
) -> None:
    """Mixed policy/record requests share the existing bounded evidence and publication budget."""

    async def exercise() -> None:
        async with database_pool(test_database_url) as pool:
            repository = Repository(pool)
            parent = await selected_parent(repository, uuid4(), "alice")
            rewrite = CustomerRewrite(
                CustomerLookup(collection="accounts"),
                CustomerLookup(collection="bank_transactions"),
                CustomerLookup(collection="credit_card_accounts"),
                policy_search=True,
            )
            answer = CustomerAnswer()
            _, result = await customer_turn(
                pool,
                repository,
                parent,
                "What are my balances and transactions, "
                "and what is the Cedar card replacement fee?",
                rewrite,
                answer,
            )
            assert len(answer.calls) == 1 and result.kind == "answer"
            evidence = answer.calls[0].evidence
            assert 2 <= len(evidence) <= 6
            assert {section.source_kind for section in evidence} == {"policy", "customer"}
            assert sum(len(section.content) for section in evidence) <= 12000
            assert all(len(section.content) <= 2000 for section in evidence)
            assert {citation.source_kind for citation in result.citations} == {"policy", "customer"}
            assert "bob-bank" not in "\n".join(section.content for section in evidence)
            assert {citation.section_id for citation in result.citations} == {
                section.section_id for section in evidence
            }

    run_async(exercise())


def test_next_page_uses_durable_previous_lookup_after_worker_reconstruction(
    test_database_url: str,
) -> None:
    """A fresh graph and rewriter recover scoped filters/page from completed journal data."""

    async def exercise() -> None:
        async with database_pool(test_database_url) as pool:
            repository = Repository(pool)
            parent = await selected_parent(repository, uuid4(), "alice")
            first_lookup = CustomerLookup(
                collection="bank_transactions",
                account_id="alice-bank",
                text="Market",
                status="posted",
                start_date="2025-01-01",
                end_date="2025-01-07",
                page=1,
                page_size=5,
                aggregate="count",
            )
            first_rewrite, first_answer = CustomerRewrite(first_lookup), CustomerAnswer()
            first_turn, first_result = await customer_turn(
                pool,
                repository,
                parent,
                "What are my posted Market transactions in January 2025?",
                first_rewrite,
                first_answer,
            )
            assert (
                first_result.kind == "answer"
                and not first_rewrite.calls[0].previous_customer_lookups
            )
            second_lookup = first_lookup.model_copy(update={"page": 2})
            next_rewrite, next_answer = CustomerRewrite(second_lookup), CustomerAnswer()
            second_turn, second_result = await customer_turn(
                pool, repository, parent, "What is on the next page?", next_rewrite, next_answer
            )
            assert second_result.kind == "answer" and len(next_rewrite.calls) == 1
            assert next_rewrite.calls[0].previous_customer_lookups == (first_lookup,)
            assert next_rewrite.calls[0].customer_selected
            assert len(next_answer.calls) == 1
            facts = "\n".join(section.content for section in next_answer.calls[0].evidence)
            assert "alice-tx-1" in facts and "alice-tx-2" in facts
            assert "alice-tx-7" not in facts and "bob-tx" not in facts
            async with pool.connection() as conn:
                cursor = await conn.execute(
                    "SELECT turn_id,prompt_version,result_json FROM "
                    "support_app.query_rewrites WHERE turn_id IN (%s,%s)",
                    (first_turn, second_turn),
                )
                rows = await cursor.fetchall()
            assert len(rows) == 2
            for row in rows:
                assert row["prompt_version"] == 4
                wire = row["result_json"]
                assert isinstance(wire, str)
                journal = RewriteResult.model_validate_json(wire)
                assert isinstance(journal.result, SearchRewrite)
                assert journal.result.customer_lookups == (
                    first_lookup if row["turn_id"] == first_turn else second_lookup,
                )

    run_async(exercise())
