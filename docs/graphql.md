# GraphQL (experimental)

[README](../README.md) | [Architecture](architecture.md) | [Roadmap](roadmap.md)

Transfusion's GraphQL support is written in Blood. It has no JavaScript engine, external GraphQL service, or new runtime dependency. The standalone `transfusion_graphql` library can also be used without the framework.

This is a read-only subset, not a conforming implementation of the [GraphQL specification](https://spec.graphql.org/September2026/) or the full [GraphQL over HTTP draft](https://graphql.github.io/graphql-over-http/draft/). Transfusion is pre-alpha and not for production use.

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

Variable declarations support `Int`, `Int!`, `Boolean`, `Boolean!` and defaults of the declared type. Field arguments in the built-in schema still use Int. An omitted nullable variable leaves the argument unset, so its schema default applies. Non-null variables must be supplied or have a default. Nullable variables without a default cannot be passed to required arguments. The subset rejects explicit null variable values, undeclared or unused variables, duplicate definitions and duplicate JSON keys.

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

- `parse(document)` parses one query to a flat `Query` of fields and parent IDs. `parse_with_variables(document, inputs)` binds a vector of `VariableInput` values. `parse_operation(document, operation_name, inputs)` selects from a multi-operation document and expands fragments. `parse_request(json)` parses the HTTP JSON envelope and binds its Int and Boolean variables. Native `VariableInput` defaults to Int; for Boolean inputs use `scalar_type: "Boolean"` and `value: 0i64` or `1i64`.
- `schema_sdl(rules, root_type, custom_scalars)` generates SDL from declared `output_type` and argument default values, rejecting inconsistent declarations.
- `validate(query, rules, root_type)` checks explicitly declared fields, scalar/object selection shape, allowed arguments and bounds. An empty `child_type` marks a scalar field.
- `argument(field, name)` obtains an integer argument.
- `project(query, field_id, resolver_json)` projects trusted resolver JSON to only selected fields, respecting aliases and conditional directives. Check `Field.included` before invoking a custom resolver. A field ID is its zero-based index plus one; zero is the root.
- `validated_types(query, rules, root_type)` returns validated type information; `project_with_types(query, field_id, resolver_json, types)` additionally handles `__typename` without trusting the resolver JSON.
- `error_json(message)` builds a GraphQL-style error response.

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
| Root fields per HTTP request | 4 |
| List size / offset | 1–20 (default 20) / 0–10,000 (default 0) |
| Resolver projection | 4,096 nodes and 1 MiB per root |

The accepted format supports anonymous or named queries, multiple named operations, concrete named and inline fragments, compatible selection merging, aliases, comments, nested selections in the library, and signed 32-bit integer literal arguments, Int and Boolean variables, and conditional directives. The built-in schema currently exposes only one level of project/item fields. Unused/undefined fragments, fragment cycles, duplicate arguments, and conflicting response keys are rejected. Interfaces and unions are not yet supported, so fragment conditions must match the concrete object type. The custom `Long` scalar represents database 64-bit integers; clients should handle integer precision appropriately.

Invalid request documents return HTTP 400 with `errors`; unsupported HTTP methods and media types return 405 and 415. Successful queries return 200. GraphQL responses use `application/graphql-response+json`; existing HTTP auth and CSRF errors use the framework's normal error envelope.

Other variable types, explicit null input coercion, custom directives, abstract types, full standard introspection (`__schema` and `__type`), mutations, subscriptions, persisted queries and full GraphQL content negotiation are not implemented. See the [roadmap](roadmap.md) for what comes next.

The native HTTP result is regression-tested against an independent graphql-core reference executor for the supported subset, using the generated SDL. This is a test dependency only, not part of the Blood runtime.
