# Read-only support for a selected synthetic customer

## Intent and agreed scope

Let someone starting a new chatbot conversation choose one of the dataset's synthetic
customers or **No customer**. A selected-customer conversation can answer questions
from that customer's records and the existing approved policy documents. A conversation
with no customer continues to answer general product and policy questions.

The user explicitly chose **read-only** support. Transfers, payments, account edits,
card requests, dispute submission, and every other banking mutation remain unavailable.
This is the existing local synthetic demonstration, not real customer authentication.

This is a feature spanning the frontend, Chatwoot intake, durable conversations,
source adapter, query rewriting, evidence publication, and tests. Existing conversations,
policy browsing, retention, worker recovery, and human handoff must keep working.

## Approaches

1. **Scoped server-side lookups — recommended design.** Turn the question into a bounded,
   typed lookup plan, execute it against only the conversation's selected customer,
   and supply relevant record evidence alongside policy evidence. This gives useful
   transaction filtering and accurate counts without sending every record to the model.
   It requires typed lookup and evidence contracts.
1. **Full selected-customer context on every question.** Simpler initial assembly, but
   larger transaction histories compete with policy evidence, and truncation can hide
   records needed for a correct answer. This is unsuitable for complete transaction
   answers within the existing evidence limits.

The architecture recommendation is the builder's call, presented for review; it is
not an additional user requirement. Keep React, FastAPI, PostgreSQL, the native
Chatwoot widget, and the existing provider and durable execution infrastructure.

## Customer selection and conversation behavior

- Every page action that starts a chat opens an accessible customer-selection dialog.
  It contains a searchable list of customer names with their synthetic identifiers,
  an explicit **No customer — general questions** option, and **Start new chat**.
  No customer is the initial selection. No balances, addresses, dates of birth,
  transaction details, or credentials are included in the list response.
- The same dialog is used from home and bank pages. Opening or cancelling it does
  not reset the current chat. Starting performs the existing fresh-widget reset,
  attaches the selection to that fresh session, then opens it. Repeated submits,
  stale responses, reset failures, and unmounts cannot start overlapping sessions.
- Show the selected customer's name or **No customer** beside the page's chat status,
  plus a **New chat** action. Selection remains fixed for that conversation. Changing
  it requires a new chat and never alters historical conversation context.
- Retain the floating bubble for reopening an established current conversation.
  Hide it before initial selection and while preparing a new session so it cannot
  bypass selection. Reloaded widget sessions must restore their server-verified
  selection before the page labels them; if restoration cannot be established,
  require a fresh session through the selection dialog.
- A failed customer-list request shows a retry and still permits **No customer**.
  Missing customer data does not disable public policies or general-policy chats.
- Update the FAQ and demonstration copy to explain synthetic customer selection,
  read-only records, and the continued absence of real account access.

## Source boundary and customer directory

Add a responsibility-bounded customer-data package with a module README and strictly
typed source, lookup, and evidence interfaces.

- Official mode reads only the exact configured banking database from the pinned,
  verified external checkout. Use the existing configuration and source containment
  rules; never accept a caller-provided path, read evaluation tasks, follow source
  links, or copy upstream records into tracked files.
- Source validation verifies the reviewed origin/pin, clean database file, containment,
  file type and size, strict JSON, collection envelopes, and supported record shapes.
  Use bounded file reads and a SHA-256 source identity. Do not invoke repository
  acquisition, download, or repair from customer HTTP requests or worker turns.
- Official startup already acquires the checkout. Extend its preparation/readiness
  checks to validate the customer source when customer support is enabled. Existing
  general-policy APIs and conversations remain usable when only customer data is
  unavailable. The directory reports that availability separately from widget readiness.
- Synthetic mode uses small project-authored customer fixtures with at least two
  customers and deliberately distinct records. It never substitutes for an unavailable
  official database. Automated tests do not acquire or embed upstream data.
