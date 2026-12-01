<!-- Documents the orchestration module's implemented interfaces and current limits. -->

# orchestration

Typed intent routing and fenced knowledge graph execution.

## Selected customer support

The graph reads nullable customer ID/name/source identity from the authoritative
conversation row. Rewrite prompt 4 can request bounded typed record lookups, policy
search, or both. Personal questions with no selection ask for a new chat and selection
without reading customer records. Pure policy questions never load the customer source,
so they remain usable if that source is unavailable.

Record queries verify the exact bound source identity and execute off the event loop.
Source drift produces an explicit unavailable result; text, history, query plans and
checkpoints cannot choose another customer. `customer_evidence.py` combines complete
lookup groups and related-title policy groups under the existing six-section/12,000-
character limits. It recalculates category coverage and discloses omitted facts. Prior
completed lookup plans remain journaled for next-page continuity across restarts.
The original shared deadline, call budgets, recovery, handoff and ownership fences apply.
No banking write operations are introduced.

## Retrieval version 3

RAGServices explicitly supplies the rewrite provider, shared English normalizer,
and WordNet expander. Every knowledge turn rewrites original input plus recent
completed history before lexical selection. Human/operation routing still uses
the original input and never gains authority from model output.
Clarification stops before retrieval; rewrite errors return a clear retry.
Successful rewriting is durable, and NLP work runs outside the event loop so lease
renewal can continue. The ten-second rewrite stage and two answer attempts share
the existing 60-second turn deadline. Startup verifies pinned local assets and a
version-3 approved corpus before publishing worker readiness.

The approved catalog snapshot supplies shared category hints to rewrite prompt 2.
Its focused scope keeps the v2 lexical selector; category_overview uses complete
related-title groups and document coverage under the same evidence budget.
The graph records local scope/coverage diagnostics and passes them to answer
prompt 3 as discovery metadata. Empty categories abstain; a nonempty category with
no group fitting the budget requests a narrower question. Original questions and
qualifiers remain authoritative. Old conversations never silently rebind to v3.

The shared database deadline also bounds source verification and lexical selection.
[inference.py](./inference.py) runs this blocking work in a bounded executor. A timed-out
coroutine cannot terminate its thread, so that work keeps consuming capacity until
physical completion. The worker reduces its claim limit accordingly and withdraws
its own readiness heartbeat if no capacity remains. Permanently blocked work can
require restarting the worker; cancellation does not pretend to kill threads.

The deterministic load validator scopes claims to its generated owner on the
dedicated loopback test database, keeping unrelated test leftovers out of measured
queue time. The normal worker CLI stays unscoped, and application databases reject
the private validation scope.

`state.py` defines the primitive graph projection. `router.py` implements versioned deterministic
English intent rules with no model calls or banking capabilities. `graph.py` checks current database
authority, routes, retrieves approved evidence, journals provider output and commits one bounded
answer through independent policy gates. Raw LangSmith tracing is disabled around graph execution.
`worker.py` claims jobs at the one-second cadence, runs at most ten concurrently and renews leases
every five seconds. `uv run python -m veritycx.orchestration.worker` runs the worker with the same
runtime configuration and corpus as the API. Interrupt/resume uses server-authorized pause IDs and operation rows. Human requests save
context before interrupting; no inbox is connected and nobody is notified.

Worker startup calls `load_project_environment()` before its first configuration read. It uses only
the repository-root `.env`, retains explicit process precedence, and leaves `work()` and other typed
interfaces isolated from ambient configuration. Missing files preserve the existing configuration
error behavior; malformed files fail with a value-free category.

Application rows govern ownership, counts, budgets and terminal answers. Checkpoints cannot overwrite
these values or grant authority. Losing a lease cancels local execution; stale writes fail. The
checkpoint saver guard and rollback tests must continue passing before changing graph integration.

Dependencies are pinned in root `pyproject.toml`; install with `uv sync --locked --link-mode=copy`.
Run `uv run ruff check src/veritycx/orchestration`, `uv run mypy` and
`uv run pytest tests/support -m "not support_db and not live"` from the repository root.
Native database tests additionally require the dedicated test runtime/admin DSNs described in
[quickstart](../../../../specs/002-durable-knowledge-support/quickstart.md).

## Implemented Continuity

`recovery.py` reconciles terminal normal turns without model replay and blocks corrupt checkpoints for operator remediation. Worker startup purges eligible content before publishing its heartbeat and repeats maintenance hourly. Twenty actual subprocess restart/retry/concurrency cases and thirty deterministic load turns passed locally; escalation/resume and missing-interrupt repair also have native tests.
