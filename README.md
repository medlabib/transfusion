<p align="center">
  <img src="assets/logo.png" alt="Transfusion logo" width="160" />
</p>

<h1 align="center">Transfusion</h1>

<p align="center">
  Seven backend libraries and a Django-style single-binary framework written in <a href="https://github.com/anomalyco/blood">Blood</a>.
</p>

<p align="center">
  <a href="https://github.com/medlabib/transfusion/actions/workflows/ci.yml"><img src="https://github.com/medlabib/transfusion/actions/workflows/ci.yml/badge.svg" alt="Transfusion CI" /></a>
  <a href="https://github.com/medlabib/transfusion/releases/tag/v0.3.0-alpha"><img src="https://img.shields.io/badge/release-v0.3.0--alpha-991b1b.svg" alt="Release: v0.3.0-alpha" /></a>
  <img src="https://img.shields.io/badge/status-pre--alpha%20%7C%20not%20for%20production-dc2626.svg" alt="Status: pre-alpha, not for production" />
  <a href="https://github.com/anomalyco/blood"><img src="https://img.shields.io/badge/blood-v0.0.30-7f1d1d.svg" alt="Blood v0.0.30" /></a>
  <a href="https://github.com/medlabib/bloodanything"><img src="https://img.shields.io/badge/ported%20with-bloodanything%20(8.00x)-b91c1c.svg" alt="Ported with bloodanything (8.00x)" /></a>
  <img src="https://img.shields.io/badge/libs-7%20standalone-6b1414.svg" alt="7 standalone libraries" />
  <img src="https://img.shields.io/badge/MCP-JSON--RPC%202.0-450a0a.svg" alt="MCP JSON-RPC 2.0" />
  <a href="https://medlabib.github.io/transfusion/docs/"><img src="https://img.shields.io/badge/docs-live-181715.svg" alt="Live documentation" /></a>
</p>

<p align="center">
  <a href="https://medlabib.github.io/transfusion/">Live site</a> ·
  <a href="https://medlabib.github.io/transfusion/docs/">Docs</a> ·
  <a href="https://github.com/medlabib/transfusion/releases">Releases</a> ·
  <a href="https://github.com/medlabib/transfusion/tags">Tags</a> ·
  <a href="#libraries">Libraries</a> ·
  <a href="#build-and-run">Quickstart</a> ·
  <a href="#quick-requests">Examples</a> ·
  <a href="#tests-and-measurements">Benchmarks</a> ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="docs/graphql.md">GraphQL</a> ·
  <a href="docs/roadmap.md">Roadmap</a> ·
  <a href="https://github.com/medlabib/bloodanything">bloodanything</a> ·
  <a href="https://github.com/medlabib/transfusion/issues">Issues</a>
</p>

---

