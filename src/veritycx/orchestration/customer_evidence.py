"""Budget combined record and policy evidence without splitting related source groups."""

from veritycx.customers.models import LookupResult
from veritycx.knowledge.models import EvidenceSection
from veritycx.knowledge.retrieval import RetrievalSelection
from veritycx.knowledge.scope import CategoryCoverage


def combine_evidence(
    policy: RetrievalSelection, records: tuple[LookupResult, ...]
) -> tuple[RetrievalSelection, bool]:
    """Retain whole lookups and related policy groups and disclose any omissions."""
    if not records:
        return policy, False
    policy_groups: dict[str, list[EvidenceSection]] = {}
    for section in policy.sections:
        policy_groups.setdefault(section.title.casefold(), []).append(section)
    groups = list(policy_groups.values())
    chosen: list[EvidenceSection] = []
    included_policy: set[str] = set()

    def include(group: tuple[EvidenceSection, ...] | list[EvidenceSection]) -> bool:
        """Append a complete group only when both independent evidence caps allow it."""
        if len(chosen) + len(group) > 6 or sum(len(s.content) for s in (*chosen, *group)) > 12000:
            return False
        chosen.extend(group)
        included_policy.update(s.section_id for s in group if s.source_kind == "policy")
        return True

    # Reserve space for at least one requested record query when policies are present.
    if groups and len(groups[0]) + len(records[0].sections) <= 6:
        include(groups.pop(0))
    partial = any(result.partial for result in records)
    for result in records:
        if not include(result.sections):
            partial = True
    for group in groups:
        if not include(group):
            partial = True
    partial = partial or len(included_policy) < len(policy.sections)
    context = policy.context
    if context is not None and context.coverage is not None:
        represented = len({s.document_id for s in chosen if s.source_kind == "policy"})
        coverage = context.coverage
        context = context.model_copy(
            update={
                "coverage": CategoryCoverage(
                    eligible_document_count=coverage.eligible_document_count,
                    represented_document_count=represented,
                    coverage_truncated=represented < coverage.eligible_document_count,
                )
            }
        )
    return RetrievalSelection(
        tuple(chosen), "primary", policy.expanded_term_count, context
    ), partial
