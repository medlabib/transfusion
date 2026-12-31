# Transfusion roadmap

[README](../README.md) | [Architecture](architecture.md) | [GraphQL](graphql.md)

Transfusion aims to be a complete native Blood backend toolkit for humans and agents. Keep the executable compact, the libraries independently usable with explicit capabilities, and the simplest development workflow a single command. Features should share the same model, auth, schema, error and event semantics rather than becoming overlapping frameworks.

This roadmap is a direction, not a production-readiness claim or release schedule.

## Current milestone: GraphQL foundations and developer tooling

The six-library workspace now includes `transfusion_graphql`, a bounded query parser, built-in scalar, list, enum and input object variable binding with defaults and explicit null coercion, declarative validation, generated SDL, schema-derived `__typename`, named operation selection, bounded fragments, selection merging, conditional directives and JSON result projection. The framework exposes experimental authenticated read-only GraphQL for its existing project and item models. Full GraphQL remains work in progress. The CLI also exports GraphQL SDL, OpenAPI, JSON Schema and the agent manifest offline, and a single verification script runs all build and regression gates.

## P1 progress

- [x] Bounded native parser, validation, generated SDL and type names.
- [x] Multiple named operations, concrete named/inline fragments, selection merging, and document-wide schema validation.
- [x] Conditional directives on fields and fragments, including Boolean variables and directive-aware selection merging.
- [x] All five built-in scalar types, typed argument rules, defaults, explicit null and strict Unicode handling.
- [x] Bounded nested list input coercion, nested variable references and type compatibility.
- [x] Named enum/input object schemas, recursive coercion, defaults and a typed item filter backed by existing model queries.
- [x] Introspection and abstract type support.
- [x] Expanded conformance and malformed-input gates.

## P2 progress

- [x] Opt-in mutation parsing (`parse_operation_with_mode`, `parse_request_with_mode`), per-root validation, SDL `schema { query: Query mutation: Mutation }`, and introspection `mutationType`.
- [x] Batched relationship resolution (`Project.items`, `Item.project`) with parameterized `IN` queries, `MAX_BATCH_IDS = 64`, and `MAX_GQL_SQL_QUERIES = 12`.
- [x] Paginated `projectsPage` / `itemsPage` envelopes (`total`, `limit`, `offset`, `has_more`) reusing `QuerySet.count` and `transfusion_obs.page_envelope`.
- [x] Field-level RBAC (`FieldRule.required_role`, `check_permissions`) with REST policy parity on `deleteProject`, `deleteItem`, and `auditEvents`.
- [x] Transactional mutations via `run_resource_tx` with audit logging (`graphql.<field>`), `Idempotency-Key` / `idempotencyKey` replay and 409 conflict checks, and REST query cache invalidation.

## Next phases

| Phase | Deliverable | Acceptance gate |
| --- | --- | --- |
| P1 | Complete GraphQL core: richer variables and input coercion, directives, abstract type support, introspection and SDL validation (named operations and concrete fragments implemented) | Spec fixtures and malformed-input tests; no unbounded recursion or schema bypass |
| P2 | GraphQL execution: typed resolvers, relationships and DataLoader-style batching, pagination, field-level permissions and mutations | Query count limits, REST/GraphQL policy parity, transactional mutation audit and idempotency |
| P3 | Developer experience: `transfusion new`, scaffold app/model/API, config validation, dev reload, fixtures and schema/SDK generation | Create, migrate, test and run a working new app from a clean checkout with documented commands |
| P4 | Database maturity: real PostgreSQL driver, transactions, migrations with rollback, pool and streaming queries; Redis adapter integration | CI against live PostgreSQL, Redis and SQLite; parameterized SQL and failure recovery |
| P5 | Identity and authorization: OIDC/OAuth 2.0 with PKCE, scoped API keys, passkeys/WebAuthn when supported, policy checks, tenant boundaries | Protocol and cross-tenant authorization tests; secret handling review |
| P6 | Realtime: WebSocket and SSE, cancellation, bounded queues, GraphQL subscriptions | Reconnect, authentication expiry, backpressure, limits, and slow-client tests |
| P7 | Durable events and tasks: transactional outbox, reliable queue, retries, deduplication, dead letters, scheduled work, webhooks | Restart/crash recovery, idempotency and fault injection |
| P8 | Interoperability: gRPC and Protobuf, Connect-style HTTP, AsyncAPI, generated SDKs; GraphQL persisted operations | Contract tests against independent clients; keep optional capabilities isolated |
| P9 | Storage and search: S3-compatible object store, multipart uploads, signed URLs, full-text search, optional vector retrieval | Live integration, path/key traversal and resource-cap tests |
| P10 | Operations: OpenTelemetry traces/metrics/logs, structured health checks, graceful shutdown, profiling and container examples | Trace propagation, load test, memory and latency budgets, deployment smoke tests |
| P11 | Agent-first runtime: MCP discovery and schema synchronization, resource subscriptions where supported, tool scopes, explicit approval for sensitive mutations | Tool capability and E2E auth tests; no secret exposure or unauthorized writes |
| P12 | Extensions: stable package interfaces, middleware, plugin lifecycle, WASM sandboxing where Blood supports it | Minimal-capability extension tests and compatibility policy |
| P13 | Production hardening: security review, protocol fuzzing, dependency pinning, multi-platform CI, regression benchmarks and release reproducibility | Independently reviewed security posture, published limitations and passing gates |

Only adopt protocols and infrastructure once they are usable in native Blood, or behind an explicit optional adapter. Do not silently introduce a second runtime for a core feature. Avoid custom cryptography and avoid presenting experimental adapters or prototypes as production-ready.

## Contribution rules

- Every new standalone library should have its own package manifest, public API, usage example, positive and negative tests, and explicit capability declarations.
- Every new endpoint needs authentication policy, input bounds, typed validation, documented errors and discovery metadata.
- Every mutation needs a deliberate transaction boundary, appropriate authorization, audit and idempotency.
- Keep the existing REST, Admin, MCP and RESP2 interfaces compatible unless a migration is documented.
- Preserve the byte-identical bloodanything query parser port and its verified provenance.