- A public demo-only `GET /chat/customers` returns availability, source identity, and
  name/ID pairs, sorted deterministically, with `Cache-Control: no-store`. This is an
  explicit synthetic-persona directory, not a production customer directory. Never
  expose a bulk endpoint for accounts or financial records.

The validated pinned dataset has 39 users. Counts are discovered from the source,
not hardcoded. Its collections include profiles, accounts, debit cards, referrals,
verification history, credit-card accounts and transactions, bank transactions,
payments, disputes, card orders, closure reasons, and several currently empty
request/flag collections.

## Binding selection through Chatwoot

Keep the native widget and signed AgentBot webhook boundary. Do not implement a second
messenger, send a synthetic first message, or identify all chats for a customer as the
same Chatwoot contact: that could restore old conversations after a fresh start.

1. After resetting, accept the fresh widget-loaded event only from the configured
   origin and actual iframe, as the existing lifecycle does. Keep the widget closed
   and its bubble hidden while selection is being prepared.
1. Create an opaque server-issued selection ticket using a same-origin, bounded
   `POST /chat/selections` request. The server validates the requested customer against
   the active directory, or records explicit no-customer. Submit the fresh widget
   session credential in the request body. Resolve it through the configured Chatwoot
   widget contacts endpoint using its `X-Auth-Token` header and public website token;
   Chatwoot verifies the token and scopes its returned contact ID to the inbox.
   Check the widget conversations endpoint to reject an already established thread.
   Store that verified contact ID, configured origin/account/inbox, source identity,
   and a 15-minute unclaimed expiry with the ticket. Do not retain the widget credential.
   A customer ID alone is never a ticket or bank authentication.
1. Deliver the ticket using the supported `setConversationCustomAttributes` SDK method
   before opening the widget. The pinned Chatwoot version queues these attributes
   before the first message and submits them when creating the conversation. Do not
   carry account data, access tokens, or customer-specific evidence in custom attributes.
1. On first signed incoming-message intake, verify the ticket's fresh-session binding
   using a bounded privileged server-side Chatwoot conversation read. Its verified
   contact must match the ticket's contact ID; also verify external origin/account/inbox.
   Never trust user-editable selection metadata by itself. Session credentials appear
   only in the same-origin HTTPS request body and upstream authentication header,
   never URLs, database rows, or logs.
1. Atomically consume the ticket into the durable conversation's nullable customer ID
   and customer-source identity. Retries for that same external conversation are
   idempotent; reuse for another thread, mismatched source/session, unknown customers,
   and expired unclaimed tickets fail closed. Never silently downgrade an invalid
   selected-customer ticket to no-customer or accept work before binding succeeds.
1. Existing threads without selection metadata remain no-customer. Once bound,
   subsequent messages and human handoff/resumption use the stored selection even if
   external attributes change. A later ticket cannot rebind an existing conversation.

The builder must verify the exact privileged conversation contact projection against
pinned Chatwoot 4.19.1 while implementing the small adapter contract. If the SDK cannot acknowledge
attribute application directly, the first-message intake is the enforcing boundary:
no customer records are read until a valid binding is committed. The UI must not
claim customer support is bound merely because a `postMessage` was sent. Missing
metadata may yield a policy-only legacy conversation; a selected-customer question
then requests starting a new chat rather than guessing identity.

Add an administrative, additive migration. Store tickets in the application database
with hashed opaque tokens; a consumed ticket belongs to one conversation and cascades
on deletion. Unclaimed expired tickets are purged by existing maintenance. Bindings
are authoritative application rows, not checkpoints, browser storage, or model output.
Include selection in new create-request digests while preserving identical replay
semantics for historical no-customer create operations. Standalone authenticated
conversation creation accepts an optional validated synthetic customer ID with the
same immutable binding; its conversation owner remains the authenticated principal.

## Read-only lookup contract

Extend conversational rewriting with a closed customer-query plan. Reuse its one
durably reserved rewrite call rather than adding an unjournaled classifier or agent loop.
The rewrite may request policy search, customer lookups, or both. It receives available
record categories and whether a customer is selected, not the full banking database.

