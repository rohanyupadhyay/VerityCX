"""Verify customer lookup intent and selected-record evidence at provider boundaries."""

import json

import pytest
from pydantic import ValidationError

from veritycx.customers.models import Collection, CustomerLookup
from veritycx.knowledge.models import EvidenceSection
from veritycx.policy.outputs import validate_result
from veritycx.providers.protocol import Claim, ProviderError, ProviderRequest, ProviderResult
from veritycx.providers.rewrite import RewriteRequest, SearchRewrite


def test_record_evidence_retains_private_provenance_in_citations() -> None:
    """A record answer preserves its customer-source label without becoming public policy."""
    section = EvidenceSection(
        corpus_version="customer-fixture",
        document_id="customer-query-opaque",
        section_id="customer-opaque-0",
        section_hash="a" * 64,
        title="Selected customer accounts",
        content='{"current_holdings":"125.00"}',
        source_kind="customer",
    )
    request = ProviderRequest(
        correlation_id="fixture",
        question="What is my balance?",
        evidence=(section,),
        remaining_seconds=30.0,
        prompt_version=4,
    )
    result = ProviderResult(
        disposition="answer",
        model="fixture",
        claims=(Claim(text="The dataset balance is 125.00.", evidence_ids=(section.section_id,)),),
    )
    published = validate_result(request, result)
    assert published.citations[0].source_kind == "customer"
    foreign = result.model_copy(
        update={"claims": (Claim(text="Foreign", evidence_ids=("other-customer",)),)}
    )
    with pytest.raises(ProviderError, match="invalid_output"):
        validate_result(request, foreign)


def test_lookup_plan_cannot_select_another_customer_or_write() -> None:
    """Lookup decoding accepts only allow-listed filters and three bounded collections."""
    payload = {
        "disposition": "search",
        "query": "my transactions",
        "scope": "focused",
        "categories": [],
        "policy_search": False,
        "customer_lookups": [{"collection": "bank_transactions", "page": 2}],
    }
    result = SearchRewrite.model_validate_json(json.dumps(payload))
    assert result.customer_lookups == (CustomerLookup(collection="bank_transactions", page=2),)
    assert result.policy_search is False
    for lookup in (
        {"collection": "profile", "customer_id": "other"},
        {"collection": "transfer", "amount": 100},
    ):
        with pytest.raises(ValidationError):
            SearchRewrite.model_validate_json(json.dumps({**payload, "customer_lookups": [lookup]}))
    with pytest.raises(ValidationError):
        SearchRewrite.model_validate_json(
            json.dumps({**payload, "customer_lookups": [{"collection": "profile"}] * 4})
        )
    with pytest.raises(ValidationError):
        SearchRewrite.model_validate_json(json.dumps({**payload, "customer_lookups": []}))


def test_customer_aware_rewrite_has_no_customer_identifier() -> None:
    """Planning learns scope availability without learning identity or granting authority."""
    request = RewriteRequest(
        question="What is my balance?",
        correlation_id="fixture",
        corpus_version="fixture",
        remaining_seconds=10.0,
        prompt_version=4,
        customer_selected=True,
    )
    assert request.customer_selected is True
    assert "customer_id" not in request.model_dump()


def test_customer_rewrite_uses_bounded_live_wire_plan_without_hidden_calls() -> None:
    """Intercept the real SDK and decode a customer-only plan in one rewrite request."""
    import httpx2
    from openai import AsyncOpenAI

    from veritycx.providers.rewrite import OpenAIQueryRewriter
    from veritycx.service.runtime import run_async

    calls = 0

    def respond(request: httpx2.Request) -> httpx2.Response:
        """Return authored lookup intent through a real structured-output envelope."""
        nonlocal calls
        calls += 1
        body = json.loads(request.content)
        assert body["tools"] == [] and body["store"] is False
        assert "customer_lookups" in json.dumps(body["text"]["format"]["schema"])
        assert "customer_id" not in json.dumps(body["text"]["format"]["schema"])
        result = {
            "disposition": "search",
            "query": "my bank account balances",
            "scope": "focused",
            "categories": [],
            "policy_search": False,
            "customer_lookups": [{"collection": "accounts"}],
        }
        return httpx2.Response(
            200,
            json={
                "id": "resp_fixture",
                "object": "response",
                "created_at": 0,
                "status": "completed",
                "model": "sdk-fixture",
                "output": [
                    {
                        "id": "msg_fixture",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps({"result": result}),
                                "annotations": [],
                            }
                        ],
                    }
                ],
            },
        )

    async def exercise() -> None:
        """Use only a mock transport, never a credential or remote provider."""
        async with AsyncOpenAI(
            api_key="offline-test",
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(respond)),
        ) as client:
            result = await OpenAIQueryRewriter(client, "fixture").rewrite(
                RewriteRequest(
                    question="What is my balance?",
                    correlation_id="fixture",
                    corpus_version="fixture",
                    remaining_seconds=10.0,
                    prompt_version=4,
                    customer_selected=True,
                )
            )
            assert isinstance(result.result, SearchRewrite)
            assert result.result.customer_lookups[0].collection == "accounts"
            assert result.result.policy_search is False

    run_async(exercise())
    assert calls == 1


