# Security Policy

## Supported versions and status

Transfusion is pre-alpha software and is not intended for production use. Only the latest commit on `main` and the latest tagged pre-release receive security fixes.

| Version | Supported |
| --- | --- |
| `0.3.0-alpha` (`package.blood` lists `0.3.0`) / `main` | Best-effort fixes only |
| Earlier tags | No |

## Implemented security controls

Transfusion delegates cryptography to Blood's `std.crypto` module instead of custom primitives.

- **Passwords**: `std.crypto.argon2id` with `19456 KiB` memory, 2 iterations, 1 lane, a 32-byte tag, and a 1024-byte password limit (`src/users.blood`). Unknown and inactive accounts run a dummy Argon2id check.
- **Sessions and revoked JWTs**: Session tokens are stored as SHA-256 hashes joined against live user `is_active` and `role` values (`src/users.blood`, `src/db.blood`). Deactivating a user removes sessions in the same transaction. Issued JWTs carry random 16-byte `jti` values checked against `transfusion_revoked_jtis`, and logout revokes active `jti` values immediately.
- **JWT allowlist**: `transfusion_security` accepts only `HS256` and `EdDSA`, rejects `alg:none`, and validates `exp`, `nbf`, and `iat` with overflow checks. Runtime token issuance uses `HS256` and requires a `TRANSFUSION_JWT_SECRET` of at least 32 bytes.
- **CSRF and cookies**: `/admin/login` uses a double-submit cookie. Unsafe cookie-authenticated requests check a per-session CSRF token and compare `Origin`/`Referer` against lowercase `Host` (`src/csrf.blood`). Cookies set `HttpOnly` and `SameSite=Lax`, and add the `__Host-` prefix and `Secure` attribute when TLS or `cookie_secure = true` is active.
- **Authenticated encryption**: `transfusion_crypto` supports versioned AES-256-GCM and ChaCha20-Poly1305 envelopes with per-key algorithm pinning, header-bound AAD, keyring rotation, HKDF-SHA256 subkey derivation, domain-separated blind indexes, and buffer zeroization. `/api/v1/crypto/seal` and `/api/v1/crypto/open` derive an isolated HKDF subkey (`transfusion.api.crypto.v1`) and cap `aad` (1024 bytes), `plaintext` (64 KiB), and `envelope` (128 KiB).
- **Rate limiting**: HTTP rate limiting keys on `std.os.peer_addr` before authentication or body reads (`src/http_app.blood`, `src/router_dispatch.blood`) and fails closed with `429` when `max_keys` (`4096`) is reached. `transfusion redis-serve` uses constant-time `AUTH`, throttles bad auth attempts (3-strike disconnect, 20 per 10s), and refuses non-loopback binds without `TRANSFUSION_REDIS_PASSWORD`.
- **Bounded parsing and projection**: GraphQL caps query bytes (`8192`), fields (`64`), depth (`6`), arguments (`8`), variables (`16`), input nodes (`256` parsed, `4096` bound), operations (`8`), fragments (`16`), projection nodes (`4096`), and projection bytes (`1048576`). RESP2 caps bulk strings (`1048576` bytes) and nodes (`4096`), and sanitizes CRLF. HTTP caps request bodies at `1048576` bytes (`src/main.blood`).
- **SQL safety**: Database queries use parameterized SQLite statements (`bsqlite`), WAL mode, and `foreign_keys=ON`. `QuerySet` escapes SQL `LIKE` wildcards.
- **Scoped API keys and tenancy**: `/api/v1/api-keys` (default-tenant admin-only) issues `tf_` keys stored as SHA-256 hashes with role, scope allowlist, optional TTL, and tenant ID (`src/auth.blood`). Projects, items, query cache, outbox rows, and approvals enforce `tenant_id`, and schema `v6` enforces `UNIQUE(tenant_id, slug)` on `projects` (removing the cross-tenant slug collision oracle). Cluster-global REST endpoints (`/api/v1/api-keys`, `/api/v1/outbox`, `/api/v1/jobs`, `/api/v1/webhooks`, `/api/v1/approvals` list/approve, `/api/v1/audit`, `/api/v1/crypto/*`, private `/metrics`) and matching MCP tools/resources require `tenant_id == "default"`.
- **Approvals, webhooks, and request checks**: Single-use approval tokens (`transfusion_approvals`) bind to actor, tenant, action, and target ID, pre-check read-only before mutation to avoid existence oracles, and consume atomically inside `transaction_immediate()` only on 2xx responses (`src/db.blood`, `src/projects.blood`, `src/mcp_rpc.blood`). Webhook registration requires `TRANSFUSION_ENCRYPTION_KEY`, encrypts secrets as `enc:v1:`, rejects non-HTTPS, non-`:443` ports, userinfo, non-canonical hostnames, and reserved/private IPv4/IPv6 ranges; `transfusion webhooks dispatch` claims rows before POSTing with `http.ClientFetchConfig.default()` (TLS-only, private IPs blocked) and sanitizes stored error messages to 512 printable bytes (`src/jobs.blood`). `same_origin_ok` rejects malformed `Host` characters, ID and `?limit=` parsers require strict ASCII digits, `/graphql` validates `Idempotency-Key` length and printable bytes, and REST/MCP/jobs mutations enforce `Content-Type: application/json`.
- **Headers and log redaction**: Responses set `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, and `Content-Security-Policy: default-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'` (`src/errors.blood`). `transfusion_obs` redacts known secret keys and suppresses colliding reserved keys (`ts`, `level`, `msg`, `request_id`, `trace_id`, `span_id`) after trimming and case-folding. `TransfusionConfig` omits `Show` so secrets are not printed. `transfusion probe` redacts URL userinfo before printing.

