# Architecture

Transfusion is organized as a Blood workspace (`workspace.blood`: `members = [".", "libs/*"]`) containing five reusable backend libraries and the Dracula framework binary. Dracula keeps runtime state linearly owned by `DraculaApp` (`db`, `cfg`, `seq`, `limiter`, `query_cache`, `metrics`, `last_tick_ns`) with no global mutable singletons and no mutexes.

```mermaid
flowchart LR
    C["HTTP/1.1, TLS 1.3, RESP2, or MCP stdio"] --> H["http_app.blood / transfusion_redis server.blood"]
    H --> R["router_dispatch.blood (rate limit, auth, CORS, cache, metrics)"]
    R --> W["transfusion_wire.blood (schema, HKDF crypto, JWT, CORS)"]
    W --> L1["transfusion_schema"]
    W --> L2["transfusion_crypto"]
    W --> L3["transfusion_security"]
    R --> L4["transfusion_obs"]
    H --> L5["transfusion_redis"]
    R --> A["admin_ui.blood (escaped HTML)"]
    R --> M["mcp_rpc.blood (11 JSON-RPC tools)"]
    R --> P["projects.blood / models.blood / jobs.blood"]
    P --> O["orm.blood + query_parser.blood + db.blood (bsqlite v4)"]
```

## Workspace layout

### Libraries (`libs/`)

| Package | Files | Notes |
| --- | --- | --- |
| `transfusion_schema` | `src/schema.blood`, `src/schema_tests.blood` | Zero capabilities. Declarative validation/coercion, top-level JSON object key scanner enforcing `forbid_extra`, strict slug/email/URL/UUID checks, and Draft 2020-12 JSON Schema export. |
| `transfusion_crypto` | `src/crypto.blood`, `src/crypto_tests.blood` | Wraps `std.crypto` AES-256-GCM, ChaCha20-Poly1305, HKDF-SHA256, HMAC-SHA256, and Ed25519. Stores `alg` per `KeyEntry`, rejects duplicate or `:`-containing `kid`, binds length-prefixed `v1:<kid>:<alg>|` into AEAD AAD, wipes keys/PRKs/plaintexts on error and return paths, and fails closed in `open_field`. |
| `transfusion_security` | `src/security.blood`, `src/security_tests.blood` | JWT (`HS256`/`EdDSA`, strict alg allowlist, strict claim type checks, overflow-safe `exp`/`nbf`/`iat`), RFC 4226/6238 HOTP/TOTP with clamped skew and `verify_totp_step`, percent-encoded `otpauth_uri`, 80-bit recovery codes, API keys, multi-`v1` webhook verification, CORS policy (no `*` with credentials, CR/LF check), safe relative redirects, HSTS helper, and unified secret redaction. |
| `transfusion_redis` | `src/resp.blood`, `src/store.blood`, `src/server.blood`, `src/redis_tests.blood` | Streaming RESP2 parser with depth (`8`), array (`1024`), bulk (`1 MiB`), and total node (`4096`) caps plus CRLF line sanitization on encode. Store enforces `WRONGTYPE`, safe `i64` arithmetic on `EXPIRE`/`SET EX`/`PX`/`INCR*`, value/collection/AOF caps, single-allocation `LPUSH`, and `MSET` pre-check. `serve_redis_with_aof` (`serve_redis` wrapper with `""`) runs on `std.sys.Poll` with constant-time `AUTH`, 3-strike per-connection disconnect and 20/10s global `AUTH` throttling, startup AOF replay and bounded snapshot rewrite on mutations (`Fs.write`), listener disarm/re-arm at 64 conns, `EINTR` retries, 15s command deadline, and per-command response flushing. |
| `transfusion_obs` | `src/obs.blood`, `src/obs_tests.blood` | Redacted JSON log formatter (skips reserved key collisions), mutex-free Prometheus registry (`2xx`/`3xx`/`4xx`/`5xx`, `# HELP`/`# TYPE`, label escaping), and overflow-safe pagination envelope. |

### Dracula framework (`src/`)

