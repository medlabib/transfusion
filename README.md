# Dracula (`0.2.0-alpha`)

Dracula is a single-binary backend written in [Blood](https://github.com/anomalyco/blood) (`0.0.28`). It borrows Django's batteries-included layout—settings, migrations, declarative ORM, users, CSRF, HTML admin, background jobs, and a CLI—and exposes resources over both REST HTTP/1.1 and MCP JSON-RPC 2.0 from the same handlers.

The query filter parser started in Python (`ports/query_spec/query_spec.py`) and was ported to Blood with [`medlabib/bloodanything`](https://github.com/medlabib/bloodanything).

> Pre-alpha status: Blood's `pkg/tls` package is marked unaudited and not for production use. Run Dracula behind a reverse proxy such as Caddy or nginx for internet-facing TLS. PostgreSQL (`pg`) and Redis (`redis`) adapters compile against Blood's official packages, but runtime traffic currently uses embedded SQLite (`bsqlite`) and the in-process LRU cache.

## What is included

- **Config (`src/config.blood`):** loads defaults, `dracula.toml`, `.env`, and `DRACULA_*` environment variables via Blood's `config` package. Precedence is process env > `.env` (`DRACULA_*`) > `.env` lowercase / `dracula.toml` > defaults. Invalid ports and invalid booleans fail startup.
- **ORM and migrations (`src/orm.blood`, `src/db.blood`, `src/projects.blood`, `src/models.blood`):** declarative `ModelDef` schema DDL, foreign keys (`items.project_id -> projects.id ON DELETE SET NULL`), fluent `QuerySet` (`filter`, `exclude`, `order_by`, `limit`, `offset`, `apply_spec`, `all`, `count`, `exists`, `delete_all`), escaped SQL `LIKE` wildcards, and transactional schema migrations (`v3`).
- **Database drivers (`src/db_drivers.blood`):** embedded SQLite 3 (`bsqlite`, WAL mode, `foreign_keys=ON`, random SipHash key per connection) by default, plus compile-verified `probe_postgres` (`pg`) and `probe_redis` (`redis`) helpers.
- **Auth, users, RBAC, and sessions (`src/auth.blood`, `src/users.blood`):**
  - Constant-time Bearer token check (`Authorization: Bearer <DRACULA_API_KEY>`, role `agent`).
  - Users stored with `std.crypto.argon2id` (`8192 KiB`, 2 iterations, 1 lane, 32-byte tag, 1024-byte password cap, dummy hash check on missing or inactive accounts).
  - Opaque DB sessions storing only SHA-256 hashes of the raw token, joined against live `dracula_users.is_active` and `dracula_users.role`. Deactivating a user revokes sessions inside the same transaction.
  - Roles: `admin` (full access including `/admin/users`, user deactivation, `/admin/audit`, `/admin/jobs`), `agent` (API CRUD, audit, jobs, MCP; no `/admin/users`), and `user` (read/create/update projects and items; denied audit, jobs, deletes, and `/admin/users`).
- **CSRF and cookies (`src/csrf.blood`):** double-submit cookie on `/admin/login`, per-session token on authenticated unsafe calls, constant-time compare, `Origin`/`Referer` vs lowercase `Host` checks, `application/json` requirement on `POST /api/v1/auth/login`, `application/x-www-form-urlencoded` requirement on `POST /admin/*`, `HttpOnly; SameSite=Lax`, and `__Host-` + `Secure` when `cookie_secure = true` or TLS is enabled. Logout clears both session and CSRF cookies.
- **HTML Admin UI (`src/admin_ui.blood`):** server-rendered login, dashboard, projects, items (with `query_parser` filtering), jobs, audit log, and user management pages. Untrusted text and attributes are escaped via `html.escape_text` and `html.escape_attr`. Forms carry hidden CSRF tokens and responses set CSP (`default-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: same-origin`.
- **Non-blocking HTTP/1.1 and opt-in TLS 1.3 (`src/http_app.blood`):** `std.sys.Poll` reactor (64 concurrent sockets, 15s absolute request/handshake/write deadlines that are not extended on partial reads, 60s idle keep-alive deadline after response flush, listener backpressure at `MAX_CONNS`, `EINTR` handling, monotonic 5s scheduler ticking). Opt-in `--tls-cert` / `--tls-key` uses the same `Poll` loop with `tls.TlsServer`, coalesced post-handshake record draining, header/body framing caps, and key/seed wiping.
- **Rate limiting and caching (`src/router_dispatch.blood`):** peer-IP rate limiting via `ratelimit.KeyedLimiter` (`Rate.per_minute`, keyed with `std.os.peer_addr`, failing closed with `429` on `KeyLimitReached`, applied before auth and body reads). Bounded LRU/TTL query cache (`cache.Cache`, 256 entries, 10s TTL) returns `X-Cache: HIT|MISS`, keeps `?title__contains=dry_run` cacheable, and invalidates on writes.
- **Background jobs and TTL pruning (`src/jobs.blood`):** `schedule.CronSchedule` validation, atomic job claiming in `transaction_immediate()`, bounded exponential backoff retries, default `prune_idempotency` (hourly) and `prune_sessions` (every 15m) jobs, plus lookup-time TTL checks in `lookup_idempotency`.
- **Agent safety and MCP parity (`src/projects.blood`, `src/mcp_rpc.blood`, `src/manifest.blood`):** `dry_run` previews, `2xx`-only `body_sha256` `Idempotency-Key` replays committed atomically with audit rows in `transaction_immediate()`, fixed error envelopes, `/.well-known/agent.json`, OpenAPI 3.1 (`bearerAuth` + `sessionCookie`), and 11 MCP tools over both `POST /mcp` and `dracula mcp --stdio`.

## Build and run

Requires Blood `0.0.28` and Clang 16+. Dracula uses 12 runtime dependencies plus `verify` in `test_deps`. `package.blood` declares `ffi: Ffi {}` with no custom C symbols solely to call Blood's built-in `std.os.peer_addr` for peer-IP rate-limit keying.

```sh
blood pkg lock
blood build --release -o dracula
```

Run migrations, create an admin user, and start the server:

```sh
export DRACULA_API_KEY="dev-secret"
./dracula migrate
./dracula createsuperuser --username admin --password "change-me-123" --role admin
./dracula serve --host 127.0.0.1 --port 8000
```

CLI commands:

```text
dracula serve [--host H] [--port P] [--db PATH] [--dev] [--tls-cert CERT --tls-key KEY]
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
# Public discovery
curl -s http://127.0.0.1:8000/.well-known/agent.json | jq .

# Create a project and an item linked by foreign key
curl -s -X POST http://127.0.0.1:8000/api/v1/projects \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"name":"Castle","slug":"castle","description":"HQ"}' | jq .

curl -s -X POST http://127.0.0.1:8000/api/v1/items \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Idempotency-Key: task-001" \
  -H "Content-Type: application/json" \
  -d '{"title":"Check backups","status":"open","priority":4,"project_id":1}' | jq .

# Django-style filter and sort (cached for 10s; X-Cache: HIT|MISS)
curl -i -s "http://127.0.0.1:8000/api/v1/items?status__eq=open&priority__gte=3&sort=-priority&limit=10" \
  -H "Authorization: Bearer $DRACULA_API_KEY"

# Session login + CSRF on unsafe cookie-authenticated requests
curl -s -c cookies.txt -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"change-me-123"}' | jq .

# Trigger pending background jobs
curl -s -X POST http://127.0.0.1:8000/api/v1/jobs/run \
  -H "Authorization: Bearer $DRACULA_API_KEY" | jq .

# MCP over HTTP (11 tools)
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq .
```

HTML admin UI is available at `http://127.0.0.1:8000/admin/login`.

To plug Dracula into an MCP client over stdio:

```json
{
  "command": "/path/to/dracula",
  "args": ["mcp", "--stdio", "--db", "/path/to/dracula.db"]
}
```

## Query parser port (`blood-anything`)

`ports/query_spec/query_spec.py` is the Python reference implementation. Its Blood port (`ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood`) is copied to `src/query_parser.blood` (named without `_spec` because Blood puts `*_spec.blood` files in the test batch). `tests/test_e2e.py` checks SHA-256 equality between both files.

Results on Linux `x86_64`, Blood `0.0.28`, Python `3.12.16`:

- `blood-anything gate --release --verify`: **PASS (`28/28` recorded cases matched, `verify.spec status = proved`)**
- `blood-anything fuzz --iterations 200 --shrink`: **`0` divergences**
- `blood-anything bench --iters 100 --samples 12`: Python p50 `8.0 µs`, Blood p50 `1.0 µs` (`8.00x` faster, `linearity_ok=true`)

## Tests and local measurements

```sh
blood check --all-errors
blood test
python3 -m pytest -q ports/query_spec/test_query_spec.py
python3 -m pytest -q tests/test_e2e.py
```

Latest run: `blood check --all-errors` OK, `blood test` `4/4` passed (including `verify_model_proves_query_parser_invariants`), `ports/query_spec` `6/6` passed, `tests/test_e2e.py` `6/6` passed in `1.27s`.

Measured on the unstripped release binary on Linux `x86_64` over loopback TCP (200 keep-alive requests after 20 seeded rows; 50 unique queries for uncached `MISS`):

| Metric | Result |
| --- | ---: |
| Binary size (`dracula`, unstripped) | `7.13 MiB` (`7,473,568` bytes) |
| Cold CLI startup (`dracula routes`, p50 of 10) | `3.23 ms` |
| `GET /health` keep-alive (p50 / p95) | `203.6 µs` / `372.2 µs` |
| `GET /api/v1/items?...` `X-Cache: HIT` (p50 / p95) | `226.9 µs` / `350.7 µs` |
| `GET /api/v1/items?...` `X-Cache: MISS` (p50 / p95) | `326.5 µs` / `433.2 µs` |
| Warm server RSS (`VmRSS`) | `7.86 MiB` (`8,044 KB`) |

## Known limits

- Runtime persistence uses SQLite (`bsqlite`) and in-process LRU caching. `pg` and `redis` drivers in `src/db_drivers.blood` are compile-verified only because no live PostgreSQL or Redis server is installed in this environment.
- Blood's `pkg/tls` is unaudited; `serve --tls-cert/--tls-key` is for local dev/testing. Use Caddy or nginx for production TLS.
- Single-process, single-threaded reactor capped at `MAX_CONNS = 64`; `Transfer-Encoding: chunked` request bodies return `501`.
- TLS connections handle one HTTP request per connection (`Connection: close`), and OpenSSL leaf certs must include `basicConstraints=CA:FALSE`.
- Argon2id defaults to `8192 KiB` memory (2 iterations, 1 lane); raise `ARGON2_MEM_KIB` in `src/users.blood` to `>= 19456` for internet-facing deployments.
- `package.blood` declares version `"0.2.0"` while `VERSION` in `src/errors.blood` is `"0.2.0-alpha"`.
- `src/mcp_rpc.blood` implements stateless JSON-RPC 2.0 via `std.json.Cursor` (11 tools, no `get_project`/`update_project`/`delete_project` or MCP idempotency keys yet).

See [docs/architecture.md](docs/architecture.md) for module layout and workflow notes.