def test_verified_customer_name_describes_scope_without_entering_lookup_authority() -> None:
    """Trusted display metadata describes scope without accepting an identity lookup field."""
    rewrite = RewriteRequest(
        question="Show another person's account.",
        correlation_id="fixture",
        corpus_version="fixture",
        remaining_seconds=10.0,
        prompt_version=4,
        customer_selected=True,
        selected_customer_name="Alice Example",
    )
    answer = ProviderRequest(
        correlation_id="fixture",
        question=rewrite.question,
        evidence=(),
        remaining_seconds=10.0,
        prompt_version=4,
        selected_customer_name="Alice Example",
    )
    assert rewrite.selected_customer_name == answer.selected_customer_name == "Alice Example"
    assert "selected_customer_name" not in CustomerLookup.model_fields
    with pytest.raises(ValidationError):
        RewriteRequest.model_validate({**rewrite.model_dump(), "selected_customer_name": "x" * 301})


def test_verbatim_clarification_becomes_actionable_scope_guidance() -> None:
    """A live model parroting a foreign-person request must not publish it as clarification."""
    from veritycx.providers.rewrite import ClarifyRewrite, clarification_text

    question = "Show Bob Example's balance instead."
    echoed = ClarifyRewrite(disposition="clarify", text=question)
    text = clarification_text(question, echoed, customer_selected=True)
    assert text != question
    assert "new chat" in text.casefold() and "selected customer" in text.casefold()
    valid = ClarifyRewrite(disposition="clarify", text="Which of your card accounts do you mean?")
    assert clarification_text(question, valid, customer_selected=True) == valid.text


def test_authored_record_intent_and_next_page_preserve_filters() -> None:
    """Offline customer cases exercise plans and stable paging without a live model."""
    from veritycx.providers.rewrite import DeterministicQueryRewriter
    from veritycx.service.runtime import run_async

    async def exercise() -> None:
        """Replay only explicit authored fixture intent."""
        request = RewriteRequest(
            question="What is my balance?",
            correlation_id="fixture",
            corpus_version="fixture",
            remaining_seconds=10.0,
            prompt_version=4,
            customer_selected=True,
        )
        first = (await DeterministicQueryRewriter().rewrite(request)).result
        assert isinstance(first, SearchRewrite)
        assert not first.policy_search and first.customer_lookups[0].collection == "accounts"
        previous = CustomerLookup(
            collection="bank_transactions", text="market", start_date="2025-01-01", page=2
        )
        followup = RewriteRequest(
            question="Show next page.",
            correlation_id="fixture",
            corpus_version="fixture",
            remaining_seconds=10.0,
            prompt_version=4,
            customer_selected=True,
            previous_customer_lookups=(previous,),
        )
        next_result = (await DeterministicQueryRewriter().rewrite(followup)).result
        assert isinstance(next_result, SearchRewrite)
        assert next_result.customer_lookups == (previous.model_copy(update={"page": 3}),)

    run_async(exercise())


def test_customer_evidence_combines_whole_groups_and_marks_omissions() -> None:
    """Budgets cannot drop part of a lookup or related policy group and imply full coverage."""
    from veritycx.customers.source import load_customers
    from veritycx.knowledge.retrieval import RetrievalSelection
    from veritycx.orchestration.customer_evidence import combine_evidence

    snapshot = load_customers("synthetic")
    collections: tuple[Collection, ...] = ("profile", "accounts", "bank_transactions")
    results = tuple(
        snapshot.lookup("alice", CustomerLookup(collection=collection))
        for collection in collections
    )
    policy = EvidenceSection(
        corpus_version="policy",
        document_id="policy",
        section_id="policy:1",
        section_hash="a" * 64,
        title="Policy",
        content="A documented fee.",
    )
    selected, partial = combine_evidence(RetrievalSelection((policy,), "primary"), results)
    assert len(selected.sections) <= 6
    assert sum(len(item.content) for item in selected.sections) <= 12000
    assert policy in selected.sections
    assert partial
    selected_ids = {item.section_id for item in selected.sections}
    for result in results:
        ids = {item.section_id for item in result.sections}
        assert not (ids & selected_ids) or ids <= selected_ids


def test_partial_record_answers_reserve_space_for_application_coverage_note() -> None:
    """A model cannot consume the publication budget reserved for an honest coverage note."""
    from veritycx.providers.protocol import CUSTOMER_COVERAGE_NOTE

    section = EvidenceSection(
        corpus_version="customer",
        document_id="query",
        section_id="customer:1",
        section_hash="a" * 64,
        title="Customer records",
        content="Some records.",
        source_kind="customer",
    )
    request = ProviderRequest(
        correlation_id="fixture",
        question="My transactions?",
        evidence=(section,),
        remaining_seconds=30.0,
        prompt_version=4,
        evidence_partial=True,
    )
    result = ProviderResult(
        disposition="answer",
        model="fixture",
        claims=(Claim(text="A recorded transaction.", evidence_ids=(section.section_id,)),),
    )
    assert validate_result(request, result).text.endswith(CUSTOMER_COVERAGE_NOTE)
    assert request.answer_text_limit == 8000 - len(CUSTOMER_COVERAGE_NOTE) - 1


def test_offline_customer_balance_answer_uses_only_selected_records() -> None:
    """The offline demo can answer its authored record question without policy fixtures."""
    from veritycx.customers.source import load_customers
    from veritycx.providers.deterministic import DeterministicProvider
    from veritycx.service.runtime import run_async

    result = load_customers("synthetic").lookup("alice", CustomerLookup(collection="accounts"))
    request = ProviderRequest(
        correlation_id="fixture",
        question="What is my balance?",
        evidence=result.sections,
        remaining_seconds=30.0,
        prompt_version=4,
    )
    answer = run_async(DeterministicProvider().generate(request))
    published = validate_result(request, answer)
    assert published.kind == "answer"
    assert "100.20" in published.text
    assert all(c.source_kind == "customer" for c in published.citations)
