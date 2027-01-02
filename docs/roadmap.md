# Transfusion roadmap

[README](../README.md) | [Architecture](architecture.md) | [GraphQL](graphql.md)

Transfusion aims to be a complete native Blood backend toolkit for humans and agents. Keep the executable compact, the libraries independently usable with explicit capabilities, and the simplest development workflow a single command. Features should share the same model, auth, schema, error and event semantics rather than becoming overlapping frameworks.

This roadmap is a direction, not a production-readiness claim or release schedule.

## Current milestone

The seven-library workspace now ships `transfusion_orm` (dialect-aware SQLite/PostgreSQL ORM, DDL generator, `diff_models` migration planner, fluent `Query`, upserts, batch inserts, un-scoped mutation guards, and relation loader), `transfusion_schema` (Pydantic-style validation with `Float`/list types, exclusive bounds, `multiple_of`, affixes, aliases, `strict` mode, nested/array paths, cross-field rules, `model_dump_json`, `errors_detail_json`, and Draft 2020-12 JSON Schema export), `transfusion_graphql` (including abstract types, lazy introspection, opt-in mutations and subscriptions, and persisted operations), Django-style modular project/app commands (`startproject`, `startapp --fields`, `apps list`, `makemigrations` via `diff_models`, `showmigrations --apps-dir`, `dumpdata`, `loaddata`, `changepassword`, `check --deploy`, `showurls`, `manage`), declarative `apps/*/app.toml` loading and per-app SQL migrations, composable `UrlRouter`/`MiddlewareStack`/auto-escaping `TemplateEngine`/safe `/static/*`/binary-safe `multipart/form-data`, `run_cli_with_registry` for compiled Blood apps, developer experience commands (`new`, `scaffold`, `fixtures`, `config check`, `sdk ts`, auto-restarting `dev`), schema `v7` with `v7 <-> v6`, `v6 <-> v5`, and `v3 -> v2` rollback, groups and model-level permissions, scoped tenant-bound API keys, transactional outbox and dead-letter replay, encrypted HTTPS webhook registration, edit/toggle/delete with AAD re-sealing, and on-demand delivery, a blood-themed Admin UI with full ModelAdmin CRUD (changelist, add, change, delete-confirm with FK impact, history, inlines, search, filters, sorting, pagination, bulk actions, flash cookies, users/groups/permissions, webhooks, and zero inline JS), 28 annotated MCP tools with 7 resources, 2 URI templates, 3 prompts, and single-use approvals, offline AsyncAPI 3.0 and Protobuf contract exports, W3C `traceparent` propagation, graceful `SIGTERM`/`SIGINT` shutdown, seeded property fuzz tests, a pinned `Dockerfile`, `SECURITY.md`, and a `macos-15` CI job.

Items that depend on missing Blood `0.0.30` primitives or external services remain open. Nothing here is a production-readiness claim or release schedule.

## Completed highlights

See the [Django parity tracker](django-parity.md) for the detailed post-PR #3 feature status and limitations.

### P1 and P2: GraphQL core and execution

- [x] Bounded native parser, validation, generated SDL, and schema-derived `__typename`.
- [x] Named operations, fragments over concrete/interface/union types, recursive §5.3.2 selection merging, and conditional directives.
- [x] Built-in scalars, lists, enums, input objects, explicit null and default coercion, and typed `ItemFilter`.
- [x] Abstract types (`InterfaceRule`, `UnionRule`, `AbstractSchema`) and lazy query-guided introspection (`__schema`, `__type`, 8 meta-types, 19 directive locations).
- [x] Opt-in mutations, batched `IN (...)` relationship loaders (`Project.items`, `Item.project`, 400-row cap, 12 SQL slots), paginated `projectsPage`/`itemsPage`, privileged `auditEvents`, `FieldRule.required_role`, and length-prefixed per-actor `Idempotency-Key` namespacing (`gql:<len>:<actor>:<key>`).
- [x] Conformance tests against `graphql-core` (test-only reference) and malformed-input HTTP gates.

### P3, P4, P5, P7, P8, P10, P11, P12, P13

