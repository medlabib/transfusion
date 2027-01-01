# GraphQL (experimental)

[README](../README.md) | [Architecture](architecture.md) | [Roadmap](roadmap.md)

Transfusion's GraphQL support is written in Blood. It has no JavaScript engine, external GraphQL service, or new runtime dependency. The standalone `transfusion_graphql` library can also be used without the framework.

The HTTP API implements a subset of the [GraphQL specification](https://spec.graphql.org/September2026/) and [GraphQL over HTTP draft](https://graphql.github.io/graphql-over-http/draft/). Transfusion is pre-alpha and not for production use.

## Quickstart

Build and start Transfusion as described in the [README](../README.md#build-and-run). Create a project or item with the REST API, then query it:

```sh
curl -s http://127.0.0.1:8000/graphql \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"query":"{ projects(limit: 5) { id name } items { title status } }"}'
```

The response contains only the requested fields. Include `__typename` wherever you select object fields to get the schema type name (for example, `Project` or `Item`). The root type is `Query`. For example, with a single project:

```json
{"data":{"projects":[{"id":1,"name":"Castle"}],"items":[]}}
```

Query individual records and use aliases to distinguish results:

```graphql
query Catalog {
  first: project(id: 1) { id name slug }
  second: project(id: 2) { name }
  tasks: items(limit: 10, offset: 0) { id title project_id }
}
```

Send that document as the string property `query` of a JSON request. If the document has multiple operations, send `operationName` to choose one; it is optional for a single operation. Missing records return `null`; empty collections return `[]`.

For reusable queries, send typed integer variables separately:

```sh
curl -s http://127.0.0.1:8000/graphql \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"query":"query Find($id: Int!, $n: Int = 5) { project(id: $id) { name } items(limit: $n) { title } }","operationName":"Find","variables":{"id":1}}'
```

Named fragments may occur before or after the query; inline fragments can use a concrete object type:

```graphql
fragment ProjectFields on Project {
  id
  name
}

query Catalog {
  projects { ...ProjectFields ... on Project { slug } }
}

query Tasks {
  items { title }
}
```

Send `operationName: "Catalog"` to execute only that operation. All operations are checked against the schema without executing unselected operations. Compatible repeated selections merge in first-occurrence order; conflicting aliases, arguments or concrete type conditions are rejected.

Variable declarations and standalone argument rules support the five built-in scalar types (`Int`, `Boolean`, `String`, `Float`, `ID`), their non-null forms, and typed defaults. String literals support Unicode escapes and block strings. Float inputs must be finite; Int inputs must fit a signed 32-bit integer. An ID accepts a string or integer and is returned to a resolver as text. Lists, enums and named input objects are supported, including nested lists/objects, element and outer nullability, typed defaults, and variables inside literals. JSON variables accept enum names as strings; GraphQL enum literals are unquoted names.

An omitted nullable variable leaves an argument unset, so its schema default applies. Explicit null is distinct and never activates a default. Required positions reject null. A nullable variable without a non-null default can supply a required argument only when that argument has a non-null default. The current project/item arguments remain Int; pagination uses non-null arguments with defaults to prevent explicitly null pagination from bypassing the bounds. Undeclared or unused variables, duplicate definitions and duplicate JSON keys are rejected.

Use the standard conditional directives on fields, inline fragments or named fragment spreads:

```graphql
query Catalog($showDescription: Boolean! = false) {
  projects {
    id
    name
    description @include(if: $showDescription)
    slug @skip(if: true)
  }
}
```

The `if` argument accepts a Boolean literal or a Boolean variable that is non-null or has a default. Both directives can be applied to one selection; all conditions must pass. Merged selections execute if any occurrence is included, and skipped occurrences do not contribute projected subfields. Skipped fields still count toward budgets and must be valid in the schema. A skipped root field does not call its resolver.

The item collection also accepts a typed filter:

```graphql
query Tasks($filter: ItemFilter) {
  items(filter: $filter, limit: 10) {
    id
    title
    status
  }
}
```

Example JSON variables:

```json
{"filter":{"status":"OPEN","priority":3,"project_id":1}}
```

The allowed statuses are `OPEN`, `IN_PROGRESS` and `DONE` (the output status remains the existing string). Priority is bounded to 1–5; project IDs are positive Ints. Omitted or explicitly null filter members do not constrain the collection. All supplied non-null members are combined with AND and passed through the existing parameterized model query path.

Export the schema as SDL without starting the server or configuring credentials:

```sh
./transfusion schema graphql > schema.graphql
```

The SDL is rendered from the same field and argument rules used to validate queries, including declared argument defaults. Or fetch it over authenticated HTTP:

```sh
curl -s http://127.0.0.1:8000/graphql/schema \
  -H "Authorization: Bearer $TRANSFUSION_API_KEY"
```

## Standalone library

Add the following to the `deps` array in your Blood package, adapting the path to your checkout:

```blood
Dep { name: "transfusion_graphql", source: .Path { path: "libs/transfusion_graphql" }, caps: [] }
```

The public API is in [graphql.blood](../libs/transfusion_graphql/src/graphql.blood).

- `parse(document)` parses one query to a flat `Query` of fields and parent IDs. `parse_with_variables(document, inputs)` binds a vector of `VariableInput` values. `parse_operation(document, operation_name, inputs)` selects from a multi-operation document and expands fragments. `parse_request(json)` parses the HTTP JSON envelope and binds scalar variables. Native `VariableInput` retains its integer/Boolean API; supply other types using its `scalar` member, a `ScalarValue` with a `kind` and the relevant `text`, `number`, `integer`, or `children` member. `ScalarValue` is also the list input type: use `kind: "List"` and a vector of values in `children`.
- `schema_sdl(rules, root_type, custom_scalars)` generates SDL from declared `output_type` and argument default values, rejecting inconsistent declarations. For named inputs, use `schema_sdl_with_inputs(..., inputs)`.
- `validate(query, rules, root_type)` checks explicitly declared fields, scalar/object selection shape, allowed arguments and bounds. An empty `child_type` marks a scalar field.
- `argument(field, name)` obtains a present Int argument. `argument_value(field, rule)` validates/coerces it against a typed `ArgumentRule` and applies its default when omitted; it returns `.None` for omission and `.Some(ScalarValue { kind: "Null" })` for explicit null. For a list argument use `scalar_type: "[ID!]"` and set `required: true` for the outer non-null marker. The type of each element and nested list is validated. A single non-list literal or JSON variable input can be wrapped into a list; a variable declared as a scalar cannot be used in a list-typed position.
- `project(query, field_id, resolver_json)` projects trusted resolver JSON to only selected fields, respecting aliases and conditional directives. Check `Field.included` before invoking a custom resolver. A field ID is its zero-based index plus one; zero is the root.
- `validated_types(query, rules, root_type)` returns validated type information; `project_with_types(query, field_id, resolver_json, types)` additionally handles `__typename` without trusting the resolver JSON.
- `validate_with_schema`, `validated_types_with_schema`, `schema_sdl_with_schema`, `project_with_schema`, and `introspect_with_schema` add `custom_scalars`, `InputSchema`, and `AbstractSchema` (`InterfaceRule` and `UnionRule`). Existing functions remain unchanged and pass an empty `AbstractSchema {}`.
- `error_json(message)` builds a GraphQL-style error response.

For example, a standalone resolver that accepts a required String argument with an optional Boolean variable:

```blood
let name_rule = transfusion_graphql.ArgumentRule {
    name: "name", scalar_type: "String", required: true,
}
let rules: Vec<transfusion_graphql.FieldRule> = [
    transfusion_graphql.FieldRule {
        parent_type: "Query", name: "greet", output_type: "String",
        arguments: [name_rule.clone()],
    },
]
let .Ok(q) = transfusion_graphql.parse_with_variables(
    "query Greeting($$name: String!, $$show: Boolean = true) { greet(name: $$name) @include(if: $$show) }",
    [transfusion_graphql.VariableInput {
        name: "name", scalar: .Some(transfusion_graphql.ScalarValue {
            kind: "String", text: "Ada",
        }),
    }],
) else { return }
if transfusion_graphql.validate(q, rules, "Query") is .Some(_) { return }
if q.fields[0].included {
    let .Ok(.Some(name)) = transfusion_graphql.argument_value(q.fields[0], name_rule) else { return }
    // The native resolver can now use name.text.
}
```

Use `InputSchema` to declare named `EnumRule` and `InputObjectRule` definitions. An enum input uses `ScalarValue { kind: "Enum", text: "OPEN" }`; an object uses `kind: "Object"` with `children` whose `member` names identify fields. The same `InputSchema` is used by `parse_operation_with_inputs`, `parse_request_with_inputs`, `validate_with_inputs`, `validated_types_with_inputs`, `argument_value_with_inputs` and `schema_sdl_with_inputs`. `validate_input_schema` rejects invalid declarations, unknown member types, ambiguous or recursive defaults, and unbroken required singular input cycles.

Use `AbstractSchema` with `InterfaceRule` and `UnionRule` to declare interfaces and unions. Interface implementors must define every interface field with a covariant return type and matching required arguments; extra arguments on an implementing object must be optional or have a non-null default. SDL generation emits `interface`, `union`, and `type ... implements ...` declarations. For concrete parents, `project_with_schema` ignores `__typename` in resolver JSON. For abstract parents, it reads `__typename`, checks exact membership in `possible_types`, and emits only fields whose active fragment paths match that concrete type.

For a complete native example, see [the application's ItemFilter schema and resolver](../src/graphql_api.blood) and [standalone input tests](../libs/transfusion_graphql/src/graphql_tests.blood).

Always validate the parsed query against the application's declared schema before resolving it. The library does not decide which records or fields an authenticated caller is authorized to access.

## Limits

The framework exposes the project and item read methods with the same access policy as their REST counterparts. It reuses existing bearer/JWT/session auth, session CSRF checks, configured CORS, parameterized model queries and request metrics. Both endpoints require auth outside explicit dev mode. Responses cannot be cached by intermediaries (`Cache-Control: no-store`).

| Limit | Value |
| --- | --- |
| JSON request | 32 KiB |
| Query | 8 KiB |
| Selection depth / expanded fields | 6 / 64 |
| Operations / fragments | 8 / 16 |
| Raw document nodes / expansion steps per operation | 256 / 256 |
| Arguments per field / variables per operation | 8 / 16 |
| Decoded input string / numeric token | 4 KiB / 128 bytes |
| Input nesting / list items or object members / nodes per value | 8 / 64 / 256 |
| Named input types / enum values per type | 64 / 128 |
| Abstract types / members per abstract type | 32 / 64 |
| Bound input nodes per operation | 4,096 |
| Root fields per HTTP request | 4 |
| List size / offset | 1–20 (default 20) / 0–10,000 (default 0) |
| `auditEvents` limit | 1–200 (default 20) |
| Batched IDs per SQL `IN` clause / rows per batch / SQL slots per request | 64 / 400 / 12 |
| Resolver projection and introspection | 4,096 nodes and 1 MiB (shared across root fields for project/item queries and mutations; per root for introspection/`auditEvents`/`delete*`) |

The accepted format supports anonymous or named queries and mutations (opt-in via `parse_operation_with_mode` and `parse_request_with_mode` in the library; enabled on `POST /graphql`), multiple named operations, named and inline fragments over concrete, interface, and union types, recursive GraphQL §5.3.2 selection merging, aliases, comments, nested selections, all five built-in scalar argument and variable types, lists, enums, input objects, null and defaults, and conditional directives. The HTTP schema exposes:

- Queries: `projects`, `items`, `project`, `item`, paginated `projectsPage` / `itemsPage` (`total`, `limit`, `offset`, `has_more`), and privileged `auditEvents(limit: Int! = 20)`.
- Relationships: `Project.items(limit, offset, filter)` and `Item.project`, loaded in batches with parameterized `WHERE ... IN (...)` queries, capped at 400 rows per batch and 12 SQL slots per request.
- Mutations: `createProject`, `updateProject`, `createItem`, `updateItem`, and privileged `deleteProject`, `deleteItem`. Multi-mutation requests preflight idempotency keys and input objects before any write, then commit per field via `run_resource_tx_for_tenant` with an audit row (`graphql.<field>`), so a DB-level failure on a later field does not roll back earlier committed mutations. Each mutation charges 1 SQL slot for idempotency lookup (when keyed) plus 1 slot for its transaction against the 12-slot request limit. Idempotency keys are isolated by tenant, actor, and protocol; explicit empty or whitespace-only keys return HTTP 400, matching retries replay, conflicts return HTTP 409, and successful writes clear the REST query cache.

API keys can use `/graphql` with the scopes below. The key's tenant controls project and item reads, pagination totals, relationship batches, and writes. A lookup by ID in another tenant returns the same result as a missing ID.

| Selection | Required scope | Role or tenant requirement |
| --- | --- | --- |
| Project and item queries, pagination, and schema introspection | `read` | Any authenticated role |
| `Project.items` and `Item.project`, including in mutation results | `read` | Any authenticated role |
| `createProject`, `updateProject`, `createItem`, `updateItem` | `write` | Any authenticated role |
| `deleteProject`, `deleteItem` | `delete` | `admin` or `agent` |
| `auditEvents` | `admin` | `admin` or `agent` in the `default` tenant |

Mutation result scalars are available with the scope that authorized the mutation. The server checks roles and scopes on all included fields of the selected operation before executing any resolver, including fields selected through fragments or aliases. Fields skipped by `@skip` or `@include` and fields in unselected operations do not require permissions. Unused or undefined fragments, fragment cycles, duplicate arguments, and conflicting response keys are rejected. The custom `Long` scalar represents database 64-bit integers, so clients should handle integer precision appropriately.

Root queries support `__schema` and `__type(name: String!)` introspection via `introspect_with_schema_roots` (or `introspect_with_all_roots` when subscriptions are enabled). Introspection exposes `queryType: Query`, `mutationType: Mutation`, optional `subscriptionType`, referenced built-in scalars, custom scalars, enums, input objects, concrete object types, the eight `__*` meta-types, and `@include` / `@skip`. It accepts `includeDeprecated` on `fields`, `inputFields`, `enumValues`, and `args` (none are deprecated). The `MAX_DEPTH = 6` cap stays enforced, so deeper queries such as GraphiQL's 7-level `ofType` introspection query are rejected with HTTP 400.

In the standalone `transfusion_graphql` library, `parse_request_with_options` adds strict SHA-256 `persistedQuery` allowlist lookups (version `1`, exact key checking, no duplicate keys), and `parse_operation_with_modes` / `validated_types_with_all_roots` / `schema_sdl_with_all_roots` add opt-in single-root `subscription` support (rejecting `__typename`, `__schema`, and `__type` at the subscription root). Live HTTP subscription streaming is not wired yet.

Invalid request documents return HTTP 400 with `errors`; forbidden fields return 403; slug and idempotency conflicts return 409; unsupported HTTP methods and media types return 405 and 415. Successful operations return 200. GraphQL responses use `application/graphql-response+json`; existing HTTP auth and CSRF errors use the framework's normal error envelope.

Custom input scalars, custom directives, `@deprecated`/`@specifiedBy`/`@oneOf` directive metadata, live subscription streaming, and full GraphQL content negotiation are not implemented. See the [roadmap](roadmap.md) for what comes next.

The native HTTP result is regression-tested against an independent graphql-core reference executor for the supported subset, relationships, pagination, and introspection, using the generated SDL. This is a test dependency only, not part of the Blood runtime.
