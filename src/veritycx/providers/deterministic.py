"""Provide finite authored responses, explicitly distinct from live grounding evidence."""

from typing import Literal

from pydantic import Field

from veritycx.conversations.models import ClosedModel, VersionedModel, parse_json
from veritycx.knowledge.models import EvidenceSection
from veritycx.providers.protocol import Claim, ProviderRequest, ProviderResult
from veritycx.service.configuration import PROJECT_ROOT


class FixtureCase(ClosedModel):
    """Freeze expected fixture behavior without importing official benchmark tasks."""

    id: str
    question: str
    disposition: Literal["answer", "clarify", "abstain"]
    required_facts: list[str]
    source_ids: list[str]


class FixtureSet(VersionedModel):
    """Validate the complete finite synthetic scenario inventory."""

    provenance: str
    cases: list[FixtureCase] = Field(min_length=40, max_length=40)


def fixture_cases() -> tuple[FixtureCase, ...]:
    """Load only the fixed project-authored question file using strict decoding."""
    path = PROJECT_ROOT / "tests" / "support" / "fixtures" / "grounding.json"
    return tuple(FixtureSet.model_validate(parse_json(path.read_bytes())).cases)


def _record_summary(section: EvidenceSection) -> str:
    """Render the authored demo's scoped record evidence as facts, without generating claims."""
    value = parse_json(section.content.encode())
    if not isinstance(value, dict):
        return "The selected record evidence is unavailable."
    lines: list[str] = [section.title + ":"]
    coverage = value.get("coverage", value)
    if isinstance(coverage, dict):
        if isinstance(coverage.get("total_count"), int):
            lines.append(
                f"Matching dataset records: {coverage['total_count']}. "
                f"Shown: {coverage.get('displayed_count', 0)}. "
                f"Page: {coverage.get('page', 1)}."
            )
            if coverage.get("next_page") is not None:
                lines.append(f"Next page: {coverage['next_page']}.")
        if coverage.get("sum") is not None:
            lines.append(
                f"Recorded total: {coverage.get('currency') or ''}{coverage['sum']} "
                f"({coverage.get('aggregate_field', 'amount')})."
            )
        notes = coverage.get("notes")
        if isinstance(notes, list):
            lines.extend(note for note in notes if isinstance(note, str))
    records = value.get("records")
    if isinstance(records, list):
        for record in records:
            if isinstance(record, dict):
                lines.append(
                    "; ".join(
                        f"{key.replace('_', ' ')}: {fact}"
                        for key, fact in record.items()
                        if isinstance(key, str) and isinstance(fact, str | int | bool)
                    )
                )
    return "\n".join(lines)


class DeterministicProvider:
    """Return finite test responses with no network, tools or runtime fault switches."""

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        """Resolve one exact fixture question or abstain outside the authored inventory."""
        record_questions = {
            "what is my balance?",
            "what are my accounts?",
            "show my transactions.",
            "what is my credit card balance?",
            "what is my profile?",
            "what payments have i made?",
            "where is my card order?",
            "what is my dispute status?",
            "show next page.",
        }
        record_sections = tuple(s for s in request.evidence if s.source_kind == "customer")
        if (
            request.prompt_version == 4
            and request.question.casefold() in record_questions
            and record_sections
        ):
            claims: list[Claim] = []
            used = 0
            for section in record_sections:
                text = _record_summary(section)
                if used + len(text) + len(claims) > request.answer_text_limit - 160:
                    claims.append(
                        Claim(
                            text=(
                                "The offline demonstration shows a partial selection. "
                                "Ask a narrower record question for more detail."
                            ),
                            evidence_ids=(section.section_id,),
                        )
                    )
                    break
                claims.append(Claim(text=text, evidence_ids=(section.section_id,)))
                used += len(text)
            return ProviderResult(
                disposition="answer",
                claims=tuple(claims),
                model="deterministic-customer-fixture-v1",
            )
        case = next((case for case in fixture_cases() if case.question == request.question), None)
        if case is not None and case.disposition == "clarify":
            return ProviderResult(
                disposition="clarify",
                text="The sources conflict. Which policy version applies?",
                model="deterministic-fixture-v1",
            )
        available = {section.section_id for section in request.evidence}
        if case is None or case.disposition == "abstain" or not set(case.source_ids) <= available:
            return ProviderResult(
                disposition="abstain",
                text="The approved sources do not support an answer.",
                model="deterministic-fixture-v1",
            )
        return ProviderResult(
            disposition="answer",
            claims=tuple(
                Claim(text=fact, evidence_ids=tuple(case.source_ids))
                for fact in case.required_facts
            ),
            model="deterministic-fixture-v1",
        )
