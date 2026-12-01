<!-- Defines provenance, use policy, commands, and scope for tau3-Banking data. -->

# τ³-Banking Data

## Provenance and Pin

- Producer: Sierra Research
- Official repository: `https://github.com/sierra-research/tau2-bench.git`
- Licence: MIT
- Release: `v1.0.1`
- Commit: `fc0055dc4e0a316c3f83133267fbd6faaa770992`

Setup downloads the dependency locally to `.cache/tau3-bench/`. The acquired checkout remains
external, ignored, and untracked; no upstream source or data is copied into maintained project files.

## Complete Paths

- Checkout: `.cache/tau3-bench/`
- Runtime-eligible documents:
  `.cache/tau3-bench/data/tau2/domains/banking_knowledge/documents/`
- Runtime-eligible synthetic state:
  `.cache/tau3-bench/data/tau2/domains/banking_knowledge/db.json`
- Evaluation-only tasks:
  `.cache/tau3-bench/data/tau2/domains/banking_knowledge/tasks/`

## Commands

```text
uv run python scripts/setup_tau3_data.py
uv run python scripts/setup_tau3_data.py --check
uv run python scripts/inspect_tau3_banking_data.py
```

Setup acquires once and validates thereafter; `--check` is explicitly read-only. Inspection reports
only the verified tag and SHA, recursive document/task file counts, and sorted top-level database
collection names, JSON kinds, and direct object/array counts. It never reports filenames, bodies,
nested keys, record values, task content, prompts, answers, reference actions, or grading data.

## Application Allow-List

Approved policy ingestion may index, retrieve, or place in runtime prompts only files beneath the
configured `documents/` directory. The separately authorized
[read-only customer adapter](../../src/veritycx/customers/README.md) may load only the configured
`db.json` as synthetic banking state and publish bounded, field-filtered evidence for a selected
conversation. Every consumer must trace its input to the appropriate allow-list and reject everything
else before loading, indexing, prompting, API exposure, or agent use. Database records do not acquire
public-policy publication authority through this extension.

Feature 002's historical specification describes its original documents-only increment. Its exclusion
of banking-record reads remains accurate for that increment and the knowledge corpus; the
[approved selected-customer design](../superpowers/specs/2026-11-19-selected-customer-support-design.md)
authorizes this later, narrowly scoped read-only adapter. Banking operations, real customer
authentication, and benchmark evaluation remain outside the application scope.

## Evaluation-Only and Default-Deny Inputs

The complete `tasks/` subtree, `tasks.json`, `tasks_voice.json`, instructions, evaluation prompts and
criteria, expected answers, golden/reference actions, grading/reward data, and semantic equivalents
at any path are evaluation-only. Runtime agents, prompt builders, knowledge indexes, application data
loaders, and APIs are default-deny consumers. Source code, examples, simulations, renamed paths, and
every other unclassified upstream artifact are also denied unless a later reviewed specification
explicitly allow-lists them.

## Customer-Facing Knowledge

The customer application applies an additional audience filter within the allow-listed
documents directory. Explicit internal title labels and staff/agent/internal-use-only
markings exclude the entire document, including mixed customer/internal sources. Public
internal-transfer language is retained. Excluded sources are still validated for safe
paths, strict envelopes, and unique identifiers, but never enter the prepared manifest,
catalogue, index, public document endpoints, or chat evidence. Direct loading also
rejects restricted sources from an old inventory.

At the fixed pin, 639 documents are customer-facing and 59 are excluded. The acquisition
inspector's 698-file count remains correct: acquisition and customer publication have
different scopes. Audience/product classification is bound into the approved corpus
identity. Updating that policy requires explicit preparation and approval of a replacement
corpus, followed by new conversations; old approvals never gain new authority silently.

## Selected Synthetic Customer Records

The configured pinned database is verified independently of document-corpus preparation and approval.
Each load checks contained regular files, bounded reads, strict JSON and known collection envelopes,
supported record fields, the reviewed origin/tag/commit, clean database state, and exact pinned blob
bytes. A SHA-256 source identity binds the mode, pin, and source bytes to immutable conversation
selection. Changed or unavailable data fails safely; requests and worker turns never acquire or
repair a source or substitute authored fixtures for an unavailable official database.

The reviewed pin currently yields 39 synthetic customer profiles. The adapter derives the directory
from validated records rather than hardcoding this count. Directory entries expose names and IDs
only, with source availability and identity alongside them; this is an explicit demonstration-persona
directory, not a real-customer directory or authentication system. **No customer** retains general
policy support. Selecting another persona requires a new conversation.

Record lookups derive customer identity from durable conversation state, scope records through
authoritative user/referrer/account links, and reject contradictory links. Unlinked applications
cannot be joined by name alone. Credit transactions without an account ID support customer-wide
history; account-specific queries disclose the resulting coverage gap. Counts and exact decimal sums
cover the full authorized filtered set before paging, preserving only supplied currency information.
Evidence truthfully reports empty, unavailable, paged, and partial results, without implying live
banking state. CVVs and full card credentials are discarded at the source boundary.

Customer-record evidence stays separate from policy evidence and never enters public document
listings, policy URLs, approved document manifests, or the knowledge index. Names or identifiers in
user/model text cannot expand an established conversation's selection. Banking writes remain
unavailable. Providers receive only bounded selected-customer facts; traces and errors must not
export raw records, credentials, or bodies.

Synthetic mode uses separately project-authored two-customer fixtures. Automated tests create local
authored repositories and never acquire or copy upstream records. Existing official-source
compatibility verification inspected the pinned database without copying its contents into tracked
files; live model/widget acceptance remains a separate gate.

## Recovery and Verification

Invalid existing or foreign state is preserved. Resolve it manually after reading the categorized
diagnostic; do not point production commands at an alternate source or delete state automatically.
Use the quickstart's locked environment, tests, inspection, Git-ignore audit, and CI matrix to verify
the integration.

Feature 001 ends at acquisition, pinning, validation, inspection, attribution, and policy. It excludes
chunking, embeddings, database import, runtime agents, APIs, containers, and benchmark evaluation.
