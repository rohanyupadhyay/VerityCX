# Selected Customer Read-only Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Start a new native chatbot conversation with a selected synthetic customer or no customer and answer read-only customer-record questions within that immutable scope.

**Architecture:** Keep the native Chatwoot messenger. Validate an opaque selection ticket against a fresh widget contact and consume it into durable conversation metadata. A typed query plan performs scoped server-side record lookups and supplies bounded customer evidence to the existing cited-answer flow.

**Tech Stack:** Python 3.12, FastAPI, PostgreSQL 18.6, React/TypeScript, Chatwoot 4.19.1, existing structured-output provider.

**Spec:** [Approved read-only design](../specs/2026-11-19-selected-customer-support-design.md)

## Global Constraints

- Read-only: no banking mutations, source downloads during requests, or customer identity from model output.
- No-customer remains general policy support; customer selection is immutable for each conversation.
- Six combined evidence sections, 12,000 evidence characters, 2,000 characters per section, 16,000 prior-context characters, 8,000 answer characters.
- One durable rewrite reservation, two answer attempts, ten-second rewrite cap, shared 60-second turn deadline.
- Only pinned database/document sources; no evaluation inputs, upstream records in tracked files, CVVs, secrets, raw trace bodies, or plaintext session credentials in storage/logs.
- Preserve worker fences, retention/deletion, source approval, old conversation replay, and human ownership.
- Strict typing, file/module documentation, no new runtime dependencies. Existing isolated worktree is the implementation workspace.

## Review Focus

- A reused or edited selection must never change an established conversation's customer; binding tests own this.
- A credit transaction without an account ID supports customer-wide history but never an invented account link; lookup tests own this.
- A partial result must report full match counts and compute aggregates before pagination; lookup tests own this.
- A delayed iframe or fetch response must not mix two fresh sessions; frontend lifecycle tests own this.
- Policy-only questions must survive missing customer data, while record questions fail clearly; graph tests own this.

## File structure and ownership

- `src/veritycx/customers/{models,source,lookup}.py`, `__init__.py`, `README.md`: customer directory, verified source, scoped lookup and fact evidence. Authored fixture `tests/support/fixtures/customers.json` and `tests/support/unit/test_customers.py`.
- `src/veritycx/customers/selections.py`: durable ticket issuance/consumption; `service/customers.py`: public demo directory/selection endpoints. Binding integration owns these files, conversation/persistence create metadata, additive migration, Chatwoot intake/client and maintenance.
- `frontend/src/{customers.ts,CustomerDialog.tsx,chat.ts,App.tsx,styles.css}`, frontend tests and Vite proxies: selection UI and fresh-session metadata propagation.
- Rewrite/provider/graph/evidence models and output policy: versioned lookup intent and combined evidence, record provenance and no-customer guidance.
- Module READMEs, HTTP/provider contracts, data policy and threat model: current behavior and verification evidence.

### Task 1: Verified customer source and scoped lookup executor

**Interfaces:**

- `CustomerSummary(id: str, name: str)` and `CustomerLookup(collection, account_id=None, record_id=None, start_date=None, end_date=None, text=None, status=None, transaction_type=None, page=1, page_size=5, aggregate='none')` are frozen strict models. `page_size` is 1–5, `page` is 1–100000, and aggregate is `none|count|sum`.

- Collection keys: `profile`, `accounts`, `debit_cards`, `credit_card_accounts`, `bank_transactions`, `credit_card_transactions`, `payments`, `disputes`, `card_orders`, `referrals`, `verification`, `closures`, `applications`, `cash_back_disputes`, `credit_card_account_flags`, `credit_limit_increase_requests`.

- `load_customers(mode: Literal['synthetic','official']) -> CustomerSnapshot`; snapshot has `source_id: str`, `customers: tuple[CustomerSummary,...]`, `customer(id: str) -> CustomerSummary` and `lookup(customer_id: str, request: CustomerLookup) -> LookupResult`. `LookupResult.sections` is a tuple of existing bounded `EvidenceSection` with `source_kind='customer'`. Source failures use `CustomerDataError` with safe fixed categories.

- [x] Write authored two-customer fixtures and tests for ownership joins, missing account IDs, no name-only applications, field filtering, exact full-set decimal sums, stable pagination, empty/unknown collections and source changes.

- [x] Run `uv run pytest tests/support/unit/test_customers.py -q`; observe failure before implementation.

