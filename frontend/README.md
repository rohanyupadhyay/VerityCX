<!-- Documents the branded customer support page and the public Chatwoot integration boundary. -->

# Customer support page

This module is the public, synthetic Verity banking support experience. React renders
the responsive support page; Chatwoot owns messaging, conversation history, and human
handoff. The page never implements an alternative messenger or fabricates answers.
The server supplies cited policy answers and read-only records for the selected synthetic customer.

Run every command from the repository root, using Node.js 24 and npm:

```sh
npm ci --ignore-scripts
npm run dev
npm test
npm run typecheck
npm run format:check
npm run build
```

Vite development binds to loopback and proxies `/chat` to the FastAPI process
at `http://127.0.0.1:8000`. The production build writes only to the ignored root
`dist/chat/` directory. FastAPI serves its index at `/` and its static assets at
`/assets/`. Open the FastAPI page for an integrated production preview.

## Structure and interfaces

- `src/App.tsx` contains the branded page, accessible navigation, native chat launch
  buttons, honest connection state, and expandable policy guidance.
- `src/chat.ts` validates public configuration and bounds the native SDK lifecycle.
- `src/customers.ts` validates bounded public directory/selection envelopes and sends
  transient widget credentials only in same-origin selection request bodies.
- `src/CustomerDialog.tsx` provides synthetic customer selection in a dropdown, an explicit
  no-customer option, directory retry, keyboard focus containment, Escape and cancellation.
- `src/styles.css` contains local typography, responsive layouts, and reduced-motion
  and keyboard-focus styles. No font or CSS CDN is used.
- `src/main.tsx` mounts the app once; `index.html` supplies document metadata.
- `src/bank.ts` validates public policy responses and handles shareable search URLs.
- `src/BankPages.tsx` renders service discovery, policy search, complete policy text,
  known conflicts, source metadata, and contextual questions around the native widget.
- `tests/` verifies configuration validation, privacy, readiness, failures, late
  responses, and page behavior in jsdom without contacting Chatwoot or OpenAI.

The widget uses the same-origin, credential-free `GET /chat/config`:

```json
{
  "enabled": true,
  "base_url": "https://your-chatwoot.example",
  "website_token": "public-website-token"
}
```

When disabled, the server returns `enabled: false` and null public settings. No
OpenAI key, Chatwoot API token, webhook secret, or demo bearer token belongs in this
module, its environment, or its bundle. Public settings are validated and narrowed
before use. Only an HTTP(S) origin is accepted for the Chatwoot URL; credentials,
query parameters, fragments, and subpaths are rejected.

When configured, the page loads `<base_url>/packs/js/sdk.js` and initializes it with
only the public website token and base URL. File uploads and unread-message popups
are disabled. It waits for `chatwoot:ready` before enabling launch buttons. The native
bubble appears when the SDK is ready; without an active selection it opens the chooser. This
wrapper does not prefill messages or handle conversation content. Chatwoot itself
may store a conversation cookie and make requests to its configured server.

Home and bank page chat actions resume an active conversation. With no active
conversation, they open the same accessible chooser, with a
native customer dropdown listing every available customer plus **No customer —
general questions**. Its
`GET /chat/customers` response contains only `{available, source_id, customers}`;
customers contain only `{id, name}`. A missing directory still permits **No customer —
general questions** and offers retry. Directory requests time out after ten seconds,
use no browser credentials or cache, accept at most 128 KiB and 1,000 entries, and
ignore old responses after cancellation or retry. Opening or cancelling leaves the
current chat untouched. The choice defaults to no customer every time the chooser
opens. Names and synthetic IDs are the only customer data displayed on the page.
The homepage uses one status strip for readiness and the active customer. The extra
header status bar and its redundant New chat shortcut are removed; to switch customers,
end the current chat and start again. Recovery controls stay within their own layout.

Starting a chat uses `$chatwoot.reset()`; previous conversations remain on the server.
Chatwoot v4.19.1 suppresses `chatwoot:ready` after reset, so the wrapper accepts its
`loaded` message only from the configured origin and the connected widget iframe,
rejecting previously observed session identities and concurrent starts. It submits
`{customer_id, widget_token}` to `POST /chat/selections` with the fresh auth token in
the request body, no cookies and no browser caching. The returned `{ticket, customer}`
must match the requested ID. Only the opaque ticket is sent to
`$chatwoot.setConversationCustomAttributes({veritycx_selection: ticket})` before the
widget opens and the native bubble reappears. The widget opens its composer directly;
the parent page does not navigate or reload the iframe after attaching the ticket.
Reset plus selection issuance share a 15-second deadline.
Failures close and hide the widget; stale events and responses
cannot reopen it, including after disposal.