## Known limits and unaudited components

- **TLS**: Blood's `pkg/tls` is unaudited. Terminate TLS at Caddy, nginx, or a load balancer in front of Transfusion rather than exposing built-in TLS directly to untrusted traffic. Built-in TLS also handles one HTTP request per connection (`Connection: close`). `transfusion probe` and `transfusion webhooks dispatch` print an explicit warning because they use `tls.Unaudited` / `crypto.Unaudited`.
- **Concurrency and proxy rate limiting**: Both the HTTP and RESP2 servers run in a single process and single thread with `MAX_CONNS = 64` concurrent sockets. Requests with `Transfer-Encoding: chunked` return `501`. Behind a reverse proxy, `std.os.peer_addr` sees the proxy IP rather than client IPs (`X-Forwarded-For` is not trusted blindly).
- **Missing cryptographic and auth standards**: Blood `0.0.28` `std.crypto` does not provide RSA, P-256, or WebAuthn primitives (only unaudited internal helpers exist inside `pkg/tls`). JWT support is limited to `HS256` and `EdDSA`, and passkeys/WebAuthn are not implemented.
- **No WASM sandbox**: Blood `0.0.28` does not include a WebAssembly sandbox runtime for untrusted plugins or extensions.
- **Adapters and persistence**: Runtime HTTP storage uses embedded SQLite (`bsqlite`). `transfusion probe` verified live TLS connectivity to Render Postgres 16 (`SELECT 1`) and Render Key Value (`PONG`), though the HTTP server itself does not yet switch its runtime queries to PostgreSQL.
- **Dependency pinning**: Blood dependencies are pinned in `package.lock` (14 locked entries pointing to Blood `v0.0.28` commit `c3b7430d145ebedb7248e0b92a86780d14c8c211` with BLAKE3 hashes). CI and `Dockerfile` pin `blood-0.0.28-linux-x86_64.tar.gz` (`6722f48ec0407017595c0539682077132385607710f1657e3766884a6483365b`) and `blood-0.0.28-macos-arm64.tar.gz` (`67037f4b13d6e8eacfd9f320dac2a02f9f6fe393263bed06d02ba281db2d9ee1`) by SHA-256.

## Reporting a vulnerability

Do not open public GitHub issues for security vulnerabilities or exploit details.

Instead, report vulnerabilities privately through GitHub Security Advisories at <https://github.com/medlabib/transfusion/security/advisories/new>, or contact the repository maintainer (`medlabib`) directly via GitHub if private advisories are unavailable.

Include:

- The affected commit or version and configuration.
- Steps to reproduce or a minimal proof of concept.
- Expected impact and any suggested fix.

Because this is a pre-alpha project maintained by a small team, response times are best-effort. Please allow reasonable time for triage and a fix before disclosing details publicly.
