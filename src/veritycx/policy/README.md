<!-- Documents the policy module's implemented interfaces and current limits. -->

# policy

Independent authorization, source containment and output publication rules.

Selected-customer answers use the same exact-selected-section publication boundary.
Evidence/citations carry `source_kind` (`policy` by default for legacy data, or `customer`).
Customer sections are constructed by the separately verified read-only adapter after
conversation scoping; they never enter the public policy corpus or policy endpoints.
The output policy preserves source labels and appends an application-owned partial-
coverage note when the worker reports omitted/paged record evidence. Its characters are
reserved in the 8,000-character answer budget alongside any overview note.

`authorization.py` compares server-derived owners with validated conversation records.
`sources.py` checks lexical containment, every directory/file component, links/reparse points,
regular-file type, size and identity before/after reading. Document bytes remain untrusted.
`outputs.py` requires each answer citation to belong to the exact selected evidence, renders source
attribution server-side and bounds publication text. Schema/citation validity is not a claim of
semantic grounding quality. No policy function exposes operational banking tools or reads bank data.
Errors carry safe categories rather than source text or credentials. These controls supplement
repository fences and provider contracts; prompts do not grant authorization.

Overview answers append an application-owned note that documented products or
services may not form a complete offering list. The provider budget reserves its
characters and separator within the existing 8000-character publication cap.
Focused answers, clarification and abstention do not receive that note. Coverage
metadata and categories never authorize a policy claim or foreign citation.

Dependencies are pinned in root `pyproject.toml`; install with `uv sync --locked --link-mode=copy`.
Run `uv run ruff check src/veritycx/policy`, `uv run mypy` and
`uv run pytest tests/support -m "not support_db and not live"` from the repository root.
Native database tests additionally require the dedicated test runtime/admin DSNs described in
[quickstart](../../../../specs/002-durable-knowledge-support/quickstart.md).