| File | Responsibility |
| --- | --- |
| `src/main.blood` | CLI (`serve`, `redis-serve`, `migrate`, `check`, `createsuperuser`, `jobs list\|run`, `routes`, `mcp --stdio`, `doctor`), config warnings, explicit `--port` and `--aof PATH` overrides on `redis-serve` (non-loopback password enforcement), TLS config error reporting, and UTF-8-safe stdio loop (1 MiB cap). |
| `src/config.blood` | Loads defaults, `dracula.toml`, `.env`, and `DRACULA_*` env vars (including `REDIS_PASSWORD`, `REDIS_PORT`, `REDIS_AOF_PATH`). Fails startup on invalid ports, booleans, non-hex/wrong-length `ENCRYPTION_KEY`, or short `JWT_SECRET`. `DraculaConfig` does not derive `Show`. |
| `src/transfusion_wire.blood` | Integration glue: aligned `Project`/`Item`/`Login` schemas (`trim: false` on password), HKDF subkey derivation (`dracula.api.crypto.v1`) for `/api/v1/crypto/*`, HS256 JWT issuance (random 16-byte `jti`) and verification against `dracula_revoked_jtis` and live `dracula_users`, and CORS header builder. |
| `src/orm.blood` | Declarative `ModelDef` DDL generator and parameterized `QuerySet` with escaped `LIKE` patterns. |
| `src/db.blood` | `bsqlite` open (WAL, `foreign_keys=ON`, random `SipKey`), transactional `v1..v4` migrations (`004_revoked_jtis`), audit log, idempotency store, session/JTI pruning, `revoke_jti`, and `is_jti_revoked`. |
| `src/db_drivers.blood` | URL scheme detection and compile-verified `probe_postgres` / `probe_redis` adapters. |
| `src/users.blood` | Argon2id hashing (`19456 KiB` OWASP minimum, 2 iters, 1 lane, 1024-byte cap), dummy hash verification, transactional `set_user_active` revoking sessions, SHA-256-hashed sessions joined against live `dracula_users`. |
| `src/auth.blood` | `AuthResult` (including `jwt_jti`/`jwt_exp`), constant-time Bearer API key check, public route allowlist. |
| `src/csrf.blood` | CSPRNG hex tokens, cookie parser, form decoder, `Origin`/`Referer` vs lowercase `Host` checks, `__Host-` + `Secure` cookies, logout clearing. |
| `src/errors.blood` | Fixed error envelope (`code`, `message`, `hint`, `retryable`, `request_id`), JSON quoting, response writers, security headers (CSP, `nosniff`, `DENY`, `same-origin`). |
| `src/projects.blood` / `src/models.blood` | `projects` (slug delegated to `transfusion_schema.is_valid_slug`) and `items` CRUD with atomic audit + `2xx`-only `Idempotency-Key` transactions. |
| `src/jobs.blood` | `schedule.CronSchedule` validation, transactional default seeding, atomic claiming, exponential backoff retries. |
| `src/admin_ui.blood` | Escaped server-rendered HTML pages (`login`, dashboard, `projects`, `items`, `jobs`, `audit`, `users`). |
| `src/router_dispatch.blood` | Rate limiting before auth/body reads, RBAC, CSRF, CORS splicing on `/api/*`, `handle_request` wrapper recording real HTTP status and latency in `h.metrics`, JWT revocation on logout, hardened `/api/v1/crypto/seal\|open` (JSON `Content-Type`, strict `aad`/UTF-8, HKDF subkey, audit rows), LRU/TTL query cache, Admin, and MCP dispatch. |
| `src/http_app.blood` | Non-blocking `std.sys.Poll` HTTP/1.1 and opt-in TLS 1.3 reactors with `std.os.peer_addr` IP keying, 15s request/handshake/write deadlines, 60s idle deadline, listener disarm/re-arm, `EINTR` retries on poll and socket I/O, monotonic 5s job ticking, and `active_conns` tracking. |
| `src/mcp_rpc.blood` | Stateless JSON-RPC 2.0 dispatcher (11 tools, 3 resources) with RBAC and mutation-only cache invalidation. |
| `src/manifest.blood` | `/.well-known/agent.json`, OpenAPI 3.1, and CLI route table. |
| `src/query_parser.blood` / `src/query_verify_tests.blood` | Byte-for-byte `blood-anything` port of `ports/query_spec/query_spec.py` and finite-state `verify.spec` check. |
| `src/dracula_tests.blood` | Unit and `MemFs` integration tests (migrations `v4`, ORM, Argon2id, sessions, CSRF, jobs, XSS escaping, MCP RBAC). |

