<p align="center">
  <img src="assets/logo.png" alt="Transfusion logo" width="160" />
</p>

<h1 align="center">Transfusion</h1>

<p align="center">
  Six backend libraries and a Django-style single-binary framework written in <a href="https://github.com/anomalyco/blood">Blood</a>.
</p>

<p align="center">
  <a href="https://github.com/medlabib/transfusion/actions/workflows/ci.yml"><img src="https://github.com/medlabib/transfusion/actions/workflows/ci.yml/badge.svg" alt="Transfusion CI" /></a>
  <a href="https://github.com/medlabib/transfusion/releases/tag/v0.3.0-alpha"><img src="https://img.shields.io/badge/release-v0.3.0--alpha-991b1b.svg" alt="Release: v0.3.0-alpha" /></a>
  <img src="https://img.shields.io/badge/status-pre--alpha%20%7C%20not%20for%20production-dc2626.svg" alt="Status: pre-alpha, not for production" />
  <a href="https://github.com/anomalyco/blood"><img src="https://img.shields.io/badge/blood-v0.0.28-7f1d1d.svg" alt="Blood v0.0.28" /></a>
  <a href="https://github.com/medlabib/bloodanything"><img src="https://img.shields.io/badge/ported%20with-bloodanything%20(8.00x)-b91c1c.svg" alt="Ported with bloodanything (8.00x)" /></a>
  <img src="https://img.shields.io/badge/libs-6%20standalone-6b1414.svg" alt="6 standalone libraries" />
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