- [x] P3: `transfusion startproject` (with `templates/` and `static/`), `startapp --fields`, `apps list`, `makemigrations` using `transfusion_orm.diff_models` and `.snapshot.spec`, `showmigrations --apps-dir`, declarative `apps/*/app.toml` loader, `dumpdata`, `loaddata`, `changepassword`, `check --deploy`, `showurls`, `manage` prefix, `transfusion new`, `transfusion scaffold model`, `transfusion fixtures load`, `transfusion config check`, `transfusion sdk ts`, composable `UrlRouter`/`MiddlewareStack`/auto-escaping `TemplateEngine`/safe `/static/*`, `run_cli_with_registry`, and native supervised `transfusion dev` automatic restarts.
- [x] P4 (SQLite + cloud driver probes): Schema `v7` with groups/permissions, per-app migration tracking, admin history log, model snapshots, per-tenant `UNIQUE(tenant_id, slug)` on `projects`, `_item_proj_map` FK preservation across rebuilds, and clean `v7 <-> v6`, `v6 <-> v5`, and `v3 -> v2` rollbacks. `transfusion probe` verified live TLS connections to managed Render Postgres 16 (`ok (pg SELECT 1)`) and Render Key Value (`ok (PONG)`). Runtime HTTP traffic still uses SQLite; Postgres runtime query switching remains open.
- [x] P5 (API keys, groups, permissions, and tenancy): `transfusion_groups`, `transfusion_group_permissions`, `transfusion_user_groups`, `transfusion_user_permissions`, `user_has_model_perm` across REST/Admin, admin self-demotion and self-deactivation guards, `tf_` scoped SHA-256-hashed API keys with TTL and revocation (`/api/v1/api-keys`), per-tenant project slugs (`v6`), strict tenant isolation on projects, items, cache, outbox, and approvals, and `tenant_id == "default"` enforcement on all cluster-global admin REST/HTML/MCP endpoints. Blood `0.0.30` adds unaudited RSA/P-256/P-384 ops to `crypto.Crypto`, not yet wired in; WebAuthn/passkeys and OIDC remain open.
- [x] P6 (GraphQL subset): Opt-in single-root `subscription` parsing, root validation, SDL, introspection, and `check_permissions_with_all_roots`. Live SSE/WebSocket streaming and bounded event queues remain open.
- [x] P7 (durable events and webhook dispatch): Transactional `transfusion_outbox` with dedup-key release on idempotency expiry, stale-lease job recovery (`recover_stale_jobs`), DLQ replay endpoints, sanitized error messages, encrypted webhook secret storage (`enc:v1:`), URL-change AAD re-sealing, edit/toggle/delete admin routes, strict SSRF URL filtering, HMAC-SHA256 signing, and `transfusion webhooks dispatch` via `http.ClientFetchConfig.default()` (TLS-only, private IPs blocked, claim-before-POST).
- [x] P8 (contracts and persisted ops): Strict `persistedQuery` SHA-256 allowlist in `transfusion_graphql`, `transfusion sdk ts`, and offline `transfusion schema graphql|openapi|json|agent|asyncapi|proto`. No live gRPC or Connect HTTP server is wired yet.
- [x] P10 (operations): Strict W3C `traceparent` parsing, response echoing, and log correlation (`transfusion_obs`); enriched `/ready` (`db`, `schema_version`, `pending_jobs`, `pending_outbox`); graceful `SIGTERM`/`SIGINT` shutdown verified live on Render rolling deploys; env-var admin bootstrap (`TRANSFUSION_ADMIN_USERNAME`/`TRANSFUSION_ADMIN_PASSWORD`); pinned multi-stage `Dockerfile` and `.dockerignore`. CPU/heap profiling has no Blood `0.0.30` runtime API.
- [x] P11 (MCP): 28 annotated tools covering project/item CRUD, schema inspection, jobs, outbox replay, webhooks, API keys, users, audit, and single-use approvals; `structuredContent`; 7 resources; 2 URI templates; 3 validated prompts; tenant+actor `idempotency_key` namespacing; scope checks; `default`-tenant guard on global tools/resources; and `Content-Type: application/json` enforcement. MCP resource subscriptions remain open.
- [x] P12 (hooks and middleware): Minimal `RequestHookCtx` (`before_request_hook` / `after_request_hook`) plus composable `UrlRouter` and `MiddlewareStack` (`use_before`/`use_after`) in `src/web_framework.blood` and `src/router_dispatch.blood`. WASM plugin sandboxing is blocked because Blood `0.0.30` has no WASM runtime.
- [x] P13 (hardening): `SECURITY.md`, 4 deterministic `verify.property` fuzz tests (`src/fuzz_tests.blood`), Django framework unit/E2E coverage (`src/django_framework_tests.blood`, `tests/test_e2e.py`), zero inline JS under strict CSP, safe static/template/multipart upload guards, 14 BLAKE3-pinned dependencies in `package.lock`, SHA-256-pinned Blood `0.0.30` in CI and `Dockerfile`, `git diff --check`, a `macos-15` CI job, internal security audit fixes, and 52/52 live Render HTTPS security/smoke checks on earlier `d369903`. Independent third-party security audit remains open.

