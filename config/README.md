<!-- Documents the fixed tau3 configuration module and its safety boundary. -->

# τ³ Configuration

## Retrieval language inventory

[retrieval-resources.json](retrieval-resources.json) binds the unchanged language policy used by ranking versions 2 and 3 to
spaCy 3.8.18, English pipeline 3.8.0, NLTK 3.10.4, and the WordNet archive.
It records immutable download URLs, archive hashes, and model-file hashes.
Use the maintained setup/check helper; customer requests never download data.
These are language-processing assets, not additional banking evidence.
The optional rewrite_model support setting overrides rewriting only; omission
inherits the existing answer model.
Version 3 additionally binds the shared service-category policy and original-title
catalog snapshot into the prepared corpus manifest. Manual corpus approval remains
explicit; language installation and low-level worker startup never approve documents.
The customer app launcher initializes and activates a missing corpus under its authorized
startup workflow. Existing changed or outdated active sources still require an explicit
maintenance transition. Its default is official knowledge for OpenAI and synthetic knowledge
for deterministic mode; `--corpus-mode` overrides this launcher choice without editing TOML.

## Purpose and Responsibility

`config/` owns reviewed, production-readable configuration for external data dependencies. For
Feature 001, `tau3-bench.toml` is the sole production source of truth for the upstream identity and
project-relative paths.

## Public Contract

Schema version 1 contains exactly:

- `schema_version = 1`
- upstream URL `https://github.com/sierra-research/tau2-bench.git`
- MIT licence identifier
- tag `v1.0.1`
- commit `fc0055dc4e0a316c3f83133267fbd6faaa770992`
- checkout, documents, database, and tasks paths beneath the project root

Unknown, missing, duplicate, wrongly typed, absolute, drive-qualified, UNC, parent-traversing, or
non-production values fail as `configuration-invalid` before Git or cache mutation.

## Boundaries

Production commands do not accept a config path, repository, tag, SHA, or destination override.
Tests may directly construct a typed `Tau3Config` for temporary local remotes; that injection is not
available from either public CLI.

## Dependencies and Usage

Python 3.12 `tomllib` parses the file. `veritycx.data_sources.tau3.load_tau3_config()` validates the
closed schema, and `resolve_tau3_paths()` resolves it from an explicit script-derived project root.

Run the focused tests with:

```text
uv run pytest tests/data_sources/test_tau3.py
```

Configuration changes require a reviewed specification and dependency-pin update. Never edit the
pin merely to repair an existing local checkout.

## Support Defaults

`support.toml` contains closed, nonsecret Feature 002 settings. Load it using
`veritycx.service.configuration.load_configuration` from root commands; unknown keys, public binds
and invalid limits fail safely. Supply runtime DSN/auth path via `VERITYCX_DATABASE_URL` and
`VERITYCX_AUTH_FILE`; credentials do not belong in TOML. Live provider/export settings require their
explicit environment credentials. Test with `uv run pytest tests/support/unit/test_configuration.py`.

## Feature 002 implementation

`chatwoot.compose.yml` pins the optional local customer messaging stack. Use it only
through `scripts/setup_chatwoot.py`, which checks installation-specific ownership labels,
generates private configuration, and refuses unrelated resources. Chatwoot PostgreSQL,
Redis and Rails use separate loopback ports 55433, 6380 and 3000, respectively, with
storage isolated from VerityCX application tables. Host networking requires a Linux
Docker engine or explicitly enabled compatible Docker Desktop host networking. No
credential belongs in the tracked Compose file. See [local setup](../docs/chatwoot-local-setup.md).

The local image builds from Chatwoot v4.19.1 using
[the widget build](chatwoot-widget/Dockerfile). Its small
[source patch](chatwoot-widget/conversation-only.patch) removes the shared header's
back navigation and redirects the former welcome route to the composer. It removes
the welcome component and its old built chunk. The
[lifecycle patch](chatwoot-widget/lifecycle-controls.patch) adds separate minimize
and end controls, an idempotent empty-session end, and a minimize icon/title in the
SDK. Resolved threads reject further replies. The dashboard and native messaging
implementation are retained. The widget uses new content-hashed
assets and a merged Rails Vite manifest. No credentials enter the build context.

Tracing is disabled by default, including inherited graph auto-tracing. Enabling `traces_enabled` requires an explicit project and key and sends only allow-listed metadata through the fixed LangSmith endpoint. The service defaults to loopback, ten jobs, a twenty-connection pool, 8,000-character messages, 100 customer turns and thirty-day retention.