## Design notes

- **Why `std.sys.Poll` instead of `http.serve_handler`:** Blood's `http.Handler.handle` omits `needs { std.sys.Fs, std.sys.Clock }`. Running `http.parse_head` and `http.begin_response` directly in `Poll` keeps effects explicit and lets `DraculaApp` own `bsqlite.Database` linearly without locks.
- **Why `ffi: Ffi {}`:** `std.sys.Net.accept_nonblocking` returns only `std.os.Fd`; `std.os.peer_addr(fd)` (`needs { std.os.Libc }`) provides peer-IP rate-limit keying with zero custom C symbols.
- **Why `blood-anything`:** `ports/query_spec/query_spec.py` passed `record` (28 cases), `gate --release --verify` (`verify.spec status = proved`), `fuzz --iterations 200 --shrink` (`0` divergences), and `bench` (`8.0 µs` -> `1.0 µs`, `8.00x` speedup). `tests/test_e2e.py` asserts SHA-256 equality with `src/query_parser.blood`.

## Audit history (`swarm-orchestrator`)

- **`v0.2.0-alpha` audit:** `CHANGES_REQUIRED` (7 `[HIGH]`, 12 `[MEDIUM]`, 12 `[LOW]`). Fixed peer-IP rate limiting, slowloris deadlines, non-blocking TLS 1.3, `.env` precedence, strict booleans, CSRF/Origin/`__Host-` cookies, joined session lookup, transactional deactivation, dummy Argon2id check, atomic job claiming, CSP, and `.gitignore`.
- **`v0.3.0-alpha` audit:** `CHANGES_REQUIRED` (8 `[HIGH]`, 14 `[MEDIUM]`, plus `[LOW]` items). All `[HIGH]` and `[MEDIUM]` findings and key `[LOW]` items were fixed before publishing:
  - **Auth and crypto:** added `dracula_revoked_jtis` migration (`v4`) + logout revocation + live user status/role check in `check_jwt_bearer`; derived HKDF subkey (`dracula.api.crypto.v1`) for `/api/v1/crypto/*` with `Content-Type`, strict `aad`/UTF-8 checks, payload bounds, and audit logs; pinned AEAD `alg` per `KeyEntry`, bound `v1:<kid>:<alg>|` into AAD, rejected duplicate/`:` `kid`, wiped buffers on all error/return paths, failed closed in `open_field`, domain-separated `blind_index`, and disabled password trimming in `login_schema`.
  - **Security library:** strict JWT claim parsing and overflow-safe `exp`/`nbf`/`iat`; bounded TOTP skew + `verify_totp_step`; percent-encoded `otpauth_uri`; 80-bit recovery codes; empty-secret rejection, duplicate-`t=` rejection, overflow-safe replay window, and multi-`v1` webhook verification; CORS blocking `*` with credentials and CR/LF origins, plus attaching CORS headers to `/api/*` responses; unified secret redaction list in `transfusion_security` and `transfusion_obs`.
  - **Schema, Redis, observability, and reactor:** enforced `forbid_extra` and tightened slug/email/URL checks in `transfusion_schema` (aligned with `projects.blood`/`models.blood`); sanitized RESP2 CRLF on encode and capped total nested nodes; added `WRONGTYPE`, safe `i64` arithmetic, caps, single-alloc `LPUSH`, `MSET` pre-check, `FLUSHDB` AOF clear, and `PERSIST` AOF logging in `RedisStore`; added listener disarm/re-arm, `EINTR` retries, 15s command deadline, and per-command flushing (AOF off) in `serve_redis`; loaded `DRACULA_REDIS_PASSWORD` from `config.blood` and refused non-loopback binds without it; escaped Prometheus labels, added `3xx` + `# HELP`/`# TYPE`, prevented `page_envelope` overflow, retried `EINTR` in `http_app.blood`, removed `Show` from `DraculaConfig`, validated `ENCRYPTION_KEY`/`JWT_SECRET` at startup, restricted `public_metrics` to `GET`, and expanded `.gitignore` and regression tests.

Deferred items are listed under **Known limits** in [README.md](../README.md).
