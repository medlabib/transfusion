# Dracula (`0.1.0-prealpha`)

Dracula is a single-binary backend written in [Blood](https://github.com/anomalyco/blood) (`0.0.28`). It borrows Django's batteries-included setup—settings, migrations, models, auth, and a management CLI—and exposes every operation over both REST HTTP/1.1 and MCP JSON-RPC 2.0 from the same handlers.

The core query parser started in Python (`ports/query_spec/query_spec.py`) and was ported to Blood using [`medlabib/bloodanything`](https://github.com/medlabib/bloodanything).

> Pre-alpha status: the HTTP server runs a single-threaded blocking accept loop without socket read timeouts (`SO_RCVTIMEO`). Keep it on localhost or behind a reverse proxy such as Caddy or nginx for untrusted traffic.

## What is included

- **Config:** loads defaults, `dracula.toml`, `.env`, and `DRACULA_*` environment variables via Blood's `config` package (`DRACULA_*` takes precedence).
- **Database and migrations:** embeds SQLite 3 through `bsqlite` (WAL mode, foreign keys, random SipHash key per connection). `dracula migrate` tracks versions in `dracula_migrations`.
- **Auth:** requires `Authorization: Bearer <DRACULA_API_KEY>` on `/api/v1/*` and `/mcp` when `require_auth = true` (default). Comparison uses `std.crypto.ct_eq`. The server refuses to start without a key unless you pass `--dev` or set `require_auth = false`.
- **REST + MCP parity:** one `models.blood` layer drives `/api/v1/items`, `/api/v1/audit`, `POST /mcp`, and `dracula mcp --stdio`.
- **Agent safety primitives:**
  - `dry_run=true` (or `X-Dracula-Dry-Run: 1`, or MCP `dry_run: true`) validates inputs and previews SQL or writes without modifying `items`.
  - `Idempotency-Key` (up to 128 bytes) caches `2xx` responses keyed by `(key, method, path, body_sha256)`. Replays return `X-Idempotency-Replayed: true`; mismatched reuse returns `409`.
  - Mutations, audit rows, and idempotency entries commit inside a single `transaction_immediate()` block.
  - Errors follow a fixed envelope (`code`, `message`, `hint`, `retryable`, `request_id`).
- **Discovery:** `GET /.well-known/agent.json` and `GET /openapi.json` (OpenAPI 3.1 with `bearerAuth`) are public.
- **Django-style filtering (`query_parser.blood`):** supports `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `contains` (with escaped SQL `LIKE` wildcards), `-field` sorting, `limit` (default `50`, capped at `200`), `offset`, and `dry_run`. Reserved SQL keywords and invalid identifiers return `400`.

## Build and run

Requires Blood `0.0.28` and Clang 16+. Dracula uses 8 verified Blood dependencies (`http`, `bsqlite`, `config`, and their transitive deps) with zero C FFI.

```sh
blood pkg lock
blood build --release -o dracula
```

Run migrations and start the server:

```sh
export DRACULA_API_KEY="dev-secret"
./dracula migrate
./dracula serve --host 127.0.0.1 --port 8000
```

CLI commands:

```text
dracula serve [--host H] [--port P] [--db PATH] [--dev]
dracula migrate [--db PATH]
dracula check [--db PATH]
dracula routes
dracula mcp --stdio [--db PATH]
dracula doctor
```

All CLI errors and unknown commands exit with status `1`.

## Quick requests

```sh
# Public discovery
curl -s http://127.0.0.1:8000/.well-known/agent.json | jq .

# Dry-run create (no row written, audit row recorded)
curl -s -X POST "http://127.0.0.1:8000/api/v1/items?dry_run=true" \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"title":"Check backups","priority":4}' | jq .

# Idempotent create
curl -s -X POST http://127.0.0.1:8000/api/v1/items \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Idempotency-Key: task-001" \
  -H "Content-Type: application/json" \
  -d '{"title":"Check backups","status":"open","priority":4}' | jq .

# Django-style filter and sort
curl -s "http://127.0.0.1:8000/api/v1/items?status__eq=open&priority__gte=3&sort=-priority&limit=10" \
  -H "Authorization: Bearer $DRACULA_API_KEY" | jq .

# MCP over HTTP
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $DRACULA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq .
```

To plug Dracula into an MCP client over stdio:

```json
{
  "command": "/path/to/dracula",
  "args": ["mcp", "--stdio", "--db", "/path/to/dracula.db"]
}
```

## Query parser port (`blood-anything`)

`ports/query_spec/query_spec.py` is the Python reference implementation. Its Blood port (`ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood`) is copied into `src/query_parser.blood` (named without `_spec` because Blood puts `*_spec.blood` files in the test batch). `tests/test_e2e.py` checks that both files share the same SHA-256 hash.

Results on Linux `x86_64`, Blood `0.0.28`, Python `3.12.16`:

- `blood-anything gate --release`: **PASS (`28/28` recorded cases matched; `verify.spec` not run)**
- `blood-anything fuzz --iterations 200 --shrink`: **`0` divergences**
- `blood-anything bench --iters 100 --samples 12`: Python p50 `8.0 µs`, Blood p50 `1.0 µs` (`8.00x` faster, `linearity_ok=true`)

## Tests and local measurements

```sh
blood check --all-errors
blood test
python3 -m pytest -q ports/query_spec/test_query_spec.py
python3 -m pytest -q tests/test_e2e.py
```

Latest run: `blood check` OK, `blood test` `3/3` passed (on `MemFs` with `bsqlite`), `ports/query_spec` `6/6` passed, `tests/test_e2e.py` `4/4` passed in `0.46s`.

Measured on the unstripped release binary on Linux `x86_64` over loopback TCP (200 keep-alive requests after 20 seeded rows):

| Metric | Result |
| --- | ---: |
| Binary size (`dracula`, unstripped) | `5.92 MiB` (`6,207,904` bytes) |
| Cold CLI startup (`dracula routes`, p50 of 10) | `3.38 ms` |
| `GET /health` keep-alive (p50 / p95) | `181.7 µs` / `288.1 µs` |
| `GET /api/v1/items?status__eq=open&priority__gte=3&sort=-priority&limit=10` (p50 / p95) | `294.2 µs` / `552.0 µs` |
| Warm server RSS (`VmRSS`) | `6.53 MiB` (`6,688 KB`) |

## Deliberate pre-alpha limits

- SQLite only (`bsqlite`). Postgres/Redis support waits until a second driver is needed.
- Single-threaded blocking HTTP/1.1 loop; `Transfer-Encoding: chunked` request bodies return `501`.
- No TLS termination, HTML admin UI, background job runner, or idempotency TTL cleanup yet.
- One starter resource (`items`) with typed SQL queries instead of a macro-generated ORM.
- `src/mcp_rpc.blood` uses `std.json.Cursor` for stateless JSON-RPC 2.0 rather than Blood's `mcp` session package.

See [docs/architecture.md](docs/architecture.md) for module layout and workflow notes.