The maintained Chatwoot image rebuilds its native widget with the back button
removed from the shared chat header. The former home route redirects to the
composer, and its welcome-page component and built chunk are removed. The close
button still dismisses the widget. See `config/chatwoot-widget/` for the pinned
source patch and build; no parent-page styling or DOM manipulation is involved.

The page retains the selection label and ID only in memory and labels it as a
selection sent for verification when the conversation begins. SDK attribute delivery
has no acknowledgment; the backend verifies and consumes the ticket on first-message
intake before permitting customer access. The native bubble can reopen the current
conversation. A browser reload does not restore a trusted selection: the bubble is
guarded and the next launcher click requires a chooser and a fresh reset. Widget session
identities used to reject old events remain ephemeral in memory, never in storage or
logs, and are released on failure or unmount. No credential is included in a URL.
The shared header has separate **Minimize chat** and **End chat** controls. Minimize
preserves messages, the draft and selection. End makes one bounded authenticated
native resolution request, then clears the parent's selection and dismisses the
widget. Empty sessions end without creating a conversation. Pending messages disable
End; ending disables sending and overlapping starts. A failure leaves the chat usable
with an inline retry message. Resolved threads reject further customer replies.

Native lifecycle messages are accepted only from the configured origin, connected
iframe and current ephemeral session. Remote resolution also clears the active
selection. The native launcher reopens an active session; while idle it opens the
customer chooser. Idle launchers do not display stale unread dots. The launcher is
guarded during initialization, reset, ending and failure, with listeners removed on
unmount. This adds no privileged browser API or banking write capability.

## Operational constraints

The configuration request and widget initialization have bounded timeouts. Invalid
configuration, network errors, an SDK error, or a widget that never becomes ready
produce a visible unavailable state. Reloading the page retries initialization.
The page never promises a human is online or that an account action was performed.
The footer identifies the synthetic demonstration, and the safety guidance asks
visitors to use invented examples without credentials or real financial data.

Chatwoot is a separately operated dependency. Configure the backend public website
token and reachable URL, and allow that origin in the deployment's Content Security
Policy. HTTPS pages require an HTTPS Chatwoot origin. The website inbox's allowed
domains must include the page's origin. The real widget, grounded provider answers,
and agent inbox require end-to-end acceptance against a reachable deployment;
jsdom tests cannot establish those properties.

## Bank information

The home page links to `/bank`, service pages under `/bank/services/{category}`, and
full documents at `/bank/policies/{encoded-document-id}`. Shared search uses
`/bank/search?q=...&category=...&page=...`; URLs support direct visits, refresh,
Back/Forward, and ordinary new-tab navigation. The six service categories are
accounts, savings, cards, payments, deposits, and other policies. Empty categories
are omitted. Full policies and search work even when Chatwoot is unavailable.
Every bank page offers a reload-based chat retry when the native connection is
unavailable, independently of whether policy loading succeeds.

Pages fetch only the public `/bank/api/policies` list/search and document-detail
endpoints. The API returns current approved source text, category counts, and corpus
metadata. Browser responses are validated into closed typed envelopes. Queries are
not persisted by this application; they remain in shareable browser URLs. The existing
server access-log policy still applies to requested URLs. Requests omit credentials,
disable caching, time out after ten seconds, and are cancelled when navigation
changes. Old responses cannot replace the current page. Missing, changed, or
unapproved content shows an explicit unavailable state with retry rather than
fallback fixtures. Unknown policies show a missing-page state.

Source content is rendered as text with paragraph and heading presentation; embedded
HTML is never executed. Known synthetic conflict pairs retain both versions and a
conflict notice. Other duplicate titles show related-source links without asserting
that their contents conflict. Example questions are visible text; Ask VerityCX opens
the customer chooser, then the native widget after an explicit start without automatically sending or prefilling a message.

Homepage questions, service descriptions, and support guidance use general policy
topics rather than named synthetic products or hardcoded bank facts, so they remain
usable when the active corpus changes. Visitors can use the product names in the
available documents when asking about a specific policy.

Vite proxies both `/chat` and `/bank/api` to the local FastAPI service.
Service/API contracts are documented in `src/veritycx/service/README.md`.

Dependencies are pinned in the root package manifest and lockfile. The native SDK
contract follows the [official Chatwoot SDK guide](https://www.chatwoot.com/hc/user-guide/articles/1677587234-how-to-send-additional-user-information-to-chatwoot-using-sdk).