- [x] Implement source validation and lookup, including bounded record selection and explicit coverage in evidence content. Use frozen typed validated records, safe ownership joins, and digest-based record/query references.

- [x] Run the task tests, Ruff and strict mypy for the new package. Document source validation and limits in its README.

### Task 2: Durable selection and verified Chatwoot binding

**Interfaces:**

- Conversation rows add nullable `customer_id`, `customer_source_id`, `customer_name`; `Repository.create(..., *, customer_id=None, customer_source_id=None, customer_name=None)` binds them with backward-compatible no-customer digests.

- `GET /chat/customers` returns `{available: bool, source_id: str|null, customers: [{id,name}]}` without caching; failure permits no-customer.

- `POST /chat/selections` accepts `{customer_id: str|null, widget_token: str}` and returns `{ticket: str, customer: {id,name}|null}`. It verifies widget contact/inbox and no existing widget conversation. Tickets expire unclaimed after 15 minutes, are hashed at rest and atomically claimed by one external conversation. Widget tokens are ephemeral.

- The widget SDK receives `veritycx_selection` in conversation custom attributes. The signed webhook intake resolves it against a privileged live conversation/contact read before creating any selected-customer parent. Existing parents always use their original binding.

- Authenticated standalone create optionally accepts `customer_id`; authenticated owner identity remains independent.

- [x] Write tests for directory privacy/availability, malformed tokens, wrong contact/inbox, expired/replayed tickets, concurrent consumption, retry idempotency and no rebind. Observe failures.

- [x] Add migration 005, typed row fields, ticket cleanup/cascades, endpoints, transient widget verification, intake binding and handoff customer context.

- [x] Run targeted unit/contract tests and real PostgreSQL binding/retention tests. Preserve old no-customer create response compatibility and policy-only APIs.

### Task 3: New-chat customer chooser

**Interfaces:** Consumes Task 2 HTTP envelopes and metadata key. `ChatConnection.startNew(customerId: string|null = null)` resets the widget, submits the fresh auth token to selection issuance, sets conversation attributes, then opens the widget. The UI retains only the selected name/ID; no credential is persisted.

- [x] Write frontend tests for searchable dialog/no-customer, cancel, keyboard focus, directory retry, selection issue failures, stale loaded/fetch events, repeated submits and reset A→B→none. Observe failures.
- [x] Implement the shared dialog and validated bounded directory/selection requests. Hide the initial bubble, show selection beside status, preserve existing reset-event guards and use fresh session confirmation before opening. A reload requires fresh selection if binding cannot be restored.
- [x] Update page copy, styles, proxy, and frontend README. Run `npm test`, `npm run typecheck`, `npm run format:check`, `npm run build`.

### Task 4: Record-aware rewriting, combined evidence and answers

**Interfaces:** `SearchRewrite` adds `customer_lookups: tuple[CustomerLookup,...]` (max 3), `policy_search: bool` (default true). Rewrite requests include only selected-customer availability and category metadata. Existing policy scope remains authoritative for document retrieval. Customer identity never appears in model-authored lookup fields.

- [x] Add regression tests for customer-only queries, no-customer guidance, mixed queries, same-conversation follow-ups, foreign-customer requests, unsupported actions, source drift, exact selected citation enforcement and history compatibility. Observe failures.
- [x] Version the customer-aware rewrite/answer schemas as version 4 while preserving v3 contracts for old policy-only flows and historical results. Extend SQL constraints in migration 005 and typed audit/ledger fields.
- [x] Add `source_kind: policy|customer` (default policy) to evidence and citations. Route customer plans through the scoped executor using only durable parent fields. Reuse the one rewrite reservation; cap combined evidence and preserve existing deadline/retry behavior.
- [x] Update prompts and deterministic authored behavior for record queries without turning deterministic fixtures into a live-provider fallback. Record claims cite only selected record evidence; public policy browsing remains unchanged.
- [x] Run targeted provider/graph tests, then the existing offline suite and strict checks.

### Task 5: Integration, documentation and final review

- [x] Verify A→B→no-customer fresh conversations through real PostgreSQL/worker boundaries, plus source change, restart recovery, human takeover/resume and deletion.
- [x] Update current source-use documentation, affected module READMEs, HTTP/provider contracts and threat model to describe the authorized read-only expansion.
- [x] Run `uv run python scripts/check_environment_contract.py`, Ruff format/check, strict mypy, Python offline suites, dedicated DB tests, frontend tests/typecheck/build/format, and `git diff --check`.
- [x] Validate actual pinned Chatwoot selection propagation if a reachable local instance exists. State any unavailable live/widget gates accurately.
- [x] Request one fresh whole-change code review; fix substantive findings with regression coverage, rerun affected checks, and report completion with evidence.