Built on [Blood](https://github.com/anomalyco/blood) `0.0.30`, Transfusion (`0.3.0-alpha`) bundles settings, migrations with rollback, an ORM, declarative `apps/` loading, composable routing/middleware/templates/static/multipart uploads, users with groups and model permissions, scoped API keys, tenant isolation, CSRF, a full Django-style ModelAdmin HTML console, background jobs, transactional outbox, HTTP/1.1 with graceful shutdown, a pure-Blood RESP2 server, GraphQL queries and mutations, and MCP JSON-RPC 2.0 handlers into one executable.

The query filter parser started in Python ([`ports/query_spec/query_spec.py`](ports/query_spec/query_spec.py)) and was ported to Blood with [medlabib/bloodanything](https://github.com/medlabib/bloodanything).

> Pre-alpha: Transfusion is not for production use. Blood's `pkg/tls` package is unaudited; put Caddy, nginx, or a load balancer in front for TLS. The PostgreSQL (`pg`) and external Redis (`redis`) adapters compile against Blood's packages, while runtime traffic uses embedded SQLite (`bsqlite`), the in-process LRU cache, or `transfusion redis-serve`.

## Libraries

Each package in [`workspace.blood`](workspace.blood) builds and tests on its own and calls Blood's `std` crypto and OS modules directly.

| Package | Capabilities | Scope |
| --- | --- | --- |
| [`libs/transfusion_schema`](libs/transfusion_schema) | none | Pydantic-style validation and coercion (`Str`, `Int`, `Float` with NaN guard, `Bool`, `Email`, `Slug`, `Url`, `Uuid`, `Enum`, `StrList`, `IntList`), exclusive bounds, `multiple_of`, string affixes, aliases, `strict` vs lax coercion, nested and array path validation, cross-field rules, `model_dump_json`, `errors_detail_json`, `forbid_extra`, and [JSON Schema Draft 2020-12](https://json-schema.org/draft/2020-12) export. |
| [`libs/transfusion_crypto`](libs/transfusion_crypto) | `Random`, `Clock` | Versioned AES-256-GCM and ChaCha20-Poly1305 envelopes with per-key algorithm pinning and header-bound AAD, keyring rotation, HKDF-SHA256 subkeys, domain-separated blind indexes, HMAC-SHA256, Ed25519, strict `enc:v1:` field helpers, expiring tokens, and buffer zeroization. |
| [`libs/transfusion_security`](libs/transfusion_security) | `Random`, `Clock` | JWT (`HS256` and `EdDSA`, rejects `alg:none`, strict claim parsing, overflow-safe `exp`/`nbf`/`iat`), [RFC 4226](https://datatracker.ietf.org/doc/html/rfc4226)/[RFC 6238](https://datatracker.ietf.org/doc/html/rfc6238) HOTP and TOTP, percent-encoded `otpauth://` URIs, hashed API keys, 80-bit recovery codes, Stripe-style multi-`v1` webhook verification, CORS policy checks, safe relative redirects, HSTS header helper, and secret redaction. |
| [`libs/transfusion_redis`](libs/transfusion_redis) | `Net`, `Clock`, `Fs` | Streaming RESP2 codec (`parse_resp`, CRLF sanitization, 4096-node cap), embedded store (strings, hashes, lists, sets, sorted sets, lazy TTL, `EX`/`PX`/`NX`/`XX`, `WRONGTYPE`, safe `i64` arithmetic, glob `KEYS`, opt-in AOF export/replay), and non-blocking `std.sys.Poll` TCP server with constant-time `AUTH`, 3-strike/20-per-10s throttling, listener disarm/re-arm, `EINTR` retries, and per-command flushing. |
| [`libs/transfusion_obs`](libs/transfusion_obs) | `Clock`, `Stdio` | JSON logger with secret redaction and case-insensitive reserved-key suppression, strict W3C `parse_traceparent` and `format_log_with_trace`, mutex-free Prometheus registry (`http_requests_total`, `http_responses_total` for `2xx`/`3xx`/`4xx`/`5xx`, `rate_limited_total`, `cache_lookups_total`, `active_connections`, latency histogram) with label escaping, and overflow-safe pagination envelopes. |
| [`libs/transfusion_orm`](libs/transfusion_orm) | none | Dialect-aware (`Sqlite` `?` and `Postgres` `$N`) Django-style ORM: `Model`/`Field`/`Relation` DDL, `diff_models` migration planner, safe identifier checks, fluent `Query` (joins, `GROUP BY`, `HAVING`, aggregates, `IN`, `BETWEEN`, `OR`, `NOT`, escaped `LIKE`, `for_tenant`), `INSERT`/`UPSERT`/batch insert, un-scoped mutation guards, and batched `IN (...)` relation loader. |
| [`libs/transfusion_graphql`](libs/transfusion_graphql) | none | Bounded GraphQL parser, scalars/lists/enums/input objects, fragments, abstract types, lazy introspection, opt-in mutations and single-root subscriptions, persisted SHA-256 operations, `check_permissions_with_all_roots`, and JSON projection. See [GraphQL](docs/graphql.md). |

## What the framework includes

Config loading in [`src/config.blood`](src/config.blood) reads defaults, [`transfusion.toml`](transfusion.toml), `.env`, and `TRANSFUSION_*` variables in this order: process env, `.env` (`TRANSFUSION_*`), `.env` lowercase or `transfusion.toml`, then defaults. This includes `apps_dir`, `static_dir`, `templates_dir`, and `media_dir`. `TransfusionConfig` omits `Show` so secrets are not printed. Unknown TOML keys, invalid ports, booleans, control characters (including on secrets), bad hex keys, and short JWT secrets stop startup.

Database access lives in [`src/orm.blood`](src/orm.blood), [`src/db.blood`](src/db.blood), [`src/projects.blood`](src/projects.blood), [`src/models.blood`](src/models.blood), [`src/apps_loader.blood`](src/apps_loader.blood), and [`src/db_drivers.blood`](src/db_drivers.blood). `ModelDef` generates table DDL with foreign keys (`items.project_id -> projects.id ON DELETE SET NULL`). `QuerySet` supports `filter`, `exclude`, `order_by`, `limit`, `offset`, `apply_spec`, `all`, `count`, `exists`, and `delete_all` with escaped SQL `LIKE` wildcards. Migrations are transactional up to `v7` (per-tenant `UNIQUE(tenant_id, slug)` on `projects`, `_item_proj_map` FK preservation across rebuilds, `transfusion_revoked_jtis`, `transfusion_api_keys`, `transfusion_outbox`, `transfusion_webhooks`, `transfusion_approvals`, plus `v7` tables `transfusion_groups`, `transfusion_group_permissions`, `transfusion_user_groups`, `transfusion_user_permissions`, `transfusion_app_migrations`, `transfusion_admin_log`, and `transfusion_model_snapshots`, with clean `v7 <-> v6`, `v6 <-> v5`, and `v3 -> v2` rollbacks) on SQLite 3 (`bsqlite`, WAL mode, `foreign_keys=ON`, random SipHash key per connection). Declarative `apps/*/app.toml` models load automatically into `AppRegistry` with per-app SQL migrations via `migrate_all` and `makemigrations` backed by `transfusion_orm.diff_models` (`.snapshot.spec`). `transfusion probe` runs `probe_postgres` and `probe_redis` live (tested over TLS against Render Postgres 16 and Render Key Value).

Authentication, groups, permissions, and roles are in [`src/auth.blood`](src/auth.blood), [`src/users.blood`](src/users.blood), [`src/permissions.blood`](src/permissions.blood), and [`src/transfusion_wire.blood`](src/transfusion_wire.blood). The master Bearer key compares in constant time and grants the `agent` role. Admin accounts can also issue and revoke scoped, tenant-bound `tf_` API keys via `/api/v1/api-keys` (stored as SHA-256 hashes with optional TTL). Projects, items, query cache, outbox rows, and approvals enforce `tenant_id`, and cluster-global endpoints (`/api/v1/api-keys`, `/api/v1/outbox`, `/api/v1/jobs`, `/api/v1/webhooks`, `/api/v1/approvals` list/approve, `/api/v1/audit`, `/api/v1/crypto/*`, private `/metrics`, and matching MCP tools) require `tenant_id == "default"`. User passwords use `std.crypto.argon2id` at the [OWASP minimum](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) (`19456 KiB`, 2 iterations, 1 lane, 32-byte tag, 1024-byte cap), running a dummy hash check on unknown or inactive accounts. Sessions store SHA-256 hashes joined against live `transfusion_users.is_active` and `role`; deactivation revokes sessions in the same transaction, and admins cannot deactivate or demote their own account. `POST /api/v1/auth/token` issues HS256 JWTs with random 16-byte `jti` values, verified against `transfusion_revoked_jtis` and live user state; `POST /api/v1/auth/logout` revokes active `jti` values immediately. Roles are `admin`, `agent`, and `user` (default `view`, `add`, and `change` access on built-in `workspace.projects` and `workspace.items`), plus DB-backed groups and `<app>.<action>_<model>` permissions checked via `user_has_model_perm` on `DELETE`, `/api/v1/apps/:app/:model/*`, and `/admin/*`.

CSRF, CORS, cookies, web framework primitives, and crypto routes live in [`src/csrf.blood`](src/csrf.blood), [`src/web_framework.blood`](src/web_framework.blood), and [`src/router_dispatch.blood`](src/router_dispatch.blood). `/admin/login` uses a double-submit cookie, unsafe cookie requests check a per-session token plus `Origin`/`Referer` against lowercase `Host` (rejecting malformed `Host` chars), and cookies use `HttpOnly; SameSite=Lax` (adding `__Host-` and `Secure` with TLS or `cookie_secure = true`). Flash messages use a short-lived cookie cleared on render. Auth, crypto, MCP, jobs, and REST project/item mutations require `application/json`; `/admin/*` accepts `application/x-www-form-urlencoded` or `multipart/form-data` (for `/admin/upload`). `src/web_framework.blood` provides a composable `UrlRouter` (`include`, `match_route`, `reverse`), pure `MiddlewareStack`, auto-escaping Django-style `TemplateEngine` (blocks, extends, include, `if`/`for`, filters), safe `/static/*` serving (rejecting symlinks, dotfiles, and traversal, 2 MiB cap), and binary-safe multipart parsing with sanitized filenames. Compiled Blood apps can attach custom models, routes, and middleware through `run_cli_with_registry`. `TRANSFUSION_CORS_ORIGINS` applies to `OPTIONS` preflight and `/api/*` responses. `POST /api/v1/crypto/seal` and `/open` derive an isolated HKDF subkey (`transfusion.api.crypto.v1`) from `TRANSFUSION_ENCRYPTION_KEY`, cap `aad` (1024 bytes), `plaintext` (64 KiB), and `envelope` (128 KiB), reject non-UTF-8 output, zero plaintext buffers, and write audit rows.

Observability, discovery, admin HTML, and agents share the same process. `GET /ready` reports `db`, `schema_version`, `pending_jobs`, and `pending_outbox`. Valid W3C `traceparent` headers echo back on responses and correlate structured logs via `RequestHookCtx` hooks. `GET /metrics` returns Prometheus text (gated to `admin` and `agent` unless `TRANSFUSION_PUBLIC_METRICS=true`), and `TRANSFUSION_JSON_LOGS=true` logs redacted JSON events to stderr. `GET /api/v1/schemas`, `/.well-known/agent.json`, and `/openapi.json` come from [`src/manifest.blood`](src/manifest.blood). [`src/admin_routes.blood`](src/admin_routes.blood), [`src/admin_ui.blood`](src/admin_ui.blood), [`src/registry.blood`](src/registry.blood), and [`src/forms.blood`](src/forms.blood) serve escaped HTML pages with zero inline JS under `default-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`, supporting full ModelAdmin CRUD (add, change, delete confirmation with FK impact, object history, inline child creation, search, filters, sorting, pagination, bulk actions), user role/status/group/permission/password editing, groups management, webhook edit/toggle/delete, and opt-in multipart uploads. [`src/mcp_rpc.blood`](src/mcp_rpc.blood) serves 28 [MCP](https://modelcontextprotocol.io/) tools over `POST /mcp` and `transfusion mcp --stdio` with scopes, tenant+actor `idempotency_key` namespacing, and single-use approval tokens.

Networking, outbox, and jobs live in [`src/http_app.blood`](src/http_app.blood), [`libs/transfusion_redis/src/server.blood`](libs/transfusion_redis/src/server.blood), and [`src/jobs.blood`](src/jobs.blood). Both HTTP/1.1 (with opt-in TLS 1.3) and RESP2 run on `std.sys.Poll` reactors capped at 64 concurrent sockets with 15s request/handshake/write deadlines, 60s idle timeout, listener disarm/re-arm at capacity, `EINTR` retries, and `SIGTERM`/`SIGINT` graceful drain (5s deadline). Rate limiting keys on `std.os.peer_addr` before auth or body reads and fails closed with `429` on `KeyLimitReached`. Read queries use a tenant-isolated 256-entry, 10s LRU cache. Jobs validate cron expressions via `schedule.CronSchedule`, claim atomically, recover stale leases, and seed `prune_idempotency` and `prune_sessions` (which also cleans expired `transfusion_revoked_jtis`). Mutations insert into `transfusion_outbox` in the same transaction; dead-letter jobs and outbox rows replay via `/api/v1/jobs/:id/replay` and `/api/v1/outbox/:id/replay`. `/api/v1/webhooks` encrypts HMAC-SHA256 secrets (`enc:v1:`, re-sealed under the new `"webhook:<url>"` AAD when editing URLs without changing the secret) and enforces HTTPS `:443` SSRF checks; `transfusion webhooks dispatch` claims due outbox rows and delivers signed POST requests via `http.ClientFetchConfig.default()` (TLS-only, private IPs blocked).

## Build and run

Building requires Blood `0.0.30` and Clang 16+ (Clang 18+ or Apple Clang 17+ on non-Windows AArch64). [`package.blood`](package.blood) declares `ffi: Ffi {}` with no custom C symbols solely to call `std.os.peer_addr`.

```sh
blood pkg lock
blood build --release -o transfusion
```

Migrate the database, add an admin account, and start the HTTP server:

```sh
export TRANSFUSION_API_KEY="dev-secret"
export TRANSFUSION_JWT_SECRET="$(openssl rand -hex 24)"
export TRANSFUSION_ENCRYPTION_KEY="$(openssl rand -hex 32)"
./transfusion migrate
./transfusion createsuperuser --username admin --password "change-me-123" --role admin
./transfusion serve --host 127.0.0.1 --port 8000
```

Omitting `--password` makes `createsuperuser` read `TRANSFUSION_ADMIN_PASSWORD` instead, which avoids putting the password in process listings.

Run the embedded RESP2 server (with optional disk AOF snapshot persistence):

```sh
export TRANSFUSION_REDIS_PASSWORD="change-me-redis"
./transfusion redis-serve --host 127.0.0.1 --port 6379 --aof redis.aof
```

CLI commands:

```text
transfusion serve [--host H] [--port P] [--db PATH] [--apps-dir D] [--static-dir D] [--templates-dir D] [--media-dir D] [--dev] [--tls-cert CERT --tls-key KEY]
transfusion dev [--host H] [--port P] [--db PATH] [--watch PATH] [--check-once]
transfusion redis-serve [--host H] [--port P] [--aof PATH]
transfusion startproject <dir>
transfusion startapp <name> [--fields f1:type,f2:type] [--out DIR]
transfusion apps list [--dir DIR]
transfusion makemigrations <app> [--fields f1:type,f2:type] [--name LABEL] [--out DIR]
transfusion showmigrations [--db PATH] [--apps-dir D]
transfusion new <dir>
transfusion scaffold model <name> [--fields f1:type,f2:type] [--out DIR] [--stdout]
transfusion config check
transfusion migrate [--db PATH] [--apps-dir D]
transfusion check [--deploy] [--db PATH]
transfusion dumpdata [--db PATH]
transfusion loaddata [--db PATH] [--file PATH]
transfusion fixtures load [--db PATH] [--file PATH]
transfusion createsuperuser --username U [--password P] [--role admin|user|agent] [--db PATH]
transfusion changepassword --username U [--password P] [--db PATH]
transfusion jobs list|run [--db PATH]
transfusion webhooks dispatch [--db PATH]
transfusion probe [--db-url URL] [--redis-url URL]
transfusion routes | showurls
transfusion schema graphql|openapi|json|agent|asyncapi|proto
transfusion sdk ts
transfusion mcp --stdio [--db PATH]
transfusion manage <command> [args...]
transfusion doctor
```

`redis-serve` defaults to `TRANSFUSION_REDIS_PORT` (`6379`), binds explicit `--port` values directly, and refuses non-loopback binds without `TRANSFUSION_REDIS_PASSWORD`. Bad flags, unknown commands, and config errors exit with status `1`.

## Quick requests

GraphQL supports queries and mutations over `/graphql` (with `projectsPage`/`itemsPage`, batched `Project.items`/`Item.project`, privileged `auditEvents`, and RBAC):

```sh
curl -s http://127.0.0.1:8000/graphql \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"query":"{ projects(limit: 5) { id name } items { title status } }"}'
```

Export schemas offline for tooling with `./transfusion schema graphql > schema.graphql`, or use `openapi`, `json`, `agent`, `asyncapi`, or `proto`. Export a standalone TypeScript fetch client with `./transfusion sdk ts`. No server or database is needed.

See [GraphQL usage and limits](docs/graphql.md) for scalars, lists, enums, input objects, fragments, abstract types, lazy introspection, mutations, batched loaders, opt-in single-root subscriptions, and persisted SHA-256 operations. The [roadmap](docs/roadmap.md) tracks what is done and what remains blocked by Blood `0.0.30` or external services.

```sh
# Public discovery and JSON Schemas
curl -s http://127.0.0.1:8000/.well-known/agent.json | jq .
curl -s http://127.0.0.1:8000/api/v1/schemas | jq .

# Issue an HS256 JWT and call /metrics
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"change-me-123"}' | jq -r .access_token)
curl -s http://127.0.0.1:8000/metrics -H "Authorization: Bearer $TOKEN"

# Seal and open an AEAD envelope (HKDF subkey transfusion.api.crypto.v1)
ENV=$(curl -s -X POST http://127.0.0.1:8000/api/v1/crypto/seal \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"plaintext":"secret note","aad":"item:1"}' | jq -r .envelope)
curl -s -X POST http://127.0.0.1:8000/api/v1/crypto/open \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H "Content-Type: application/json" \
  -d "{\"envelope\":\"$ENV\",\"aad\":\"item:1\"}" | jq .

# Create a project and an idempotent item
curl -s -X POST http://127.0.0.1:8000/api/v1/projects \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"name":"Castle","slug":"castle","description":"HQ"}' | jq .

curl -s -X POST http://127.0.0.1:8000/api/v1/items \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H "Idempotency-Key: task-001" \
  -H "Content-Type: application/json" \
  -d '{"title":"Check backups","status":"open","priority":4,"project_id":1}' | jq .

# MCP over HTTP (28 annotated tools, 7 resources, 2 URI templates, 3 prompts)
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq .
```

The blood-themed HTML admin UI is at `http://127.0.0.1:8000/admin/login` (Dashboard with registered apps and recent actions, Projects and Items with full CRUD/inlines/history/bulk actions, dynamic `/admin/:app/:model/*` pages for declarative apps, Jobs, Outbox, Webhooks with edit/toggle/delete, Approvals, Audit log, API keys, Users with role/status/group/permission/password editing, and Groups).

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `TRANSFUSION_HOST` / `TRANSFUSION_PORT` | `127.0.0.1` / `8000` | HTTP bind address. |
| `TRANSFUSION_APPS_DIR` | `apps` | Directory scanned for declarative `<app>/app.toml` models and migrations. |
| `TRANSFUSION_STATIC_DIR` | `static` | Directory served at `/static/*` (no dotfiles, symlinks, or traversal). |
| `TRANSFUSION_TEMPLATES_DIR` | `templates` | Root directory for auto-escaping Django-style HTML templates. |
| `TRANSFUSION_MEDIA_DIR` | `""` | Opt-in directory for CSRF-protected `/admin/upload` multipart files. |
| `TRANSFUSION_REDIS_PORT` | `6379` | Default `redis-serve` port (overridden by `--port`). |
| `TRANSFUSION_REDIS_AOF_PATH` | `""` | Optional AOF snapshot file for `redis-serve` (overridden by `--aof`). |
| `TRANSFUSION_DB_PATH` / `TRANSFUSION_DATABASE_URL` | `transfusion.db` / `""` | SQLite path (PostgreSQL URLs warn and fall back to SQLite). |
| `TRANSFUSION_REDIS_URL` / `TRANSFUSION_REDIS_PASSWORD` | `""` / `""` | External Redis URL (probed via `transfusion probe`) and `redis-serve` `AUTH` password. |
| `TRANSFUSION_API_KEY` | `""` | Required when `require_auth=true`; grants `agent` role via Bearer token. |
| `TRANSFUSION_ADMIN_USERNAME` / `TRANSFUSION_ADMIN_PASSWORD` | `""` / `""` | Optional idempotent initial admin account bootstrap on `serve`. |
| `TRANSFUSION_JWT_SECRET` | `""` | Optional `>= 32` byte secret for HS256 JWTs. |
| `TRANSFUSION_ENCRYPTION_KEY` | `""` | Optional 64-hex-char (32-byte) key for `/api/v1/crypto/seal\|open`. |
| `TRANSFUSION_CORS_ORIGINS` | `""` | Comma-separated allowed origins (credentials enabled for exact matches). |
| `TRANSFUSION_PUBLIC_METRICS` | `false` | Expose `GET /metrics` without `admin` or `agent` auth. |
| `TRANSFUSION_JSON_LOGS` | `false` | Emit redacted JSON auth events on stderr. |
| `TRANSFUSION_COOKIE_SECURE` | `false` | Set `__Host-` and `Secure` cookies (auto-enabled with TLS). |
| `TRANSFUSION_RATE_LIMIT_RPM` / `TRANSFUSION_RATE_LIMIT_BURST` | `600` / `120` | Per-peer-IP token bucket limits. |
| `TRANSFUSION_SESSION_TTL_S` / `TRANSFUSION_IDEMPOTENCY_TTL_S` | `86400` / `86400` | Session/JWT and idempotency key TTLs in seconds (`60..2592000`). |

## Query parser port

[`ports/query_spec/query_spec.py`](ports/query_spec/query_spec.py) is the Python reference. Its port from [medlabib/bloodanything](https://github.com/medlabib/bloodanything) sits at [`ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood`](ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood) and is copied into [`src/query_parser.blood`](src/query_parser.blood) without the `_spec` suffix (Blood runs `*_spec.blood` files as tests). [`tests/test_e2e.py`](tests/test_e2e.py) checks SHA-256 equality between both copies.

Run on Linux `x86_64` with Blood `0.0.28` and Python `3.12.16`:

- `blood-anything gate --release --verify`: passed (`28/28` cases, `verify.spec status = proved`)
- `blood-anything fuzz --iterations 200 --shrink`: `0` divergences
- `blood-anything bench --iters 100 --samples 12`: Python p50 `8.0 µs`, Blood p50 `1.0 µs` (`8.00x` faster, `linearity_ok=true`)

## Tests and measurements

Run the complete native build and regression suite with the same script used in CI:

```sh
python3 -m pip install -r requirements-test.txt
bash scripts/check.sh
```

The script checks the pinned Blood toolchain, resolves dependencies, type-checks the workspace, runs Blood tests, builds the release binary and runs the Python differential and live HTTP tests, including comparisons against graphql-core as a test-only reference implementation.

```sh
blood check --all-errors
blood test
python3 -m pytest -q ports/query_spec/test_query_spec.py tests/test_e2e.py
```

Latest workspace run on Linux `x86_64` with Blood `0.0.30`: `blood pkg lock` verified 14 dependencies (`c28f09053cb2`), `blood check --all-errors` returned `ok: check`, `blood test` passed `84/84` (0 failed, 0 skipped, 0 refused, including `django_framework_tests.blood`, 4 seeded `verify.property` fuzz tests, `manage_tests.blood`, `orm_tests.blood`, and expanded `schema_tests.blood`), the native release build succeeded, and `pytest` passed `17` tests in `8.90s`. Live HTTPS testing on Render (`free` plan, commit `d369903`) passed `52/52` smoke and negative security checks, confirmed graceful `SIGTERM` draining in deploy logs, and passed `transfusion probe` over TLS against temporary Render Postgres 16 (`pg SELECT 1`) and Key Value (`PONG`) instances. End-to-end tests cover live `transfusion redis-serve` with `.env` `AUTH`, 3-strike disconnects, `--aof` replay across restart, CRLF injection, `WRONGTYPE`, overflow guards, JWT `alg:none` rejection and revocation, HKDF `/api/v1/crypto/*`, CORS, `/metrics`, `/ready` with `traceparent`, `/api/v1/outbox`, scoped `/api/v1/api-keys` tenant isolation and revocation, graceful `SIGTERM` exit `0`, TLS 1.3, Admin UI (zero inline JS, dashboard apps and recent actions, projects/items full CRUD, flash banners, history, inline child creation, search/filter/sort/`aria-sort`, delete confirmation, bulk delete, self-demotion guard, groups/model permissions, webhook create/edit URL with AAD re-seal/toggle/delete, CSRF, RBAC, self-lockout guard), declarative custom `apps/` (`startapp --fields`, `diff_models` migrations, live Admin and `/api/v1/apps/:app/:model/*` CRUD), safe `/static/*` serving and traversal rejection, CSRF-protected multipart `/admin/upload`, `transfusion manage` (`startproject`, `startapp`, `makemigrations`, `apps list`, `showmigrations`, `dumpdata`/`loaddata` round-trip, `check --deploy`, `showurls`, `changepassword`), env-var admin bootstrap, rate limits, MCP stdio/HTTP (28 annotated tools, 7 resources, 2 templates, 3 prompts), GraphQL queries/mutations/introspection/batching/pagination compared against `graphql-core`, and offline schema export (`graphql`, `openapi`, `json`, `agent`, `asyncapi`, `proto`).

Loopback benchmarks ran on the unstripped `0.3.0-alpha` release binary with the rate limit raised (200 keep-alive requests for `/health` and cached `HIT`, 100 for uncached `dry_run=1` `MISS`, 15 cold runs for `transfusion routes`). Latency and RSS were recorded prior to the `19456 KiB` Argon2id, `--aof`, and rename patches.

| Metric | Result |
| --- | ---: |
| Binary size (`transfusion`, unstripped) | `7.34 MiB` (`7,698,848` bytes) |
| Cold CLI startup (`transfusion routes`, p50 / p95) | `3.19 ms` / `5.59 ms` |
| `GET /health` keep-alive (p50 / p95) | `301.1 µs` / `605.4 µs` |
| `GET /api/v1/items?limit=10` `X-Cache: HIT` (p50 / p95) | `247.9 µs` / `352.2 µs` |
| `GET /api/v1/items?limit=10&dry_run=1` `X-Cache: MISS` (p50 / p95) | `281.3 µs` / `570.7 µs` |
| Warm server RSS (`VmRSS`) | `8.18 MiB` (`8,372 KB`) |

## Known limits

Runtime HTTP persistence uses SQLite (`bsqlite`) and in-process LRU caching. The `pg` and external `redis` adapters in [`src/db_drivers.blood`](src/db_drivers.blood) passed `transfusion probe` over TLS against Render Postgres 16 and Key Value, while `serve` still falls back to SQLite. Outbound webhook delivery runs on demand via `transfusion webhooks dispatch` (not in a background loop inside `serve`).

`transfusion redis-serve` stores UTF-8 bulk strings only. Enabling `--aof` rewrites a bounded snapshot file on mutation, which works for small embedded datasets rather than heavy write logs.

Blood's `pkg/tls` and `pkg/crypto` are unaudited (`transfusion probe` warns on stderr when running with `tls.Unaudited` and `crypto.Unaudited`). TLS supports HTTP keep-alive, and OpenSSL leaf certificates must set `basicConstraints=CA:FALSE`. Terminate TLS at Caddy, nginx, or a load balancer. Behind a reverse proxy, `std.os.peer_addr` sees the proxy IP because `X-Forwarded-For` is not trusted.

The HTTP reactor is single-threaded with a configurable connection limit (`TRANSFUSION_MAX_CONNECTIONS`, 1–1024, default 64). Chunked request bodies are supported with a 1 MiB decoded limit and a 1088 KiB total wire limit including framing.

Declarative `apps/*/app.toml` manifests support scalar fields, nullable foreign keys, choices, file fields, and related inline admin rows. The native migration runner checks ordering, cross-app dependencies and checksums, and supports explicit reverse SQL. Compiled Blood apps can use `run_cli_with_views` for stateful handlers with a database and session context. See [declarative apps](docs/declarative-apps.md) and [compiled views](docs/compiled-views.md).

Blood `0.0.30` exposes RSA, P-256, and P-384 ops on `crypto.Crypto` (unaudited) and an early pure `s3.sigv4` package, neither wired into Transfusion yet; it still lacks WebAuthn primitives, a WASM runtime, vector/HNSW packages, and a CPU/heap profiler. `bsqlite` FTS5 remains unverified at runtime. GraphQL executes using the caller’s tenant and scopes. The MCP server can enforce destructive-tool approvals, and operators can mint tokens through the authenticated CLI. Resource subscriptions and live GraphQL subscription delivery remain open.

Both package metadata and the runtime report `0.3.0-alpha`. The OpenAPI export describes built-in operation responses with reusable schema components; arbitrary custom-route schemas must still be supplied by the application.

## Further reading

- [MCP approval policy](docs/mcp-approvals.md)
- [Django parity tracker](docs/django-parity.md)
- [App migration dependencies and rollback](docs/app-migration-graph.md)
- [Templates](docs/templates.md)
- [Session data and user profiles](docs/sessions.md)
- [Declarative fields and inlines](docs/declarative-apps.md)
- [Compiled views and test client](docs/compiled-views.md)

- [Live documentation site](https://medlabib.github.io/transfusion/docs/)
- [Architecture and audit history](docs/architecture.md)
- [Security policy](SECURITY.md)
- [Roadmap](docs/roadmap.md)
- [medlabib/bloodanything](https://github.com/medlabib/bloodanything)
- [anomalyco/blood](https://github.com/anomalyco/blood)
