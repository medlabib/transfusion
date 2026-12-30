# Architecture

Dracula keeps all state owned linearly by `DraculaApp` (`db: bsqlite.Database`, `cfg: DraculaConfig`, `seq: u64`). There are no global mutable singletons, no mutexes, and no C FFI bindings.

```mermaid
flowchart LR
    C["HTTP/1.1 or MCP stdio"] --> H["http_app.blood / main.blood"]
    H --> A["auth.blood (ct_eq Bearer)"]
    H --> M["mcp_rpc.blood (JSON-RPC 2.0)"]
    H --> D["models.blood (items + tx)"]
    M --> D
    D --> Q["query_parser.blood (blood-anything port)"]
    D --> S["db.blood (bsqlite + migrations + audit + idempotency)"]
```

## Module layout

| File | Responsibility |
| --- | --- |
| `src/main.blood` | CLI (`serve`, `migrate`, `check`, `routes`, `mcp --stdio`, `doctor`), flag checks, non-zero exits, byte-buffered UTF-8-safe stdio loop (1 MiB line cap). |
| `src/config.blood` | Loads defaults, `dracula.toml`, `.env`, and `DRACULA_*` env vars via `config`. Uppercase env keys override lowercase TOML keys. Rejects invalid ports. |
| `src/auth.blood` | Constant-time Bearer check (`std.crypto.ct_eq`), case-insensitive scheme matching, trimmed token comparison, fail-closed public-route allowlist. |
| `src/errors.blood` | Agent error envelope (`code`, `message`, `hint`, `retryable`, `request_id`), JSON quoting, HTTP response writers (`202` empty writer omits `Content-Type`). |
| `src/db.blood` | `bsqlite` open with random `SipKey`, WAL mode, `foreign_keys=ON`, ordered idempotent migrations, audit log inserts/reads, `body_hash`-checked idempotency store. |
| `src/query_parser.blood` | Byte-for-byte copy of `ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood`. Parses Django-style filters, sort terms, `limit`/`offset`, and `dry_run`. |
| `src/models.blood` | Parameterized `items` CRUD, `is_valid_item_field` allowlist, escaped `LIKE` wildcards, `notes` cap (16 KiB), and `run_item_tx` atomic transaction helper. |
| `src/mcp_rpc.blood` | Stateless JSON-RPC 2.0 MCP handler (`initialize`, `ping`, `tools/list`, `tools/call`, `resources/list`, `resources/read`) with strict type checks. |
| `src/manifest.blood` | Static `/.well-known/agent.json`, OpenAPI 3.1 document (`bearerAuth`), and CLI route table. |
| `src/http_app.blood` | Reuses `http.parse_head` (with explicit `ConnLimits { max_head: 16384, max_headers: 64 }`), `http.DateCache`, and `http.begin_response`. Checks auth before reading bodies, rejects chunked requests with `501`, and drains up to 8 KiB on early rejects so clients see `431`/`413`/`401` instead of TCP `RST`. |
| `src/dracula_tests.blood` | Unit and `MemFs` integration tests covering auth, IPv4 parsing, migrations, CRUD, LIKE escaping, atomic transactions, idempotency `body_hash`, audit rows, and MCP JSON-RPC. |

## Why `serve_dracula` instead of `http.serve_handler`

Blood's `http.Handler.handle` trait signature has no `needs { std.sys.Fs, std.sys.Clock }` clause, and the compiler rejects providing `std.sys.SystemFs` inside a non-entry function. Calling `http.parse_head` and `http.begin_response` from `serve_dracula` keeps `std.sys.Fs`, `std.sys.Clock`, and `std.sys.Net` explicit while holding `bsqlite.Database` directly without `Shared<Mutex<...>>`.

## How `blood-anything` was used

1. Wrote the Python reference parser (`ports/query_spec/query_spec.py`) and 6 pytest tests (`ports/query_spec/test_query_spec.py`).
2. Ran `blood-anything analyze`, `record` (28 cases), and `bridge --target native`.
3. Implemented `ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood` and passed `gate --release`, `fuzz --iterations 200 --shrink` (`0` divergences), and `bench` (`8.00x` speedup: `8.0 µs` -> `1.0 µs`).
4. Copied `port.blood` to `src/query_parser.blood` because Blood treats `*_spec.blood` files as test files and skips them during `blood build`. `tests/test_e2e.py` asserts SHA-256 equality between both files.

## How `swarm-orchestrator` organized the work

Work followed the `Plan -> Distribute -> Implement -> Review/Test -> Ship` loop from [`medlabib/swarm-orchestrator`](https://github.com/medlabib/swarm-orchestrator):

- **Plan & Distribute:** scoped pre-alpha around Blood's existing `http`, `bsqlite`, and `config` packages plus one `blood-anything` port.
- **Implement:** built `ports/query_spec/`, Dracula core modules, `dracula_tests.blood`, and `tests/test_e2e.py`.
- **Review/Test loop:** an independent read-only Reviewer/Tester subagent audited all source files, dependency lockfile, and tests. It flagged 5 high-priority bugs (uppercase `DRACULA_*` key precedence, zero exit codes on CLI failures, `dry_run` mismatch on mutations, missing socket timeouts, non-atomic audit/idempotency writes), 6 medium issues (idempotency `body_hash` and `2xx`-only caching, `ConnLimits` mismatch, unbounded buffers, split UTF-8 stdio chunks, JSON-RPC 2.0 validation, unused `mcp`/`jwt`/`log` dependencies), and low-priority hygiene items. All high and medium fixes were applied and verified; `SO_RCVTIMEO` remains a documented pre-alpha limit because `std.sys.Net` does not expose socket timeouts without FFI.
- **Ship:** removed unused deps (`13 -> 8` locked packages), verified `blood check`, `blood test`, `blood build --release`, and `pytest`, and committed locally without binaries, databases, or caches.

## Reusing this workflow with `/swarm`

For the next milestone (concurrent workers, PostgreSQL via `sql.pg`, or idempotency TTL cleanup):

```text
/swarm Add concurrent HTTP worker pool and idempotency TTL pruning in /home/antigravity/dracula:

Scope & Objectives:
1. Replace single-threaded serve_dracula loop with bounded worker pool and socket deadlines (or http.App + Shared<Mutex<...>>).
2. Add configurable TTL pruning for dracula_idempotency with automated tests in dracula_tests.blood and tests/test_e2e.py.

Roster & Workflow:
- planner (High-Reasoning Model): design concurrency, lock granularity, timeout bounds, and acceptance criteria.
- distributor (Fast Model): split work into transport, db pruning, and test tasks; verify Blood toolchain and locked deps.
- coder (Coding Model): implement changes, update tests and docs, and fix all review findings.
- reviewer (High-Reasoning Model): audit deadlocks, FD leaks, race conditions, timeout DoS, and test rigor; loop findings back to coder.
- Once verified, coder commits cleanly without binaries, *.db*, or caches.
```