## Phase status

| Phase | Deliverable | Status | Remaining gap or blocker |
| --- | --- | --- | --- |
| P1 | Complete GraphQL core | Done | `MAX_DEPTH = 6` rejects deeper queries such as GraphiQL's 7-level `ofType` query by design. |
| P2 | GraphQL execution | Done | Multi-mutation documents commit per field after preflight validation. |
| P3 | Developer experience | Mostly done | `manage`, `startproject`, `startapp --fields`, `diff_models` migrations, declarative `apps/`, `UrlRouter`, `TemplateEngine`, safe `/static/*`, and full Admin CRUD done; `transfusion dev` auto-restarts its child on changes and supports `--check-once`. |
| P4 | Database maturity | Mostly done | SQLite `v8`, cross-app migration dependencies and explicit per-app rollbacks, and clean `v7 <-> v6` / `v6 <-> v5` / `v3 -> v2` rollbacks work; `transfusion probe` passed live on Render Postgres 16 and Key Value. Runtime HTTP server still uses SQLite rather than Postgres. |
| P5 | Identity and authorization | Partial | Groups, model-level permissions, self-demotion/deactivation guards, scoped API keys, HS256 JWT revocation, per-tenant slugs, and cluster-global `default`-tenant guards work. Blood `0.0.30` adds unaudited RSA/P-256/P-384 ops on `crypto.Crypto` (not yet wired); no WebAuthn. |
| P6 | Realtime | Partial | Opt-in GraphQL subscription validation/SDL/introspection done. Live SSE/WebSocket streaming and bounded queues open. |
| P7 | Durable events and tasks | Done | Outbox (with default-tenant isolation for global webhook dispatch and stale `'delivering'` lease recovery), DLQ replay, stale job lease recovery, encrypted webhooks (create/edit/toggle/delete with AAD re-sealing), SSRF checks, error sanitization, and `transfusion webhooks dispatch` (claim-before-POST, TLS-only) done. Automatic supervised background dispatch loop remains open. |
| P8 | Interoperability | Partial | Persisted GraphQL ops, `sdk ts`, and offline `openapi`/`json`/`agent`/`asyncapi`/`proto` exports done. Live gRPC/Connect server open. |
| P9 | Storage and search | Partial | Opt-in local `media_dir` multipart upload saving (RFC 2046 boundary-safe, macOS root-alias-safe, static/media overlap rejected), pure bounded `transfusion_search` exact cosine similarity library, and verified native `bsqlite` FTS5 literal-phrase search helper (`src/search_index.blood`) done. Blood `0.0.30` includes early pure `s3.sigv4` (not yet wired); no approximate HNSW or persistent vector DB. |
| P10 | Operations | Mostly done | `traceparent`, enriched `/ready`, live-verified graceful shutdown, env-var admin bootstrap, and pinned `Dockerfile` done. No CPU/heap profiler in Blood `0.0.30`. |
| P11 | Agent-first runtime | Mostly done | 28 annotated MCP tools, 7 resources, 2 templates, 3 prompts, scopes, tenant+actor idempotency, global-tool tenant guards, and approval tokens done (global destructive-tool policy and operator CLI approval minting supported). Resource subscriptions open. |
| P12 | Extensions | Partial | `Before`/`After` request hooks, composable `UrlRouter`, `MiddlewareStack`, and `run_cli_with_registry` for compiled Blood apps done. No WASM runtime in Blood `0.0.30`. |
| P13 | Production hardening | Mostly done | `SECURITY.md`, fuzz tests, Django security/E2E tests, zero inline JS, pinned CI/`Dockerfile`, green Linux and macOS CI runs (on `main`), and audit fixes done. Needs independent third-party audit. |

Only adopt protocols and infrastructure once they are usable in native Blood, or behind an explicit optional adapter. Do not silently introduce a second runtime for a core feature. Avoid custom cryptography and avoid presenting experimental adapters or prototypes as production-ready.

## Contribution rules

- Every new standalone library should have its own package manifest, public API, usage example, positive and negative tests, and explicit capability declarations.
- Every new endpoint needs authentication policy, input bounds, typed validation, documented errors, and discovery metadata.
- Every mutation needs a deliberate transaction boundary, appropriate authorization, audit, and idempotency.
- Keep the existing REST, Admin, MCP, and RESP2 interfaces compatible unless a migration is documented.
- Preserve the byte-identical bloodanything query parser port and its verified provenance.