- A plan contains up to three allow-listed collection requests, validated filters,
  ordering, a bounded page size, and explicit aggregate intent. Start with account/card
  identifiers, date ranges, merchant/description text, transaction status/type, and
  paging sufficient for common profile/account/transaction/status questions. Arbitrary
  SQL, executable expressions, source paths, customer IDs, and writes are invalid.
- The executor always receives customer identity from the durable conversation. The
  plan cannot choose, override, or discover another customer. A name or ID in the
  question cannot expand its scope. Disclose that another customer's records cannot
  be accessed from this chat.
- Profile, credit-card records, payments, verification, disputes, orders and closure
  reasons are scoped by authoritative user links. Bank transactions are scoped through
  bank accounts owned by the selected user. Referrals are scoped through `referrer_id`.
  Where both a user and account link exist, validate both; contradictory links are
  unavailable rather than grounds to broaden a search.
- Most credit-card transactions have a user link without a credit-card account ID.
  They can answer customer-wide transaction questions, but an account-specific query
  must not guess their account from card type. Report incomplete account-level coverage.
- Credit-card applications contain a name but no reliable user ID. Do not join them
  to a customer by name alone; report that customer-specific application status is
  unavailable from the linked data. Apply the same rule to any future unlinked rows.
- Empty supported collections return a factual **No matching records in this dataset**,
  distinct from unsupported linkage, unavailable data, or a source validation error.
- Calculate counts and monetary aggregates deterministically over the full authorized
  filtered set, using decimal arithmetic and source currency only when supplied.
  Do not ask the model to sum a truncated list or infer an absent currency. Return
  complete match counts with displayed-page counts and an explicit next-page option.
  Do not use today's date to imply benchmark records are live banking state.
- Never expose CVVs, full card credentials, or authentication/security secrets to
  the provider or responses. Only allow-listed fields cross the lookup boundary.

Pure customer questions can receive record answers without a policy lexical hit.
Pure policy questions retain existing document retrieval, product isolation and
overview behavior. Mixed questions may cite both record and policy evidence. A
no-customer question requiring records asks the visitor to select a customer when
starting a new chat. Existing operation and human-request routing take precedence.

## Evidence, continuity, and publication

- Keep policy evidence and customer-record evidence distinguishable in typed contracts
  and displayed source labels. Customer records must never be added to public policy
  listings or reachable through public policy document URLs.
- Each customer evidence item includes source identity, an opaque scoped record or
  query reference, a meaningful title, bounded facts, and coverage metadata. It is
  constructed only after authorization and field filtering. Every generated customer
  claim must cite selected customer evidence; every policy claim still cites selected
  approved document sections. Independent publication checks reject forged, foreign,
  unselected, or wrong-source citations.
- Preserve bounded evidence: at most six combined evidence sections and 12,000 evidence
  characters per answer, with individual sections bounded to 2,000 characters. Reserve
  space deliberately for mixed queries and indicate partial results; do not pretend
  a displayed page is the complete history. Keep the existing 16,000-character prior
  context, 8,000-character answer, rewrite deadline, two answer attempts and shared
  60-second turn deadline.
- Version the extended rewrite and answer contracts, journaled plans, hashes and
  validation rules. Preserve historical replay; an incompatible historical pending
  plan fails clearly instead of acquiring broader record access. Completed turns
  remain readable.
- Bind customer-source identity at creation and verify it before every customer
  lookup. Changed, missing, invalid, or incompatible source data never silently
  rebinds a conversation or falls back to another customer. Explanatory policy-only
  questions may continue when their approved policy corpus is still valid.
- Existing same-conversation follow-ups can refer to an earlier account, card or
  transaction only within the selected customer's scope. Paging and aggregates carry
  their query identity through the durable rewrite result so retries and restarts
  do not change results or page positions.
