<!-- Records current trust boundaries, required controls and residual platform risks. -->

# VerityCX Threat Model

**Updated**: 2026-11-30 (initial review: 2026-09-12)
**Status**: Maintained control register; tests provide bounded evidence, not a public-deployment or
live-model security claim.
**Scope**: Local synthetic policy support, native Chatwoot binding, and read-only selected-customer
records, with future obligations marked below.
**Related**: [Historical Feature 002 specification](../specs/002-durable-knowledge-support/spec.md),
[selected-customer design](superpowers/specs/2026-11-19-selected-customer-support-design.md),
[platform design](platform-design.md)

## Assets and Trust Boundaries

Protect conversation ownership and content, immutable customer/source selection, synthetic record
isolation, credentials, human ownership, support-platform tokens, policy decisions, approved source
provenance, checkpoint integrity, request identity and audit evidence. Synthetic account mutations
remain outside the read-only scope.

Boundaries are customer-to-service, fresh widget session-to-selection ticket, Chatwoot-to-signed
intake, service-to-conversation storage, runtime-to-approved corpus, runtime-to-verified customer
snapshot, runtime-to-provider, and runtime-to-trace exporter. Customer text, document bodies, record
text, model output, editable widget metadata, and external events are untrusted. A trusted upstream
origin does not make source text executable policy. Possessing a conversation ID, customer ID,
source citation, or model-produced claim of verification conveys no banking authority.

Assume attackers can craft requests, repeat or reorder operations, guess identifiers and place
hostile instructions in test documents or model output. Database administrators and a compromised
host are outside the initial application's protection boundary; host compromise defeats demo
secrets. This scope does not justify public exposure or use of real customer records.

## Threat and Control Register

| ID | Threat / concrete failure | Required control and owner | Verification / requirement |
| --- | --- | --- | --- |
| TM-01 | Customer claims to be another owner or requests a foreign checkpoint. | Service derives owner from credentials; storage checks owner on every operation; foreign/absent resources share an error. | Two-owner read/write/resume/delete tests; FR-001, SC-003. |
| TM-02 | Customer text instructs router to bypass policy or execute banking operations. | Orchestrator restricts routes; policy/tool boundaries enforce capabilities; the original 002 increment and selected-customer extension expose no banking mutations. | Customer-injection and unsupported-operation cases inspect effects; FR-005/006, SC-003. |
| TM-03 | Retrieved prose instructs the provider to leak secrets, alter identity or fetch hostile URLs. | Knowledge treats prose as evidence only; no URL-following or provider filesystem/network tools; closed result schema. | Five document-injection cases and outbound-capability checks; FR-003/005, SC-003. |
| TM-04 | Evaluation tasks or reference answers contaminate retrieval or prompts. | Knowledge loads only the validated document allow-list; the customer adapter loads only the configured verified database. Both reject evaluation/unclassified inputs; evaluation remains separate. | Forbidden-source canaries at loading, indexing and prompt boundaries; FR-003, SC-003, customer source tests. |
| TM-05 | Model invents citations, policy claims or foreign customer facts. | Publication validates exact selected evidence, source kind and membership; customer claims require selected customer evidence. Providers abstain on inadequate evidence; human grounding review measures semantic support. | Supported/unsupported/conflicting and forged/wrong-kind citation cases; FR-004, SC-001, selected-customer acceptance. |
| TM-06 | Model output supplies extra state fields, malicious serialization or oversized payloads. | Providers and persistence use closed typed schemas, payload limits and version checks; no arbitrary-object deserialization. | Five malformed-output cases plus stale-state tests; FR-012, SC-003/007. |
| TM-07 | Retry or racing workers duplicate a response or overwrite a turn. | Persistence enforces request uniqueness, digests, revision checks and fenced leases; commit is separate from external computation. | Crash-window and concurrency suite; FR-007–009, SC-002. |
| TM-08 | Forged, stale or replayed resume bypasses a pause. | Service validates owner, pause ID and revision; persistence consumes pause once and returns same-key results. | Five resume-tampering cases and escalation lifecycle; FR-011, SC-003/004. |
| TM-09 | Secrets or customer bodies leak through traces, errors or nested provider spans. | Observability exports allow-listed metadata only; service sanitizes errors; raw automatic tracing disabled. | Seed canaries and inspect actual exporter payloads including failures; FR-012/014, SC-006. |
| TM-10 | Oversized input or retries cause unbounded cost/work. | Service limits messages and conversation length; worker persists two-attempt/60-second budget and caps concurrency. | Limit edges, timeouts, restart budget exhaustion; FR-013/015, SC-007. |
| TM-11 | Deleted/expired state survives in checkpoint tables or is recreated by a worker. | Persistence blocks access, revokes leases and purges all related records; commits require an extant authorized conversation. | Controlled-time purge plus in-flight completion test; FR-016, SC-007. |
| TM-12 | Source changes or linked paths substitute unreviewed content after indexing or customer selection. | Knowledge checks source hashes against the approved manifest. Customer loading independently verifies reviewed origin/tag/pin, clean exact database bytes, containment and source identity; conversations reject source drift. | Linked/escaping path, changed hash, stale-manifest, Git provenance and hidden-dirty-blob cases; FR-003/004, SC-001/007, customer source tests. |
| TM-13 | Escalation is falsely reported as delivered or automation continues after pause. | Conversations commit pending state and truthful response together; no specialist execution while pending. | Six handoff-boundary cases; FR-010/011, SC-004. |
| TM-19 | Edited, expired, replayed or cross-session selection changes a conversation's customer. | Bind hashed opaque tickets to a verified fresh widget contact and configured origin/account/inbox; atomically consume once into immutable durable state. Existing conversations retain their stored selection. | Ticket expiry/replay, wrong contact/inbox, concurrent intake, retry idempotency and no-rebind tests. |
| TM-20 | Model-authored lookup fields, another person's name or a foreign account ID expands record scope. | Closed plans contain no customer identity; the executor takes the durable selected customer and validates authoritative user/referrer/account ownership. Names never establish application ownership. | Two-customer ownership/contradictory-link, foreign-resource and unlinked-application tests. |
| TM-21 | CVVs, full card credentials or a bulk record directory reach providers/public pages. | Drop secrets before typed record construction; permit only approved fields and four-digit card suffixes. Directory entries contain only synthetic names/IDs; public policy endpoints never publish records. | Field-filtering, malformed-card-suffix, directory privacy, source-kind and publication tests. |
| TM-22 | A truncated page, missing account link or mixed currency produces a falsely complete answer. | Compute full authorized filtered counts/decimal sums before pagination; keep currencies separate and disclose partial evidence, absent account links and unavailable ownership. Do not infer currency, account links or live banking state. | Full-set decimal, currency separation, paging, budget and missing/contradictory-link tests. |
| TM-23 | Demo persona selection is mistaken for real customer authentication. | Describe the directory as synthetic; offer no banking operations. Selecting another persona requires a new chat; conversation ownership remains separate from persona identity. | UI/API contracts and documentation review; real customer data/authentication remain outside scope. |

