# Architecture

Dracula keeps runtime state linearly owned by `DraculaApp` (`db`, `cfg`, `seq`, `limiter`, `query_cache`, `last_tick_ns`). There are no global mutable singletons and no mutexes.

```mermaid
flowchart LR
    C["HTTP/1.1, TLS 1.3, or MCP stdio"] --> H["http_app.blood (Poll) / main.blood"]
    H --> R["router_dispatch.blood (rate limit, auth, CSRF, cache)"]
    R --> A["admin_ui.blood (escaped HTML)"]
    R --> M["mcp_rpc.blood (11 JSON-RPC tools)"]
    R --> P["projects.blood / models.blood / jobs.blood"]
    M --> P
    A --> P
    P --> O["orm.blood (ModelDef, QuerySet)"]
    O --> Q["query_parser.blood (blood-anything port)"]
    O --> D["db.blood (bsqlite, migrations v3, audit, idempotency)"]
    D --> DR["db_drivers.blood (sqlite default; pg/redis adapters)"]
```

## Module layout

| File | Responsibility |
| --- | --- |
| `src/main.blood` | CLI (`serve`, `migrate`, `check`, `createsuperuser`, `jobs list\|run`, `routes`, `mcp --stdio`, `doctor`), warnings for Postgres fallback / non-loopback `--dev` / insecure cookies, per-variant TLS config error reporting, byte-buffered UTF-8-safe stdio loop (1 MiB cap). |
| `src/config.blood` | Loads defaults, `dracula.toml`, `.env` (including verbatim `DRACULA_*` keys), and `DRACULA_*` env vars. Fails startup on invalid ports or booleans. |
| `src/orm.blood` | Declarative `ModelDef` / `FieldDef` DDL generator and parameterized `QuerySet` (`filter`, `exclude`, `order_by`, `limit`, `offset`, `apply_spec`, `all`, `count`, `exists`, `delete_all`) with escaped `LIKE` patterns and built-in models (`projects`, `items`, `dracula_users`, `dracula_sessions`, `dracula_jobs`). |
| `src/db.blood` | `bsqlite` open with random `SipKey`, WAL mode, `foreign_keys=ON`, transactional `v1..v3` migrations, allowlisted `table_has_column`/`count_table`, audit log, lookup-time TTL check in `lookup_idempotency`, and pruning helpers. |
| `src/db_drivers.blood` | URL scheme detection (`sqlite://`, `postgres://`, `postgresql://`), compile-verified `probe_postgres` (`pg`) and `probe_redis` (`redis`). |
| `src/users.blood` | `std.crypto.argon2id` hashing (`8192 KiB`, 2 iters, 1 lane, 1024-byte cap), dummy hash verification for missing/inactive accounts, transactional `set_user_active` revoking sessions, SHA-256-hashed DB sessions joined against live `dracula_users`. |
| `src/auth.blood` | Constant-time Bearer check (`std.crypto.ct_eq`, role `agent`), public route allowlist. |
| `src/csrf.blood` | CSPRNG hex tokens, cookie parser, form-urlencoded decoder, lowercase fail-closed `Origin`/`Referer` vs `Host` check (stopping at `/`, `?`, `#`), `__Host-` + `Secure` cookie naming when `cookie_secure = true`, and logout clearing for both cookies. |
| `src/errors.blood` | Fixed error envelope (`code`, `message`, `hint`, `retryable`, `request_id`), JSON quoting, HTTP response writers, security headers (`nosniff`, `DENY`, `same-origin`, CSP with `form-action 'self'; base-uri 'none'`). |
| `src/projects.blood` | `projects` CRUD and shared atomic `run_resource_tx` helper (mutation + audit + `2xx`-only `body_hash` idempotency in `transaction_immediate()`). |
| `src/models.blood` | `items` CRUD on `orm.blood` `QuerySet` with `project_id` foreign key and `notes` cap (16 KiB). |
| `src/jobs.blood` | `schedule.CronSchedule` validation, transactional default job seeding, atomic job claiming in `transaction_immediate()`, bounded exponential backoff retries. |
| `src/admin_ui.blood` | Server-rendered HTML pages (`login`, dashboard, `projects`, `items`, `jobs`, `audit`, `users` with Activate/Deactivate toggle) using `html.escape_text` and `html.escape_attr`. |
| `src/router_dispatch.blood` | `DraculaApp` container, `Rate.per_minute` rate limiting before auth/body reads (failing closed on `KeyLimitReached`), RBAC (`admin`, `agent`, `user`), CSRF enforcement, `Content-Type` validation, LRU/TTL query cache with mutation-only MCP invalidation, REST + Admin + MCP routing. |
| `src/http_app.blood` | Non-blocking `std.sys.Poll` reactors for HTTP/1.1 (`serve_dracula`) and opt-in TLS 1.3 (`serve_dracula_tls`) with `std.os.peer_addr` IP keying, absolute 15s request/handshake/write deadlines, 60s idle deadline after response flush, listener disarm/re-arm at `MAX_CONNS = 64`, `EINTR` handling, monotonic 5s job ticking, coalesced `rx_enc` draining, header/body caps, and PEM/seed wiping. |
| `src/mcp_rpc.blood` | Stateless JSON-RPC 2.0 dispatcher (11 tools, 3 resources) enforcing RBAC, config-driven idempotency TTL, audit logging on job tools, and returning `(Option<str>, mutated)`. |
| `src/manifest.blood` | `/.well-known/agent.json`, OpenAPI 3.1 (`bearerAuth` + `sessionCookie`), and CLI route table. |
| `src/query_parser.blood` | Byte-for-byte copy of `ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood`. |
| `src/query_verify_tests.blood` | Finite-state `verify.spec` model check for `query_parser.blood` invariants. |
| `src/dracula_tests.blood` | Unit and `MemFs` integration tests for auth, CSRF/`__Host-` cookies, Origin edge cases, ORM DDL/QuerySet/FK, LIKE escaping, XSS escaping, TTL lookup expiry, Argon2id/sessions/deactivation, jobs/pruning, and MCP RBAC. |