## Execution record

The user's “continue” authorizes implementation of the approved read-only design.
Use parallel agents only for the three isolated ownership areas above; the coordinating
agent owns Task 4 and integration. Do not pause again for routine implementation choices.
Record deviations and test results here as the work proceeds. Keep changes reviewable;
do not merge, push or publish.

## Completion evidence

- Full Python suite: `uv run pytest tests -m "not live" -q` using the owned dedicated test
  database: **819 passed, 4 live cases deselected**, with one dependency deprecation warning.
- Frontend: **47 tests passed**; type checking, production build and Prettier checks passed.
- Ruff formatting/lint, strict mypy, environment-contract and Markdown checks passed.
- The verified pinned official customer adapter loaded **39 customers** from the existing
  external checkout without copying records into tracked files.
- Actual local Chatwoot 4.19.1 widget acceptance used the deterministic provider and
  project-authored records: Alice answered with Alice's balance, a fresh Bob conversation
  answered with Bob's balance without Alice's data, and a fresh no-customer conversation
  requested selection for a balance question while still answering a general policy question.
  The temporary API/worker were stopped after acceptance. Live OpenAI answer quality had not been exercised at that initial checkpoint; subsequent live
  validation is recorded below. These checks do not establish production banking authentication.
- Fresh review fixes: page packing now projects every requested page row before advancing;
  selected-create retries recover the original durable binding without requiring a current
  customer-source read. Both fixes have RED-to-GREEN regressions. The actual widget check also
  corrected the singular `GET /api/v1/widget/contact` endpoint, with a regression test.
- Review rulings: the proposed combined-character reservation issue is excluded by the
  2,000-character per-section and six-section caps; the proposed unseen-old-initial-loaded
  event cannot precede reset readiness under the native loaded/ready event and JavaScript
  run-to-completion ordering. Existing event guards and real A-to-B-to-none resets were verified.
- Runtime rewrite provenance is version 4; standalone legacy version-3 callers remain
  supported. Validation compares the journal to the actual captured request version so
  coherent historical observations remain valid. Incompatible pending digests fail closed.
- Administrative migration 005 is additive and required for existing installations before
  restart. No merge, push, publication, or user-requested commit was performed; changes remain
  in the existing isolated worktree for review.

## Live revalidation after credential update

The actual OpenAI provider (`gpt-4.1-mini-2025-04-14`) and local native Chatwoot 4.19.1
widget were exercised against the pinned official source: 639 customer-facing policies
and 39 synthetic customers. Twelve sampled scenarios passed their intended outcomes;
nineteen source/behavior checks passed. The selected account balances, sixty-record
credit transaction count and full-history sum were independently compared with the
raw configured banking database. Both five-record transaction pages matched the source.
The mixed Platinum Rewards Card answer cited both its recorded balance and the approved
standard annual-fee policy. The raw source identity remained unchanged.

The browser verified actual live answers for two separate selected customers, a fresh
no-customer chat refusing record access, and a cited general-policy answer with its
partial-catalogue note. Unsupported banking writes required no model call, and another
person's records required a new selection rather than broadening the active scope.

Live testing exposed and corrected answer-quality gaps: query text filters now receive
literal product names rather than compound balance/fee search queries; mixed questions
request policy evidence; answers explicitly disclose absent requested fields and render
the current transaction page's rows. Trusted selected-customer name metadata describes
scope without changing lookup authority. A question echoed verbatim as clarification is
replaced by actionable application-owned guidance; meaningful clarifications are retained.
The display name is sourced only from the immutable parent, and no customer-selection
field was added to model-authored lookup plans. Regression tests observed failure before
these changes, then passed. Updated offline checks passed (677 cases at the broad run),
focused provider checks passed, and the affected real-database worker suites passed.
Ruff, strict mypy and the environment contract also passed.

The expired-key blocker was resolved by the user's credential update. No key was printed
or copied into tracked files. Detailed synthetic test observations are private under the
ignored `.cache/support/evidence/customer-live/` directory. The temporary live API/worker
was stopped after validation. This bounded sample does not complete the separate frozen
forty-case live grounding/human-rubric acceptance matrix or establish production readiness.