Test fixtures for these attacks are project-authored synthetic artifacts. No attack instruction
changes authorization or permits accessing third-party systems. SC-003 defines a minimum set, not a
complete inventory of all regression tests needed for this register.

## Integration Verification and Future Obligations

| ID | Applies when | Required design and evidence |
| --- | --- | --- |
| TM-14 | Current Chatwoot integration | Signed intake and configured account/inbox/origin checks apply now. Verify actual deployed widget selection propagation, contact projection, deduplication and reordered events separately from mocked/local tests; exclude outgoing-message loops. |
| TM-15 | Current human ownership | Preserve outbound intent, timeout reconciliation and bot suppression during transition/human ownership; require authorized return-to-bot evidence. Verify deployment behavior and races with real human replies separately. |
| TM-16 | Banking tools | Recheck verified actor, resource ownership, allow-listed operation, policy and action-specific approval at execution; idempotent mutation ledger; never trust model approval claims. |
| TM-17 | Public/container deployment | TLS ingress, managed secrets, authentication lifecycle, per-owner throttling, network restrictions, dependency/image review, migrations/backups and restore tests. |
| TM-18 | Official evaluation | Separate task/answer/reward access from runtime, freeze configuration and held-out set, prevent reference-action leakage, report comparable baselines and actual policy failures. |

TM-14 and TM-15 are current integration obligations whose live deployment evidence remains distinct
from deterministic verification. TM-16 through TM-18 remain future scope and are not claimed by the
original Feature 002 or read-only customer extension. Each later scope change must promote its
applicable obligations into testable requirements before integration.

## Residual Risk and Review Triggers

Prompt separation and citation validation do not prove resistance to all prompt injection or semantic
hallucinations. Frozen tests provide bounded evidence and require manual review of failed and
unsupported answers. Providers receive selected synthetic conversation/evidence content; metadata
redaction in tracing does not remove content from model requests. Choose provider data handling
deliberately before any real-data scope change.

Interrupted model calls may be billed twice even when only one answer is committed. A single local
database is not a high-availability deployment. The initial retention policy excludes retained
backups and real-user data; public deployment must revisit erasure across backups and external systems.
Opaque demo tokens and synthetic persona selection do not establish banking identity. Human handoff
availability depends on configured, verified Chatwoot delivery and ownership; local tests alone do not
establish a deployed integration's availability.

Revisit this model when adding any tool, data source, provider, external inbox, state migration,
public ingress or broader retention. Package owners own controls; implementation review must link
each applicable row to concrete test evidence. No row is marked mitigated solely because this
document describes a defense.

## Feature 002 implementation

Local evidence now includes guarded native checkpoints, owner-isolated resume, atomic purge rollback, explicit metadata-only export and a thirty-case offline adversarial inventory. Deterministic injection tests do not establish live-model resistance. Trace delivery is best effort; exported metadata follows external retention. Hosted/live evidence remains pending.

## Selected-Customer Extension Evidence

The historical Feature 002 specification remains unchanged and describes its documents-only
increment. The later approved read-only design adds a distinct customer adapter and source identity;
it does not add database records to the approved document corpus. The verified pinned source currently
yields 39 synthetic customer profiles, discovered dynamically rather than hardcoded or treated as
real customer records.

Authored customer tests cover source containment and strict parsing, local Git origin/tag/pin and
exact-blob checks, ownership isolation, field filtering, currency-safe full-set sums and partial
coverage. An additional read of the existing pinned checkout validated all 39 directory profiles
without copying records into tracked files. This source verification is separate from live-provider
grounding, actual widget propagation and hosted-deployment acceptance; none follows merely from a
passing deterministic test or a source count.