## Why `serve_dracula` instead of `http.serve_handler`

Blood's `http.Handler.handle` signature has no `needs { std.sys.Fs, std.sys.Clock }` clause, and the compiler rejects providing `std.sys.SystemFs` inside a non-entry function. Calling `http.parse_head` and `http.begin_response` directly from `std.sys.Poll` keeps effects explicit and lets `DraculaApp` hold `bsqlite.Database` linearly without `Shared<Mutex<...>>`.

`serve_dracula_tls` models each TLS connection as a linear `TlsConnSlot` holding `linear enum TlsState { Handshaking, Open, Closing }`, moving `ServerHandshake` and `Session` cleanly across non-blocking poll steps and aborting them deterministically on disconnect, timeout, or error.

## Peer-IP rate limiting and `ffi: Ffi {}`

Blood's `std.sys.Net.accept_nonblocking` returns `std.os.Fd` without the peer address. To prevent rate-limit bypass by reconnecting, `http_app.blood` calls Blood's built-in `std.os.peer_addr(fd)` (`needs { std.os.Libc }`), which requires `ffi: Ffi {}` in `package.blood` with no custom C symbols.

## How `blood-anything` was used

1. Wrote `ports/query_spec/query_spec.py` and `ports/query_spec/test_query_spec.py` (`6/6` passed).
2. Ran `blood-anything analyze`, `record` (28 cases), and `bridge --target native --verify --refresh-tests`.
3. Passed `blood-anything gate --release --verify` (`28/28` cases, `verify.spec status = proved`), `fuzz --iterations 200 --shrink` (`0` divergences), and `bench` (`8.00x` speedup: `8.0 µs` -> `1.0 µs`).
4. Left `blood-anything`'s hash-locked `port_spec_tests.blood` template intact (to avoid `E_HARNESS_TAMPERED`) and placed the real `query_parser.blood` `verify.spec` model check in `src/query_verify_tests.blood`.
5. Copied `port.blood` to `src/query_parser.blood` because Blood skips `*_spec.blood` files during `blood build`. `tests/test_e2e.py` asserts SHA-256 equality between both files.

## Review and verification loop (`swarm-orchestrator`)

Work followed `Plan -> Distribute -> Implement -> Review/Test -> Ship` from [`medlabib/swarm-orchestrator`](https://github.com/medlabib/swarm-orchestrator). An independent read-only Reviewer/Tester subagent audited v0.2.0-alpha and returned `CHANGES_REQUIRED` with 7 `[HIGH]`, 12 `[MEDIUM]`, and 12 `[LOW]` findings.

Fixes applied before commit:
- **Rate limiting and slowloris:** switched to `std.os.peer_addr` IP keying, exact `Rate.per_minute`, rate limiting before auth/body reads (failing closed on `KeyLimitReached`), absolute 15s request/handshake/write deadlines without partial-read reset, 60s idle deadline only after response flush, listener disarm/re-arm at `MAX_CONNS`, `EINTR` handling, and monotonic 5s scheduler ticking.
- **TLS 1.3:** moved `serve_dracula_tls` into `std.sys.Poll`, added `rx_enc` draining after handshake and multi-record reads, capped headers before `\r\n\r\n`, rejected `chunked`/`content_length > max_body` before body buffering, handled `sess.open` errors/alerts, wiped `key_pem` and handshake seeds, and returned per-variant `ServerConfigError` messages.
- **Config, auth, CSRF, and RBAC:** fixed `.env` `DRACULA_*` precedence and strict boolean parsing, removed static `"fallback"` CSRF token, added `Origin`/`Content-Type` checks on login and admin POSTs, added `__Host-` + `Secure` cookies and full logout cookie clearing, joined live `dracula_users` in `lookup_session`, added dummy Argon2id verification + 1024-byte cap + transactional deactivation + Admin toggle UI, enforced RBAC on API/Admin/MCP routes, tightened CSP, audited login/logout/user/MCP job actions, enforced lookup-time idempotency TTL, made migrations/default jobs/job claiming transactional, allowlisted `table_has_column`, and fixed `dry_run` cache bypass + mutation-only MCP cache invalidation.
- **Test and hygiene updates:** added `*.pem`/`*.key`/`*.crt`/`*.p12` to `.gitignore`, isolated E2E env vars from host `DRACULA_*`, fixed `.env` precedence test, and added live tests for reconnect-proof `429`, RBAC `403`, admin user deactivation, login CSRF/`415`, `__Host-` + `Secure` TLS cookies, TLS POST + `413`, and valid admin form CSRF submission.

Remaining deferred items (also noted in `README.md`): PostgreSQL/Redis live runtime wiring, multi-request TLS keep-alive, `get_project`/`update_project`/`delete_project` MCP tools, and expanding `src/query_verify_tests.blood` beyond its current small finite-state bounds.