- Extend human handoff summaries with the selected customer's synthetic name/ID and
  relevant bounded context. Preserve ownership fences, public-answer suppression,
  AgentBot resumption checks, and the existing 30-day retention/deletion behavior.
  Customer details never enter trace exports or raw error logs.

## Modules and contracts affected

- New customer-data adapter, models, directory, lookup executor and module README.
- Frontend customer dialog, customer API parsing, chat lifecycle, status and guide text;
  development proxy/CSP changes only where the existing same-origin contracts need them.
- Conversation create/read contracts and durable nullable customer/source binding.
- Additive application migration, selection-ticket persistence and maintenance.
- Chatwoot SDK metadata, signed intake, verified session binding and handoff projection.
- Query rewrite and answer schemas, ledgers, orchestration routes, typed evidence and
  citation publication; existing policy browsing remains document-only.
- Source-use policy, current feature scope, threat model, module READMEs and HTTP/provider
  contracts must reflect this explicit expansion beyond the old documents-only increment.

No new runtime dependency, model choice, external service, banking write tool, production
authentication system, vector index, or benchmark evaluation is required by this design.
Reuse existing server-side provider configuration without exposing credentials or making
paid calls during ordinary startup or deterministic verification.

## Verification and acceptance

Use project-authored fixtures and the real local query/persistence/worker boundaries to
verify the following behavior:

1. The dialog lists customers and no-customer, supports keyboard interaction, and works
   from every page entry point. Cancelling preserves the current chat; rapid starts,
   stale loaded events and failed resets cannot mix selections or sessions.
1. A selected customer receives correct profile, account balances/status, transaction
   filters, payment history, disputes and order status. General policies and questions
   combining customer facts with policy explanations still work with valid citations.
1. No-customer questions never read banking records. Another customer's name, ID,
   account, transaction or prompt injection cannot expand the selected scope.
1. Missing records, empty collections, absent account links, ambiguous accounts,
   unlinked applications, source changes and exhausted evidence budgets are explained
   truthfully. Aggregates cover the full filtered set and page displays are labelled.
1. Invalid/expired/replayed selection tickets, wrong sessions/inboxes, tampered metadata,
   concurrent first messages and attribute changes cannot rebind a conversation.
   Historical no-ticket conversations stay policy-only.
1. Record evidence cannot be retrieved through public policy endpoints. CVVs and
   credentials are absent from model requests, customer answers, directory responses,
   traces and logs. All proposed banking mutations remain unavailable.
1. Real PostgreSQL tests cover additive migration, create idempotency, binding durability,
   restart/retry recovery, cross-owner isolation, customer A to B to no-customer fresh
   chats, handoff/resumption, ticket cleanup and retention/deletion cascades.
1. Run relevant Python/frontend tests, strict typing, formatting, lint and environment
   contract checks. Verify the actual pinned Chatwoot widget and selection propagation
   against a reachable local deployment. Report mocked/deterministic checks separately
   from any live provider or real widget validation; do not claim those gates without
   running them.

## Pinned integration references

- [Chatwoot SDK reset and conversation metadata](https://github.com/chatwoot/chatwoot/blob/v4.19.1/app/javascript/entrypoints/sdk.js)
- [Pending conversation metadata and message dispatch](https://github.com/chatwoot/chatwoot/blob/v4.19.1/app/javascript/widget/store/modules/conversation/actions.js)
- [Widget conversation scoping](https://github.com/chatwoot/chatwoot/blob/v4.19.1/app/controllers/api/v1/widget/base_controller.rb)
- [Widget session authentication](https://github.com/chatwoot/chatwoot/blob/v4.19.1/app/controllers/concerns/website_token_helper.rb)
- [Verified widget contact projection](https://github.com/chatwoot/chatwoot/blob/v4.19.1/app/views/api/v1/widget/contacts/show.json.jbuilder)
- [Existing new-chat design](2026-11-05-start-new-chat-design.md)
- [Current data-use policy](../../data/tau3-banking.md)