Built on [Blood](https://github.com/anomalyco/blood) `0.0.28`, Transfusion (`0.3.0-alpha`) bundles settings, migrations, an ORM, users, CSRF, an HTML admin UI, background jobs, HTTP/1.1, a pure-Blood RESP2 server, experimental read-only GraphQL, and MCP JSON-RPC 2.0 handlers into one executable.

The query filter parser started in Python ([`ports/query_spec/query_spec.py`](ports/query_spec/query_spec.py)) and was ported to Blood with [medlabib/bloodanything](https://github.com/medlabib/bloodanything).

> Pre-alpha: Transfusion is not for production use. Blood's `pkg/tls` package is unaudited; put Caddy, nginx, or a load balancer in front for TLS. The PostgreSQL (`pg`) and external Redis (`redis`) adapters compile against Blood's packages, while runtime traffic uses embedded SQLite (`bsqlite`), the in-process LRU cache, or `transfusion redis-serve`.

## Libraries

Each package in [`workspace.blood`](workspace.blood) builds and tests on its own and calls Blood's `std` crypto and OS modules directly.

| Package | Capabilities | Scope |
| --- | --- | --- |
| [`libs/transfusion_schema`](libs/transfusion_schema) | none | Validation and coercion (`Str`, `Int`, `Bool`, `Email`, `Slug`, `Url`, `Uuid`, `Enum`), `forbid_extra` checks on JSON objects and form maps, error lists, and [JSON Schema Draft 2020-12](https://json-schema.org/draft/2020-12) export. |
| [`libs/transfusion_crypto`](libs/transfusion_crypto) | `Random`, `Clock` | Versioned AES-256-GCM and ChaCha20-Poly1305 envelopes with per-key algorithm pinning and header-bound AAD, keyring rotation, HKDF-SHA256 subkeys, domain-separated blind indexes, HMAC-SHA256, Ed25519, strict `enc:v1:` field helpers, expiring tokens, and buffer zeroization. |
| [`libs/transfusion_security`](libs/transfusion_security) | `Random`, `Clock` | JWT (`HS256` and `EdDSA`, rejects `alg:none`, strict claim parsing, overflow-safe `exp`/`nbf`/`iat`), [RFC 4226](https://datatracker.ietf.org/doc/html/rfc4226)/[RFC 6238](https://datatracker.ietf.org/doc/html/rfc6238) HOTP and TOTP, percent-encoded `otpauth://` URIs, hashed API keys, 80-bit recovery codes, Stripe-style multi-`v1` webhook verification, CORS policy checks, safe relative redirects, HSTS header helper, and secret redaction. |
| [`libs/transfusion_redis`](libs/transfusion_redis) | `Net`, `Clock`, `Fs` | Streaming RESP2 codec (CRLF sanitization, 4096-node cap), embedded store (strings, hashes, lists, sets, sorted sets, lazy TTL, `EX`/`PX`/`NX`/`XX`, `WRONGTYPE`, safe `i64` arithmetic, glob `KEYS`, opt-in AOF export/replay), and non-blocking `std.sys.Poll` TCP server with constant-time `AUTH`, 3-strike/20-per-10s throttling, listener disarm/re-arm, `EINTR` retries, and per-command flushing. |
| [`libs/transfusion_obs`](libs/transfusion_obs) | `Clock`, `Stdio` | JSON logger with secret redaction (ignores colliding reserved keys), mutex-free Prometheus registry (`http_requests_total`, `http_responses_total` for `2xx`/`3xx`/`4xx`/`5xx`, `rate_limited_total`, `cache_lookups_total`, `active_connections`, latency histogram) with label escaping, and overflow-safe pagination envelopes. |
| [`libs/transfusion_graphql`](libs/transfusion_graphql) | none | Experimental GraphQL query parser, allowed-field, typed scalar argument and variable validation, named queries, aliases, complexity limits and JSON projection. See [GraphQL](docs/graphql.md). |

## What the framework includes

Config loading in [`src/config.blood`](src/config.blood) reads defaults, [`transfusion.toml`](transfusion.toml), `.env`, and `TRANSFUSION_*` variables in this order: process env, `.env` (`TRANSFUSION_*`), `.env` lowercase or `transfusion.toml`, then defaults. `TransfusionConfig` omits `Show` so secrets are not printed. Invalid ports, booleans, bad hex keys, and short JWT secrets stop startup.

Database access lives in [`src/orm.blood`](src/orm.blood), [`src/db.blood`](src/db.blood), [`src/projects.blood`](src/projects.blood), [`src/models.blood`](src/models.blood), and [`src/db_drivers.blood`](src/db_drivers.blood). `ModelDef` generates table DDL with foreign keys (`items.project_id -> projects.id ON DELETE SET NULL`). `QuerySet` supports `filter`, `exclude`, `order_by`, `limit`, `offset`, `apply_spec`, `all`, `count`, `exists`, and `delete_all` with escaped SQL `LIKE` wildcards. Migrations are transactional up to `v4` (including `transfusion_revoked_jtis`) on SQLite 3 (`bsqlite`, WAL mode, `foreign_keys=ON`, random SipHash key per connection). `probe_postgres` and `probe_redis` compile against official packages.

Authentication and roles are in [`src/auth.blood`](src/auth.blood), [`src/users.blood`](src/users.blood), and [`src/transfusion_wire.blood`](src/transfusion_wire.blood). Bearer API keys compare in constant time and grant the `agent` role. User passwords use `std.crypto.argon2id` at the [OWASP minimum](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) (`19456 KiB`, 2 iterations, 1 lane, 32-byte tag, 1024-byte cap), running a dummy hash check on unknown or inactive accounts. Sessions store SHA-256 hashes of the raw token joined against live `transfusion_users.is_active` and `role`, and deactivation revokes sessions in the same transaction. `POST /api/v1/auth/token` issues HS256 JWTs with random 16-byte `jti` values (without trimming password whitespace), verified against `transfusion_revoked_jtis` and live user state; `POST /api/v1/auth/logout` revokes active `jti` values immediately. Roles are `admin` (everything including `/admin/users`), `agent` (API CRUD, audit, jobs, `/metrics`, `/api/v1/crypto/*`, MCP), and `user` (read, create, and update projects and items only).

CSRF, CORS, cookies, and crypto routes live in [`src/csrf.blood`](src/csrf.blood) and [`src/router_dispatch.blood`](src/router_dispatch.blood). `/admin/login` uses a double-submit cookie, unsafe cookie requests check a per-session token plus `Origin`/`Referer` against lowercase `Host`, and cookies use `HttpOnly; SameSite=Lax` (adding `__Host-` and `Secure` with TLS or `cookie_secure = true`). Auth and crypto routes require `application/json`; `/admin/*` requires `application/x-www-form-urlencoded`. `TRANSFUSION_CORS_ORIGINS` applies to `OPTIONS` preflight and `/api/*` responses. `POST /api/v1/crypto/seal` and `/open` derive an isolated HKDF subkey (`transfusion.api.crypto.v1`) from `TRANSFUSION_ENCRYPTION_KEY`, cap `aad` (1024 bytes), `plaintext` (64 KiB), and `envelope` (128 KiB), reject non-UTF-8 output, zero plaintext buffers, and write audit rows.

Observability, discovery, admin HTML, and agents share the same process. `GET /metrics` returns Prometheus text (gated to `admin` and `agent` unless `TRANSFUSION_PUBLIC_METRICS=true`), and `TRANSFUSION_JSON_LOGS=true` logs redacted JSON auth events to stderr. `GET /api/v1/schemas`, `/.well-known/agent.json`, and `/openapi.json` come from [`src/manifest.blood`](src/manifest.blood). [`src/admin_ui.blood`](src/admin_ui.blood) serves escaped HTML pages with `default-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`. [`src/mcp_rpc.blood`](src/mcp_rpc.blood) serves 11 [MCP](https://modelcontextprotocol.io/) tools over `POST /mcp` and `transfusion mcp --stdio`.

Networking and jobs live in [`src/http_app.blood`](src/http_app.blood), [`libs/transfusion_redis/src/server.blood`](libs/transfusion_redis/src/server.blood), and [`src/jobs.blood`](src/jobs.blood). Both HTTP/1.1 (with opt-in TLS 1.3) and RESP2 run on `std.sys.Poll` reactors capped at 64 concurrent sockets with 15s request/handshake/write deadlines, 60s idle timeout, listener disarm/re-arm at capacity, and `EINTR` retries. Rate limiting keys on `std.os.peer_addr` before auth or body reads and fails closed with `429` on `KeyLimitReached`. Read queries use a 256-entry, 10s LRU cache. Jobs validate cron expressions via `schedule.CronSchedule`, claim atomically, and seed `prune_idempotency` and `prune_sessions` (which also cleans expired `transfusion_revoked_jtis`).

## Build and run

Building requires Blood `0.0.28` and Clang 16+. [`package.blood`](package.blood) declares `ffi: Ffi {}` with no custom C symbols solely to call `std.os.peer_addr`.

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
transfusion serve [--host H] [--port P] [--db PATH] [--dev] [--tls-cert CERT --tls-key KEY]
transfusion redis-serve [--host H] [--port P] [--aof PATH]
transfusion migrate [--db PATH]
transfusion check [--db PATH]
transfusion createsuperuser --username U [--password P] [--role admin|user|agent] [--db PATH]
transfusion jobs list|run [--db PATH]
transfusion routes
transfusion schema graphql|openapi|json|agent
transfusion mcp --stdio [--db PATH]
transfusion doctor
```

`redis-serve` defaults to `TRANSFUSION_REDIS_PORT` (`6379`), binds explicit `--port` values directly, and refuses non-loopback binds without `TRANSFUSION_REDIS_PASSWORD`. Bad flags, unknown commands, and config errors exit with status `1`.

## Quick requests

GraphQL is available on main as an experimental read-only feature (not in the tagged v0.3.0-alpha release):

```sh
curl -s http://127.0.0.1:8000/graphql \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"query":"{ projects(limit: 5) { id name } items { title status } }"}'
```

Export schemas offline for tooling with `./transfusion schema graphql > schema.graphql`, or use the `openapi`, `json`, or `agent` formats. No server or database is needed.

See [GraphQL usage and limits](docs/graphql.md). All five built-in scalar types, lists, enums, input objects, explicit null/default coercion, named operations, concrete fragments, selection merging, conditional directives, generated SDL and `__typename` are supported; mutations, subscriptions and full standard introspection are not implemented yet. The [roadmap](docs/roadmap.md) tracks these and the rest of the framework's next steps.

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

# MCP over HTTP (11 tools)
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq .
```

The HTML admin UI is at `http://127.0.0.1:8000/admin/login`.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `TRANSFUSION_HOST` / `TRANSFUSION_PORT` | `127.0.0.1` / `8000` | HTTP bind address. |
| `TRANSFUSION_REDIS_PORT` | `6379` | Default `redis-serve` port (overridden by `--port`). |
| `TRANSFUSION_REDIS_AOF_PATH` | `""` | Optional AOF snapshot file for `redis-serve` (overridden by `--aof`). |
| `TRANSFUSION_DB_PATH` / `TRANSFUSION_DATABASE_URL` | `transfusion.db` / `""` | SQLite path (PostgreSQL URLs warn and fall back to SQLite). |
| `TRANSFUSION_REDIS_URL` / `TRANSFUSION_REDIS_PASSWORD` | `""` / `""` | External Redis URL (compile-verified) and `redis-serve` `AUTH` password. |
| `TRANSFUSION_API_KEY` | `""` | Required when `require_auth=true`; grants `agent` role via Bearer token. |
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

Latest workspace run on Linux `x86_64` with Blood `0.0.28`: `blood pkg lock` verified 14 dependencies, `blood check --all-errors` returned `ok: check`, `blood test` passed `33/33` (0 failed, 0 skipped, 0 refused), the native release build succeeded, and `pytest` passed `14` tests in `2.04s`. End-to-end tests cover live `transfusion redis-serve` with `.env` `AUTH`, 3-strike disconnects, `--aof` replay across restart, CRLF injection, `WRONGTYPE`, overflow guards, JWT `alg:none` rejection and revocation, HKDF `/api/v1/crypto/*`, CORS on `OPTIONS` and `GET`, `/metrics`, `/api/v1/schemas`, TLS 1.3, Admin UI, CSRF, RBAC, rate limits, MCP stdio/HTTP, GraphQL queries, typed scalar/list/enum/object inputs, fragments, conditional directives, schema-derived type names, reference-executor comparisons and offline schema export.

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

Runtime persistence uses SQLite (`bsqlite`) and in-process LRU caching. The `pg` and external `redis` adapters in [`src/db_drivers.blood`](src/db_drivers.blood) only compile-check because no live PostgreSQL or upstream Redis server is present in the test environment.

`transfusion redis-serve` stores UTF-8 bulk strings only. Enabling `--aof` rewrites a bounded snapshot file on mutation, which works for small embedded datasets rather than heavy write logs.

Blood's `pkg/tls` is unaudited. TLS handles one HTTP request per connection (`Connection: close`), and OpenSSL leaf certificates must set `basicConstraints=CA:FALSE`.

The reactor is single-process and single-threaded with `MAX_CONNS = 64`. Requests using `Transfer-Encoding: chunked` return `501`.

[`package.blood`](package.blood) lists `0.3.0`, while `VERSION` in [`src/errors.blood`](src/errors.blood) prints `0.3.0-alpha`. [`src/mcp_rpc.blood`](src/mcp_rpc.blood) implements 11 stateless tools (no project get/update/delete or MCP idempotency keys yet), and `openapi_json()` lacks full per-response schemas on the newest routes.

## Further reading

- [Live documentation site](https://medlabib.github.io/transfusion/docs/)
- [Architecture and audit history](docs/architecture.md)
- [medlabib/bloodanything](https://github.com/medlabib/bloodanything)
- [anomalyco/blood](https://github.com/anomalyco/blood)
