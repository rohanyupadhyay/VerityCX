<!-- Documents the providers module's implemented interfaces and current limits. -->

# providers

Bounded knowledge-provider implementations.

## Read-only customer answers

New worker turns use rewrite prompt 4, retaining the single journaled rewrite call and
ten-second cap. The closed plan can select up to three `CustomerLookup` requests plus
optional policy retrieval. It contains no customer identity, SQL, source paths, or write
capabilities. The worker supplies the immutable customer binding. Recent completed lookup
plans are loaded from the same conversation's rewrite ledger for stable next-page filters.
Legacy standalone prompt-3 requests remain supported; incompatible pending request digests
fail closed rather than reissue a spent call.

Answer prompt 4 supports selected customer-record evidence alongside policy sections.
Every claim still cites an exact selected section; publication preserves the source kind.
The application reserves output space for partial-coverage notes, and counts/sums come
from the full authorized filtered set rather than model arithmetic over a page. No model
tool or banking mutation is added. The deterministic demo has explicit authored record
questions (balance, accounts, profile, transactions, payments, order/dispute status and
next page), separately from the unchanged forty policy fixtures. Its output proves control
flow only; live provider quality remains a separate gate.

## Conversational rewriting

rewrite.py defines separate bounded search/clarify results and live/offline
QueryRewriter adapters. The live adapter uses the independently configured
rewrite model, no tools, no storage, and no SDK retries, with a ten-second cap.
rewrite_execution.py reserves one call in the separate rewrite ledger before
dispatch and reuses validated results after restart. An uncertain reserved call
is spent; a technical failure returns a retry message without raw-query fallback.
The original question, rewritten search metadata, and authoritative evidence
remain distinct in answer generation. WordNet does not make another model call.

Rewrite prompt/schema 3 retains focused/category_overview scope and distinct canonical
service-category keys. It supplies trusted VerityCX application identity and treats
broad product discovery as a search, while preserving genuine missing-reference
clarification. Every wire variant starts with disposition. Focused and overview
search use separate wire variants so the remote schema enforces empty versus
nonempty categories; parsed searches still pass through the internal scope model.
Availability hints come from the approved corpus snapshot.
Unknown keys, inconsistent scope and malformed output fail with the existing retry
message; no local classifier or live-failure substitute is introduced.
Answer prompt 3 receives scope and measured coverage as search metadata. It can
list documented products without demanding a complete catalogue, while preserving
the original question and unsupported qualifiers. Overview publication reserves
space for the fixed partial-list note within the unchanged 8000-character limit.
Focused answers and non-answer dispositions receive no note.

`protocol.py` defines closed requests/results and the `KnowledgeProvider` protocol.
`deterministic.py` implements exactly the forty authored fixture cases and abstains outside them.
`openai.py` adapts the pinned Responses SDK with structured output, no tools, store=false, 2048 output
tokens and max_retries=0. Its wire schema separates cited answers from clarification/abstention
text in a nested union. For selected evidence, each request restricts wire citation IDs to an
enum of its exact section IDs, preventing document IDs from being generated as citations.
The independent publication check still rejects every unselected ID. The adapter supplies model
and usage metadata from configuration and the SDK response, then constructs the existing strict
internal result. `execution.py` reserves calls
in PostgreSQL, enforces the remaining deadline,
reuses journaled output and permits at most two attempts. Every failed/crashed reservation is spent.

Live selection uses `--provider openai` and requires `OPENAI_API_KEY`. Default deterministic mode
uses no paid credentials and proves only control flow. All provider content is untrusted; the
separate output policy checks selected evidence membership. Unknown usage stays null. Raw provider
errors are normalized. A bounded live request with the updated local key returned a cited synthetic
fee answer on 2026-10-28. The complete live matrix and human rubric acceptance remain pending.

Dependencies are pinned in root `pyproject.toml`; install with `uv sync --locked --link-mode=copy`.
Run `uv run ruff check src/veritycx/providers`, `uv run mypy` and
`uv run pytest tests/support -m "not support_db and not live"` from the repository root.
Native database tests additionally require the dedicated test runtime/admin DSNs described in
[quickstart](../../../../specs/002-durable-knowledge-support/quickstart.md).
