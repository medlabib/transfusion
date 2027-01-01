# Architecture

[README](../README.md) | [Live docs](https://medlabib.github.io/transfusion/docs/) | [Releases](https://github.com/medlabib/transfusion/releases) | [bloodanything](https://github.com/medlabib/bloodanything) | [Blood](https://github.com/anomalyco/blood)

> Pre-alpha: Transfusion is not for production use.

Transfusion is a Blood workspace ([`workspace.blood`](../workspace.blood): `members = [".", "libs/*"]`) with seven backend libraries and the `transfusion` server binary. Runtime state is linearly owned by `TransfusionApp` (`db`, `cfg`, `seq`, `limiter`, `query_cache`, `metrics`, `last_tick_ns`) with no global mutable singletons and no mutexes.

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
    R --> A["admin_ui.blood (blood-themed HTML)"]
    R --> M["mcp_rpc.blood (28 JSON-RPC tools)"]
    R --> G["graphql_api.blood (queries + mutations)"]
    G --> L6["transfusion_graphql"]
    G --> P["projects.blood / models.blood / jobs.blood"]
    R --> P
    P --> O["orm.blood + transfusion_orm + query_parser.blood + db.blood (bsqlite v6)"]
```

## Workspace layout

### Libraries

| Package | Files | Notes |
| --- | --- | --- |
| [`transfusion_schema`](../libs/transfusion_schema) | [`schema.blood`](../libs/transfusion_schema/src/schema.blood), [`schema_tests.blood`](../libs/transfusion_schema/src/schema_tests.blood) | Zero capabilities, zero deps. Validation and coercion (`Str`, `Int`, `Float` with NaN guard, `Bool`, `Email`, `Slug`, `Url`, `Uuid`, `Enum`, `StrList`, `IntList`), exclusive bounds, `multiple_of`, affixes, aliases, `strict` mode, nested/array path validation, `CrossRule` checks, `model_dump_json`, `errors_detail_json`, `forbid_extra`, strict slug/email/URL/UUID checks, and Draft 2020-12 JSON Schema export. |
| [`transfusion_crypto`](../libs/transfusion_crypto) | [`crypto.blood`](../libs/transfusion_crypto/src/crypto.blood), [`crypto_tests.blood`](../libs/transfusion_crypto/src/crypto_tests.blood) | Wraps `std.crypto` AES-256-GCM, ChaCha20-Poly1305, HKDF-SHA256, HMAC-SHA256, and Ed25519. Stores `alg` per `KeyEntry`, rejects duplicate or `:`-containing `kid`, binds length-prefixed `v1:<kid>:<alg>\|` into AEAD AAD, wipes keys/PRKs/plaintexts on error and return paths, and fails closed in `open_field`. |
| [`transfusion_security`](../libs/transfusion_security) | [`security.blood`](../libs/transfusion_security/src/security.blood), [`security_tests.blood`](../libs/transfusion_security/src/security_tests.blood) | JWT (`HS256`/`EdDSA`, strict alg allowlist, strict claim type checks, overflow-safe `exp`/`nbf`/`iat`), RFC 4226/6238 HOTP/TOTP with clamped skew and `verify_totp_step`, percent-encoded `otpauth_uri`, 80-bit recovery codes, API keys, multi-`v1` webhook verification, CORS policy (no `*` with credentials, CR/LF check), safe relative redirects, HSTS helper, and secret redaction. |
| [`transfusion_redis`](../libs/transfusion_redis) | [`resp.blood`](../libs/transfusion_redis/src/resp.blood), [`store.blood`](../libs/transfusion_redis/src/store.blood), [`server.blood`](../libs/transfusion_redis/src/server.blood), [`redis_tests.blood`](../libs/transfusion_redis/src/redis_tests.blood) | Streaming RESP2 parser (`parse_resp`) with depth (`8`), array (`1024`), bulk (`1 MiB`), and total node (`4096`) caps plus CRLF sanitization on encode. Store enforces `WRONGTYPE`, safe `i64` arithmetic on `EXPIRE`/`SET EX`/`PX`/`INCR*`, caps, single-allocation `LPUSH`, and `MSET` pre-check. `serve_redis_with_aof` runs on `std.sys.Poll` with constant-time `AUTH`, 3-strike per-connection disconnect and 20/10s global throttling, startup AOF replay and snapshot rewrite (`Fs.write`), listener disarm/re-arm at 64 conns, `EINTR` retries, 15s command deadline, and per-command flushing. |
| [`transfusion_obs`](../libs/transfusion_obs) | [`obs.blood`](../libs/transfusion_obs/src/obs.blood), [`obs_tests.blood`](../libs/transfusion_obs/src/obs_tests.blood) | Redacted JSON log formatter (case-insensitive/trimmed reserved-key suppression), strict W3C `parse_traceparent` and `format_log_with_trace`, mutex-free Prometheus registry (`2xx`/`3xx`/`4xx`/`5xx`, `# HELP`/`# TYPE`, label escaping), and overflow-safe pagination envelope. |
| [`transfusion_graphql`](../libs/transfusion_graphql) | [`graphql.blood`](../libs/transfusion_graphql/src/graphql.blood), [`graphql_tests.blood`](../libs/transfusion_graphql/src/graphql_tests.blood) | Capability-free bounded query parser, scalars/lists/enums/input objects, fragments, abstract types, lazy introspection, opt-in mutations and single-root subscriptions, persisted SHA-256 operations, `check_permissions_with_all_roots`, SDL emission, and JSON projection. |
| [`transfusion_orm`](../libs/transfusion_orm) | [`orm.blood`](../libs/transfusion_orm/src/orm.blood), [`orm_tests.blood`](../libs/transfusion_orm/src/orm_tests.blood) | Zero capabilities, zero deps. Dialect-aware (`Sqlite` / `Postgres`) ORM: DDL generation with composite `UNIQUE`, `FK`, `CHECK`, `diff_models` migration planner, identifier/value validation, fluent `Query` (joins, `GROUP BY`, `HAVING`, aggregates, `IN`, `BETWEEN`, `OR`, `NOT`, escaped `LIKE`, `for_tenant`), `INSERT`/`UPSERT`/batch insert, un-scoped `UPDATE`/`DELETE` safety rails, and batched `IN (...)` relation loader. |

### Framework core

| File | Responsibility |
| --- | --- |
| [`src/main.blood`](../src/main.blood) | CLI (`serve`, `dev`, `redis-serve`, `probe`, `startproject`, `startapp`, `apps list`, `makemigrations`, `showmigrations`, `new`, `scaffold model`, `config check`, `migrate`, `check --deploy`, `dumpdata`, `loaddata`, `fixtures load`, `createsuperuser`, `changepassword`, `jobs list\|run`, `webhooks dispatch`, `routes \| showurls`, `schema graphql\|openapi\|json\|agent\|asyncapi\|proto`, `sdk ts`, `mcp --stdio`, `manage`, `doctor`), config warnings, TLS error reporting, and UTF-8 stdio loop (1 MiB cap). |
| [`src/dx.blood`](../src/dx.blood), [`src/dx_tests.blood`](../src/dx_tests.blood) | Starter app scaffolding, model/SQL/test codegen, bounded JSON fixture loading (symlink-safe, 64 KiB cap), offline TypeScript client export, and bounded directory-snapshot `dev` checks. |
| [`src/config.blood`](../src/config.blood) | Single-read `transfusion.toml` validation (BOM, `\r\n`, multiline arrays, unknown keys), `.env`, and `TRANSFUSION_*` env vars. Rejects invalid ports, booleans, control characters (including on secrets), bad hex keys, and short `JWT_SECRET`. `TransfusionConfig` omits `Show`. |
| [`src/transfusion_wire.blood`](../src/transfusion_wire.blood) | Integration glue: aligned `Project`/`Item`/`Login` schemas (`trim: false` on password), HKDF subkey (`transfusion.api.crypto.v1`) for `/api/v1/crypto/*`, HS256 JWT issuance (random 16-byte `jti`) and checks against `transfusion_revoked_jtis` and live `transfusion_users`, and CORS headers. |
| [`src/orm.blood`](../src/orm.blood) | `ModelDef` DDL generator, parameterized `QuerySet` with escaped `LIKE` patterns, and `bsqlite` execution bridge (`orm_params_to_sqlite`, `exec_orm_stmt`, `query_orm_stmt`) for `transfusion_orm.Statement`. |
| [`src/db.blood`](../src/db.blood) | `bsqlite` open (WAL, `foreign_keys=ON`, random `SipKey`), transactional `v1..v6` migrations (`v6` per-tenant `UNIQUE(tenant_id, slug)` on `projects` with `_item_proj_map` FK preservation), clean `v6 <-> v5` and `v3 -> v2` `rollback_migration`, audit log, idempotency store, session/JTI pruning, tenant-bound `transfusion_outbox`, and single-use `transfusion_approvals`. |
| [`src/db_drivers.blood`](../src/db_drivers.blood) | URL scheme detection, `redact_url_credentials`, and live-verified `probe_postgres` / `probe_redis` helpers (tested against Render Postgres 16 and Key Value over TLS). |
| [`src/users.blood`](../src/users.blood) | Argon2id hashing (`19456 KiB` OWASP minimum, 2 iters, 1 lane, 1024-byte cap), dummy hash verification, transactional `set_user_active` and `change_user_password`, `list_users_json` (no hashes), and SHA-256-hashed sessions joined against live `transfusion_users`. |
| [`src/manage.blood`](../src/manage.blood) | Django-style modular `startproject`, `startapp`, `makemigrations`, `apps list`, `showmigrations`, `dumpdata` (default-tenant), `deploy_check_issues`, and idempotent `bootstrap_admin_from_env`. |
| [`src/auth.blood`](../src/auth.blood) | `AuthResult` (`jwt_jti`/`jwt_exp`, `scopes`, `tenant_id`), constant-time master Bearer key check, SHA-256-hashed `tf_` scoped API keys with TTL and revocation, and public route allowlist. |
| [`src/csrf.blood`](../src/csrf.blood) | CSPRNG hex tokens, cookie parser, form decoder, `Origin`/`Referer` vs lowercase `Host` (rejecting `@`, `/`, `\`, spaces, and ctl chars), `__Host-` + `Secure` cookies, logout clearing. |
| [`src/errors.blood`](../src/errors.blood) | Error envelope (`code`, `message`, `hint`, `retryable`, `request_id`), JSON quoting, response writers, and security headers (CSP, `nosniff`, `DENY`, `same-origin`). |
| [`src/projects.blood`](../src/projects.blood), [`src/models.blood`](../src/models.blood) | Tenant-scoped projects and items CRUD with atomic audit, `2xx`-only `Idempotency-Key` transactions, outbox insert, and atomic approval consumption (`run_resource_tx_with_approval`, `approval_failed` 403 vs DB 500). |
| [`src/jobs.blood`](../src/jobs.blood) | `schedule.CronSchedule` validation, transactional default seeding, atomic claiming, stale-lease recovery (`recover_stale_jobs`), DLQ replay, sanitized `fail_outbox_attempt`, encrypted HTTPS webhook registration, strict SSRF filtering, HMAC-SHA256 signing, and `dispatch_outbox_webhooks` (claim-before-POST, TLS-only `http.ClientFetchConfig.default()`). |
| [`src/admin_ui.blood`](../src/admin_ui.blood) | Blood-themed dark HTML admin console with sidebar navigation, `aria-current="page"`, `@container` responsive stacked tables, `<search>` filtering, explicit labels, and escaped views (`login`, dashboard, `projects`, `items`, `jobs`, `outbox`, `webhooks`, `approvals`, `audit`, `api-keys`, `users`). |
| [`src/router_dispatch.blood`](../src/router_dispatch.blood) | Rate limiting before auth and body reads, RBAC, strict ASCII digit ID/limit parsing, `default`-tenant guards on global admin REST/HTML endpoints, admin self-deactivation guard, `application/json` checks on REST/MCP/jobs mutations, `/graphql` `Idempotency-Key` bounds, CSRF, CORS splicing, `RequestHookCtx` (`before_request_hook`/`after_request_hook`), enriched `/ready`, tenant-isolated LRU cache, Admin, and MCP dispatch. |
| [`src/http_app.blood`](../src/http_app.blood) | Non-blocking `std.sys.Poll` HTTP/1.1 and opt-in TLS 1.3 reactors with `std.os.peer_addr`, 15s deadlines, 60s idle deadline, listener disarm/re-arm, `EINTR` retries, 5s job ticking, and `std.sys.Signals` graceful `SIGTERM`/`SIGINT` drain (5s deadline). |
| [`src/mcp_rpc.blood`](../src/mcp_rpc.blood) | Stateless JSON-RPC 2.0 dispatcher (28 annotated tools, `structuredContent`, 7 resources, 2 URI templates, 3 validated prompts) with RBAC, scopes, `default`-tenant guard on global tools/resources, tenant+actor idempotency namespacing, config-aware webhook creation, non-oracle approval pre-check, and mutation-only cache invalidation. |
| [`src/graphql_api.blood`](../src/graphql_api.blood) | Project/item queries, batched `IN (...)` relationships, pagination, privileged `auditEvents`, mutations via `run_resource_tx`, introspection, and RBAC through `check_permissions_with_all_roots`. [Usage and limits](graphql.md). |
| [`src/manifest.blood`](../src/manifest.blood) | `/.well-known/agent.json`, OpenAPI 3.1, AsyncAPI 3.0 contract, Protobuf contract, and CLI route table. |
| [`src/query_parser.blood`](../src/query_parser.blood), [`src/query_verify_tests.blood`](../src/query_verify_tests.blood) | Byte-for-byte [bloodanything](https://github.com/medlabib/bloodanything) port of [`ports/query_spec/query_spec.py`](../ports/query_spec/query_spec.py) and finite-state `verify.spec` check. |
| [`src/transfusion_tests.blood`](../src/transfusion_tests.blood), [`src/wave_b_tests.blood`](../src/wave_b_tests.blood), [`src/manage_tests.blood`](../src/manage_tests.blood), [`src/fuzz_tests.blood`](../src/fuzz_tests.blood) | Unit and `MemFs` integration tests (migrations `v6`, rollbacks, scoped keys, tenancy, outbox, SSRF, approvals, `traceparent`, `manage` CLI, upgraded Admin UI, 28-tool MCP, security regressions) plus 4 seeded `verify.property` fuzz tests (`120` trials each). |

## Design notes

Blood's `http.Handler.handle` omits `needs { std.sys.Fs, std.sys.Clock }`. Calling `http.parse_head` and `http.begin_response` directly inside `std.sys.Poll` keeps effects explicit and lets `TransfusionApp` own `bsqlite.Database` linearly without locks.

`std.sys.Net.accept_nonblocking` returns only `std.os.Fd`, so Transfusion declares `ffi: Ffi {}` with zero custom C symbols to call `std.os.peer_addr(fd)` (`needs { std.os.Libc }`) for peer-IP rate-limit keying.

[`ports/query_spec/query_spec.py`](../ports/query_spec/query_spec.py) was ported with [medlabib/bloodanything](https://github.com/medlabib/bloodanything) and passed `record` (28 cases), `gate --release --verify` (`verify.spec status = proved`), `fuzz --iterations 200 --shrink` (`0` divergences), and `bench` (`8.0 µs` to `1.0 µs`, `8.00x`). [`tests/test_e2e.py`](../tests/test_e2e.py) checks SHA-256 equality with [`src/query_parser.blood`](../src/query_parser.blood).

## Audit history

The `v0.2.0-alpha` audit returned `CHANGES_REQUIRED` (7 high, 12 medium, 12 low). Fixes covered peer-IP rate limiting, slowloris deadlines, non-blocking TLS 1.3, `.env` precedence, strict booleans, CSRF/`Origin`/`__Host-` cookies, joined session lookup, transactional deactivation, dummy Argon2id check, atomic job claiming, CSP, and `.gitignore`.

The `v0.3.0-alpha` audit returned `CHANGES_REQUIRED` (8 high, 14 medium, plus low items). Fixes before publishing added `transfusion_revoked_jtis` (migration `v4`), logout revocation, live user status/role checks in `check_jwt_bearer`, HKDF subkey derivation for `/api/v1/crypto/*` with strict JSON/`aad`/UTF-8 checks and audit rows, per-key AEAD `alg` pinning with header-bound AAD, buffer wiping on error and return paths, fail-closed `open_field`, domain-separated `blind_index`, and `trim: false` on login passwords. In `transfusion_security`, strict JWT claim parsing, overflow-safe `exp`/`nbf`/`iat`, bounded TOTP skew, `verify_totp_step`, percent-encoded `otpauth_uri`, 80-bit recovery codes, empty-secret/duplicate-`t=` webhook checks, multi-`v1` webhook verification, stricter CORS rules spliced onto `/api/*`, and a unified secret redaction list landed together. `transfusion_schema` gained `forbid_extra` and tighter slug/email/URL checks; `transfusion_redis` gained CRLF sanitization, node caps, `WRONGTYPE`, safe `i64` arithmetic, single-alloc `LPUSH`, `MSET` pre-checks, `FLUSHDB`/`PERSIST` AOF handling, disarm/re-arm, `EINTR` retries, 15s command deadlines, per-command flushing, and `TRANSFUSION_REDIS_PASSWORD` loading; `transfusion_obs` and `http_app.blood` gained Prometheus label escaping, `3xx` counters, `# HELP`/`# TYPE`, overflow-safe `page_envelope`, `EINTR` retries, startup validation for `ENCRYPTION_KEY`/`JWT_SECRET`, `GET`-only `public_metrics`, and removal of `Show` from `TransfusionConfig`.

Deferred items are listed under **Known limits** in [README.md](../README.md#known-limits).

See the [roadmap](roadmap.md) for planned capabilities and their acceptance gates.
