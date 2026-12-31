# Transfusion & Dracula (`0.3.0-alpha`)

Transfusion is a workspace of five standalone backend libraries written in [Blood](https://github.com/anomalyco/blood) (`0.0.28`), paired with **Dracula**, a single-binary backend framework that wires them together. Dracula follows Django's layout—settings, migrations, declarative ORM, users, CSRF, HTML admin, background jobs, and a CLI—and exposes resources over REST HTTP/1.1 and MCP JSON-RPC 2.0 from the same handlers.

The query filter parser started in Python (`ports/query_spec/query_spec.py`) and was ported to Blood with [`medlabib/bloodanything`](https://github.com/medlabib/bloodanything).

> Pre-alpha status: Blood's `pkg/tls` package is marked unaudited and not for production use. Run Dracula behind a reverse proxy such as Caddy or nginx for internet-facing TLS. External PostgreSQL (`pg`) and Redis (`redis`) client adapters compile against Blood's official packages, while runtime traffic uses embedded SQLite (`bsqlite`), the in-process LRU cache, or the pure-Blood RESP2 server (`dracula redis-serve`).

## Libraries in `libs/`

Each library compiles and tests independently inside `workspace.blood` and uses Blood's `std` primitives directly (no custom crypto algorithms).

| Library | Caps | What it provides |
| --- | --- | --- |
| `libs/transfusion_schema` | none | Declarative schema validation and coercion (`Str`, `Int`, `Bool`, `Email`, `Slug`, `Url`, `Uuid`, `Enum`), `forbid_extra` enforcement on JSON objects and form maps, error lists, and JSON Schema Draft 2020-12 export. |
| `libs/transfusion_crypto` | `Random`, `Clock` | Versioned AEAD envelopes (`AES-256-GCM` and `ChaCha20-Poly1305`) with per-key algorithm pinning and header-bound AAD, keyring rotation, HKDF-SHA256 subkeys, domain-separated blind indexing, HMAC-SHA256, Ed25519, strict `enc:v1:` field helpers (failing closed on plaintext/unknown prefixes), expiring encrypted tokens, and key/plaintext zeroization. |
| `libs/transfusion_security` | `Random`, `Clock` | JWT (`HS256` and `EdDSA`) with strict algorithm allowlist (rejects `alg:none`), strict claim parsing and overflow-safe `exp`/`nbf`/`iat` checks, RFC 4226/6238 HOTP/TOTP with bounded skew and matched-step return, percent-encoded `otpauth://` URIs, hashed API keys, 80-bit recovery codes, Stripe-style webhook signatures (multi-`v1` rotation, overflow-safe replay window), CORS policy engine (blocks `*` with credentials and CR/LF origins), safe relative redirect checks, HSTS helper, and secret redaction. |
| `libs/transfusion_redis` | `Net`, `Clock` | Bounded streaming RESP2 codec (CRLF sanitization on `Simple`/`Err`, total node cap), embedded store (`Strings`, `Hashes`, `Lists`, `Sets`, `Sorted Sets`, lazy TTL, `EX`/`PX`/`NX`/`XX`, `WRONGTYPE` checks, overflow-safe `EXPIRE`/`INCR`, glob `KEYS`, bounded key/value/collection caps, opt-in bounded AOF export/replay), and non-blocking `std.sys.Poll` RESP2 TCP server with constant-time `AUTH`, listener backpressure, `EINTR` retries, and per-command response flushing. |
| `libs/transfusion_obs` | `Clock`, `Stdio` | Structured JSON logger with secret redaction (blocks reserved key shadowing), mutex-free Prometheus registry (`http_requests_total`, `http_responses_total` `2xx`/`3xx`/`4xx`/`5xx`, `rate_limited_total`, `cache_lookups_total`, `active_connections`, latency histogram) with label escaping, and overflow-safe pagination envelopes. |

## What Dracula includes

- **Config (`src/config.blood`):** loads defaults, `dracula.toml`, `.env`, and `DRACULA_*` environment variables via Blood's `config` package. Precedence is process env > `.env` (`DRACULA_*`) > `.env` lowercase / `dracula.toml` > defaults. `DraculaConfig` omits `Show` to avoid leaking secrets. Invalid ports, booleans, non-hex/wrong-length `DRACULA_ENCRYPTION_KEY`, and short `DRACULA_JWT_SECRET` (<32 bytes) fail startup.
- **ORM and migrations (`src/orm.blood`, `src/db.blood`, `src/projects.blood`, `src/models.blood`):** declarative `ModelDef` schema DDL, foreign keys (`items.project_id -> projects.id ON DELETE SET NULL`), fluent `QuerySet` (`filter`, `exclude`, `order_by`, `limit`, `offset`, `apply_spec`, `all`, `count`, `exists`, `delete_all`), escaped SQL `LIKE` wildcards, and transactional schema migrations (`v4`, including `dracula_revoked_jtis`).
- **Database drivers (`src/db_drivers.blood`):** embedded SQLite 3 (`bsqlite`, WAL mode, `foreign_keys=ON`, random SipHash key per connection), plus compile-verified `probe_postgres` (`pg`) and `probe_redis` (`redis`) adapters.
- **Auth, users, RBAC, sessions, and JWT (`src/auth.blood`, `src/users.blood`, `src/transfusion_wire.blood`):**
  - Constant-time Bearer token check (`Authorization: Bearer <DRACULA_API_KEY>`, role `agent`).
  - Users stored with `std.crypto.argon2id` (`19456 KiB` / 19 MiB OWASP minimum, 2 iterations, 1 lane, 32-byte tag, 1024-byte password cap, dummy hash check on missing/inactive accounts).
  - Opaque DB sessions storing SHA-256 hashes of the raw token, joined against live `dracula_users.is_active` and `dracula_users.role`. Deactivating a user revokes sessions inside the same transaction.
  - HS256 JWT issuance (`POST /api/v1/auth/token`, random 16-byte `jti`, password whitespace preserved by `login_schema`) and verification against `dracula_revoked_jtis` plus live `dracula_users` status/role. `POST /api/v1/auth/logout` revokes active JWT `jti`s immediately.
  - Roles: `admin` (full access including `/admin/users`, user deactivation, `/admin/audit`, `/admin/jobs`, `/metrics`, `/api/v1/crypto/*`), `agent` (API CRUD, audit, jobs, `/metrics`, `/api/v1/crypto/*`, MCP; no `/admin/users`), and `user` (read/create/update projects and items; denied audit, jobs, deletes, `/metrics`, `/api/v1/crypto/*`, and `/admin/users`).
- **CSRF, CORS, and cookies (`src/csrf.blood`, `src/router_dispatch.blood`):** double-submit cookie on `/admin/login`, per-session token on unsafe cookie calls, `Origin`/`Referer` vs lowercase `Host` checks, `application/json` checks on auth and crypto endpoints, `application/x-www-form-urlencoded` checks on `/admin/*`, `HttpOnly; SameSite=Lax`, `__Host-` + `Secure` under TLS or `cookie_secure = true`, and `DRACULA_CORS_ORIGINS` headers on both `OPTIONS` preflight and `/api/*` responses.
- **Crypto API and observability (`src/router_dispatch.blood`):** `POST /api/v1/crypto/seal` and `/open` derive an isolated HKDF-SHA256 subkey (`dracula.api.crypto.v1`) from `DRACULA_ENCRYPTION_KEY`, enforce `application/json`, bound `aad` (1024 bytes), `plaintext` (64 KiB), and `envelope` (128 KiB), reject non-UTF-8 output, wipe plaintext buffers, and write audit rows. `GET /metrics` exposes Prometheus text format (auth-gated unless `DRACULA_PUBLIC_METRICS=true`). Setting `DRACULA_JSON_LOGS=true` emits redacted JSON auth events to stderr.
- **Schemas and discovery (`src/manifest.blood`, `src/transfusion_wire.blood`):** `GET /api/v1/schemas` returns Draft 2020-12 JSON Schemas aligned with runtime limits (`Project`, `Item`, `Login`), alongside `/.well-known/agent.json`, OpenAPI 3.1, and 11 MCP tools over `POST /mcp` and `dracula mcp --stdio`.
- **HTML Admin UI (`src/admin_ui.blood`):** escaped login, dashboard, projects, items, jobs, audit log, and user management pages with CSRF tokens and CSP (`default-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`).
- **Non-blocking HTTP/1.1, opt-in TLS 1.3, and RESP2 (`src/http_app.blood`, `libs/transfusion_redis/src/server.blood`):** `std.sys.Poll` reactors (64 concurrent sockets, 15s absolute request/handshake/write deadlines, 60s idle deadline, listener disarm/re-arm at `MAX_CONNS`, `EINTR` retries on poll and socket I/O). `dracula redis-serve` loads `DRACULA_REDIS_PASSWORD`, `DRACULA_REDIS_PORT` (default `6379`; explicit `--port 8000` binds `8000` directly), and `DRACULA_REDIS_AOF_PATH` / `--aof PATH` via `config.blood`, enforces 3-strike per-connection and 20/10s global `AUTH` throttling, and refuses unauthenticated non-loopback binds.
- **Rate limiting, caching, and background jobs (`src/router_dispatch.blood`, `src/jobs.blood`):** peer-IP rate limiting (`std.os.peer_addr`, failing closed with `429` on `KeyLimitReached`, before auth and body reads), LRU/TTL query cache (256 entries, 10s TTL), `schedule.CronSchedule` validation, atomic job claiming, and default `prune_idempotency` and `prune_sessions` (which also prunes expired `dracula_revoked_jtis`).

## Build and run

Requires Blood `0.0.28` and Clang 16+. `package.blood` declares `ffi: Ffi {}` with no custom C symbols solely to call Blood's built-in `std.os.peer_addr` for peer-IP rate-limit keying.

```sh
blood pkg lock
blood build --release -o dracula
```

Run migrations, create an admin user, and start the HTTP server:

```sh
export DRACULA_API_KEY="dev-secret"
export DRACULA_JWT_SECRET="$(openssl rand -hex 24)"
export DRACULA_ENCRYPTION_KEY="$(openssl rand -hex 32)"
./dracula migrate
./dracula createsuperuser --username admin --password "change-me-123" --role admin
./dracula serve --host 127.0.0.1 --port 8000
```

Start the embedded RESP2 server (with optional disk AOF persistence):

```sh
export DRACULA_REDIS_PASSWORD="change-me-redis"
./dracula redis-serve --host 127.0.0.1 --port 6379 --aof redis.aof
```

CLI commands:

```text
dracula serve [--host H] [--port P] [--db PATH] [--dev] [--tls-cert CERT --tls-key KEY]
dracula redis-serve [--host H] [--port P] [--aof PATH]
dracula migrate [--db PATH]
dracula check [--db PATH]
dracula createsuperuser --username U [--password P] [--role admin|user|agent] [--db PATH]
dracula jobs list|run [--db PATH]
dracula routes
dracula mcp --stdio [--db PATH]
dracula doctor
```

`createsuperuser` also reads `DRACULA_ADMIN_PASSWORD` when `--password` is omitted (preferred on multi-user hosts because `--password` appears in process listings). Unknown commands, invalid flags, and config errors exit with status `1`.

## Quick requests

```sh
# Public discovery and JSON Schemas
curl -s http://127.0.0.1:8000/.well-known/agent.json | jq .
curl -s http://127.0.0.1:8000/api/v1/schemas | jq .

# Issue an HS256 JWT and call /metrics
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"change-me-123"}' | jq -r .access_token)
curl -s http://127.0.0.1:8000/metrics -H "Authorization: Bearer $TOKEN"

# Seal and open an AEAD envelope (uses HKDF subkey dracula.api.crypto.v1)
ENV=$(curl -s -X POST http://127.0.0.1:8000/api/v1/crypto/seal \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"plaintext":"secret note","aad":"item:1"}' | jq -r .envelope)
curl -s -X POST http://127.0.0.1:8000/api/v1/crypto/open \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d "{\"envelope\":\"$ENV\",\"aad\":\"item:1\"}" | jq .

# Create a project and item with idempotency
curl -s -X POST http://127.0.0.1:8000/api/v1/projects \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"name":"Castle","slug":"castle","description":"HQ"}' | jq .

curl -s -X POST http://127.0.0.1:8000/api/v1/items \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Idempotency-Key: task-001" \
  -H "Content-Type: application/json" \
  -d '{"title":"Check backups","status":"open","priority":4,"project_id":1}' | jq .

# MCP over HTTP (11 tools)
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq .
```

HTML admin UI is available at `http://127.0.0.1:8000/admin/login`.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `DRACULA_HOST` / `DRACULA_PORT` | `127.0.0.1` / `8000` | HTTP bind address. |
| `DRACULA_REDIS_PORT` | `6379` | Default `redis-serve` port (overridden by `--port`). |
| `DRACULA_REDIS_AOF_PATH` | `""` | Optional AOF snapshot file for `redis-serve` (overridden by `--aof`). |
| `DRACULA_DB_PATH` / `DRACULA_DATABASE_URL` | `dracula.db` / `""` | SQLite path (PostgreSQL URLs warn and fall back to SQLite). |
| `DRACULA_REDIS_URL` / `DRACULA_REDIS_PASSWORD` | `""` / `""` | External Redis URL (compile-verified) and `redis-serve` `AUTH` password. |
| `DRACULA_API_KEY` | `""` | Required when `require_auth=true`; grants `agent` role via Bearer token. |
| `DRACULA_JWT_SECRET` | `""` | Optional `>= 32` byte secret enabling HS256 JWT issuance/verification. |
| `DRACULA_ENCRYPTION_KEY` | `""` | Optional 64-hex-char (32-byte) key enabling `/api/v1/crypto/seal\|open`. |
| `DRACULA_CORS_ORIGINS` | `""` | Comma-separated allowed origins (credentials enabled for exact matches). |
| `DRACULA_PUBLIC_METRICS` | `false` | Expose `GET /metrics` without `admin`/`agent` authentication. |
| `DRACULA_JSON_LOGS` | `false` | Emit redacted JSON auth events on stderr. |
| `DRACULA_COOKIE_SECURE` | `false` | Set `__Host-` + `Secure` cookies (auto-enabled with TLS). |
| `DRACULA_RATE_LIMIT_RPM` / `DRACULA_RATE_LIMIT_BURST` | `600` / `120` | Per-peer-IP token bucket limits. |
| `DRACULA_SESSION_TTL_S` / `DRACULA_IDEMPOTENCY_TTL_S` | `86400` / `86400` | Session/JWT and idempotency key TTLs in seconds (`60..2592000`). |

## Query parser port (`blood-anything`)

`ports/query_spec/query_spec.py` is the Python reference implementation. Its Blood port (`ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood`) is copied to `src/query_parser.blood` (named without `_spec` because Blood puts `*_spec.blood` files in the test batch). `tests/test_e2e.py` asserts SHA-256 equality between both files.

Results on Linux `x86_64`, Blood `0.0.28`, Python `3.12.16`:

- `blood-anything gate --release --verify`: **PASS (`28/28` recorded cases matched, `verify.spec status = proved`)**
- `blood-anything fuzz --iterations 200 --shrink`: **`0` divergences**
- `blood-anything bench --iters 100 --samples 12`: Python p50 `8.0 µs`, Blood p50 `1.0 µs` (`8.00x` faster, `linearity_ok=true`)

## Tests and local measurements

```sh
blood check --all-errors
blood test
python3 -m pytest -q ports/query_spec/test_query_spec.py tests/test_e2e.py
```

Latest workspace run (Linux `x86_64`, Blood `0.0.28`):

- `blood pkg lock`: `pkg: 14 verified dependencies`
- `blood check --all-errors`: **`ok: check`**
- `blood test`: **`9/9` passed** (all 5 `libs/transfusion_*` suites plus Dracula unit, MemFs, and `verify.spec` tests; 0 failed, 0 skipped, 0 refused)
- `pytest` (`ports/query_spec/test_query_spec.py` + `tests/test_e2e.py`): **`13 passed in 2.56s`** (includes live `dracula redis-serve` with `.env` `AUTH`, 3-strike `AUTH` disconnect, `--aof` replay across restart, CRLF injection check, `WRONGTYPE`, overflow guards, JWT `alg:none` rejection, JWT logout revocation, HKDF `/api/v1/crypto/*`, CORS on `OPTIONS` and `GET`, `/metrics`, `/api/v1/schemas`, TLS 1.3 HTTPS, Admin UI, CSRF, RBAC, rate limits, and MCP stdio/HTTP)

Measured on the unstripped `0.3.0-alpha` release binary over loopback TCP (binary size below is from the latest build; latency and RSS were measured just prior to the Argon2id `19456 KiB` / AOF patch; rate limit raised for bench; 200 keep-alive requests for `/health` and cached `HIT`, 100 for uncached `dry_run=1` `MISS`, 15 cold runs for `dracula routes`):

| Metric | Result |
| --- | ---: |
| Binary size (`dracula`, unstripped) | `7.35 MiB` (`7,702,944` bytes) |
| Cold CLI startup (`dracula routes`, p50 / p95) | `3.19 ms` / `5.59 ms` |
| `GET /health` keep-alive (p50 / p95) | `301.1 µs` / `605.4 µs` |
| `GET /api/v1/items?limit=10` `X-Cache: HIT` (p50 / p95) | `247.9 µs` / `352.2 µs` |
| `GET /api/v1/items?limit=10&dry_run=1` `X-Cache: MISS` (p50 / p95) | `281.3 µs` / `570.7 µs` |
| Warm server RSS (`VmRSS`) | `8.18 MiB` (`8,372 KB`) |

## Known limits

- Runtime persistence uses SQLite (`bsqlite`) and in-process LRU caching; `pg` and external `redis` adapters in `src/db_drivers.blood` are compile-verified only because no live PostgreSQL or upstream Redis server is installed here.
- `dracula redis-serve` stores UTF-8 bulk strings only; `--aof` rewrites the bounded AOF snapshot on mutation (suited for small embedded datasets, not high-write append logs).
- Blood's `pkg/tls` is unaudited; TLS connections handle one HTTP request per connection (`Connection: close`), and OpenSSL leaf certs must include `basicConstraints=CA:FALSE`.
- Single-process, single-threaded reactor capped at `MAX_CONNS = 64`; `Transfer-Encoding: chunked` request bodies return `501`.
- `package.blood` declares `"0.3.0"` while `VERSION` in `src/errors.blood` is `"0.3.0-alpha"`.
- `src/mcp_rpc.blood` exposes 11 stateless tools (no `get_project`/`update_project`/`delete_project` or MCP idempotency keys yet), and `openapi_json()` lacks full per-response schemas on the newest routes.

See [docs/architecture.md](docs/architecture.md) for workspace layout and audit details.
