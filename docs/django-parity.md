# Django parity and gap analysis

[README](../README.md) | [Architecture](architecture.md) | [Roadmap](roadmap.md) | [GraphQL](graphql.md)

> Pre-alpha baseline: branch `feat/django-framework` ([PR #3](https://github.com/medlabib/transfusion/pull/3)), Blood `0.0.30`, SQLite schema `v7`.

PR #3 closed the core workflow gaps between Transfusion and Django (ModelAdmin CRUD, `ModelForm`, groups and model permissions, declarative `apps/`, URL routing, middleware, auto-escaping templates, safe static serving, and CSRF-protected multipart uploads). This document tracks what already works and every gap that remains before full Django parity.

## Current native implementation status

This is still a pre-alpha framework, not a drop-in Django replacement. The sections below retain the original PR #3 baseline and remaining-gap descriptions for comparison.

| Area | Implemented since PR #3 | Still open |
| --- | --- | --- |
| Data model | Rich declarative foreign keys, `o2o` (unique FK), `m2m` join-table DDL + tenant-isolated runtime helpers (`src/m2m.blood`), `json`, `date`, `datetime`, `decimal`, nullable fields, choices, file fields, related admin CRUD; per-model lifecycle signals (`pre_save`, `post_save`, `pre_delete`, `post_delete`); dialect-aware ORM CRUD, composable `Q()`, atomic `FExpr` updates (`to_update_f_sql`), `annotate()`, dialect-aware `where_in_subquery()`/`exclude_in_subquery()`; batched zero-N+1 `registry_select_related_rows` / `registry_prefetch_related_m2m` object graphs (`src/orm_bridge.blood`); rich descriptors accepted directly in `startapp` | Typed model struct codegen, composite declarative constraints |
| Migrations | [Dependency graph, checksum validation, explicit rollback](app-migration-graph.md); fail-safe generation when a diff needs a manual migration; ORM DDL in `startapp` and `makemigrations`; `plan_sqlite_rebuild_sql`, transactional `execute_sqlite_rebuild`, opt-in `auto_rebuild_table_if_needed`, `squash_app_migrations`, and idempotent transactional `DataMigrationStep` hooks (`src/data_migrations.blood`) | Automatic CLI rebuild invocation |
| Views, URLs, and tests | [Stateful compiled views, namespaced URL reversal, generic JSON CRUD and in-process HTTP test client](compiled-views.md); `<uuid:>`, `<path:>`, deterministic ReDoS-safe `<re:pattern:key>`, custom `register_converter`, `register_core_routes` (`core:*`), generic HTML `HtmlModelView` (`List`/`Detail`/`Create`/`Update`/`Delete`), `HEAD`→`GET`, `405` + `Allow`, strict JSON PATCH null/type validation; DRF-style REST layer (`src/drf.blood`: `DrfSerializer`, `DrfPermission`, pagination, allowlisted `ordering`, `DrfRouter` + API root JSON, zero-JS browsable HTML, throttling, custom `@action` routes, nested relations); [Django `models.blood` / `urls.blood` / `middleware.blood` app layout](django-structure.md) | Full single-router dispatch replacement for hardcoded core branches |
| Middleware | Global `MiddlewareStack` pipeline running once per request across core, admin, API, and custom routes with framing-header guards; built-in dotfiles guard, `nosniff`, `Vary`, `host_allowed`, `append_slash_redirect`, spoof-resistant `resolve_client_ip` (`src/proxy.blood`) wired into `check_request_head` via `TRUSTED_PROXIES` / `trusted_proxies`; `LocaleCatalogs` + `content_language_after_middleware` (`src/locale_middleware.blood`); `StaticManifest` + `static_headers_after_middleware` (`src/static_middleware.blood`); RFC 9110 `Accept-Encoding` negotiation, safe `.br`/`.gz` sidecars & native `std.compress.gzip.compress` helper (`src/precompressed_assets.blood`); live gzip static response negotiation (`-gz` ETag, `Vary: Accept-Encoding`, skipping Range/small/incompressible/private media) in `src/asset_http.blood` | Live Brotli compression encoding (external package not in `package.lock`; `.br` sidecars supported) |
| Templates | [Nested typed context (`Text`/`Bool`/`Integer`/`Float`/`List`/`Object`), dot lookup, `elif`, `and`/`or`/`not`/`in`/`not in`, `loop.index`/`first`/`last`/`length`, `{% with %}`, `{% set %}`, `{% macro %}`/`{% call %}`, `TemplateCache` token caching, multi-level `{% extends %}` with cycle detection, URL/CSRF tags, manifest-aware `{% static %}` (`set_static_manifest`), `block.super`, filters (`strip`, `title`, `slugify`, `truncate`, `join`, `json`, custom registry), context processors](templates.md) | Full compiled AST node tree cache |
| Admin and forms | Opt-in CSV/JSON bulk exports (CWE-1236 formula neutralization, view-perm checks), `readonly_fields`, `fieldsets` (`app.toml` and `ModelAdminSpec`), `save_model_hooks` & `queryset_filters`, live `list_editable` UI + `POST /save-list`, live `date_hierarchy` drill-down bar, `raw_id_fields` helper, zero-JS HTML5 `<datalist>` FK autocomplete (`render_fk_datalist_html`), per-field `field_cleaners` (`clean_<field>`), standalone `validate_formset`, atomic multi-row `save_inline_formset` wired into change-page UI and `POST /:id/inlines/:child/formset` | Multi-column inline table styling refinements |
| Media and assets | [Tenant-specific authenticated downloads, multipart model files, generic related admin edit/delete](declarative-apps.md); ETags, single-byte ranges, live gzip negotiation on eligible public `/static/*` assets, chunked HTTP requests, hashed `collectstatic` + `StaticManifest` loader & immutable 1-year `Cache-Control` + `CORP`/`Vary`/`nosniff` (`src/static_middleware.blood`, `src/asset_http.blood`); RFC 2046 multipart boundary safety, macOS root-alias-safe symlink checks, static/media overlap rejection, RFC 9112 chunked encoder (`src/streaming.blood`); live auth-gated tenant-isolated SSE (`/api/v1/events`, outbox push + heartbeats) and RFC 6455 WebSocket (`/ws`, Origin CSRF, ping/pong, text/binary echo, close handshake, unmasked rejection) wired into both `serve_transfusion` and `serve_transfusion_tls` (`src/sse.blood`, `src/realtime_ws.blood`, `src/realtime_http.blood`, `src/http_app.blood`) | S3 SigV4 storage backends |
| Sessions, messages, i18n, and users | [Schema v8 session bags and user profiles](sessions.md); multi-level `MessageQueue` (`info`/`success`/`warning`/`error`, JSON + autoescaped HTML) wired into `redirect_with_level` and Admin layout; TOML `Translator` + `negotiate_locale` (`src/i18n.blood`) + `LocaleCatalogs` (`src/locale_middleware.blood`), UTC/offset calendar & ISO date helpers (`src/datetime.blood`), RFC 5322 email backend + `MailOutbox` (`src/mail.blood`) + live TCP/STARTTLS/ImplicitTLS `smtp_client.blood`, purpose-separated AEAD password-reset/email-verify tokens (`src/account_tokens.blood`), tenant-isolated object perms (`src/object_perms.blood`), `is_staff_role`/`is_superuser_role`, swappable `AuthUserSpec` descriptor (`src/users.blood`) | TLS 1.2 SMTP relays (Blood `tls.io` is TLS 1.3-only), MFA, pluggable OIDC/WebAuthn |
| Fixtures and search | Transactional typed default-tenant registered app fixtures (`dumpdata --apps` / `loaddata --apps`), safe user/group/permission fixtures omitting/rejecting password hashes (`src/auth_fixtures.blood`, `dumpdata --auth` / `loaddata --auth`); [pure bounded cosine search (`transfusion_search`) and verified `bsqlite` FTS5 helper](search.md) | HNSW/persistent vector DB, S3 SigV4 storage |
| Development and runtime | Auto-restarting native dev watcher (`std.sys.spawn_io`/`IoChild` in `src/dev.blood`), native TLS keepalive, configurable reactor capacity, GraphQL tenant/scope checks, MCP approval policy, fail-closed Postgres `serve`, default-tenant-isolated webhook dispatch with stale outbox lease recovery + live single-flight `WebhookSupervisor`/`IoChild` dispatch loop in `serve_transfusion` & `serve_transfusion_tls` (`src/webhook_supervisor.blood`, `src/http_app.blood`), `TRUSTED_PROXIES` wired into rate limiting, bounded linear `PgPool` adapter over `pg` v3.0 (`src/pg_pool.blood`), PostgreSQL `v8` core schema DDL + `PgPool.migrate_core` + `transfusion schema postgres` (`src/pg_schema.blood`), `manage` CLI controls (`squashmigrations`, `clearsessions`, `diffsettings`, `sendtestemail`, `showurls` with `core:*` including `core:ws` & `core:events_sse`, `dumpdata/loaddata --auth`) | Migrating the 50 `bsqlite.Database` modules onto live Postgres `serve` (requires live Postgres server for E2E verification), gRPC/Connect, profiling, WASM |

See the linked feature guides for exact APIs and limitations. Maintain the same migration directory for every command operating on a database with registered app migrations, e.g. `transfusion createsuperuser --apps-dir apps --db db.sqlite ...`. Applied migrations that disappear from disk are treated as drift, not silently skipped.

## PR #3 baseline: what already worked

| Django concept | Transfusion module | Current scope |
| --- | --- | --- |
| Core migrations with rollback | [`src/db.blood`](../src/db.blood) | Transactional SQLite `v1..v7` migrations with clean `v7 <-> v6`, `v6 <-> v5`, and `v3 -> v2` rollbacks. |
| ORM query builder and DDL | [`libs/transfusion_orm/src/orm.blood`](../libs/transfusion_orm/src/orm.blood), [`src/orm.blood`](../src/orm.blood) | Dialect-aware (`Sqlite`, `Postgres`) DDL, `diff_models`, fluent `Query` (joins, `GROUP BY`, `HAVING`, aggregates, `IN`, `BETWEEN`, `OR`, `NOT`, escaped `LIKE`, `for_tenant`), upserts, batch inserts, un-scoped mutation guards, and batched `IN (...)` loader. |
| Validation and schema layer | [`libs/transfusion_schema/src/schema.blood`](../libs/transfusion_schema/src/schema.blood), [`src/forms.blood`](../src/forms.blood) | Pydantic-style validation and `ModelForm` bridging `transfusion_orm` + `transfusion_schema`, preserving submitted values and per-field errors with `aria-invalid` and `aria-describedby`. |
| ModelRegistry and Admin UI | [`src/registry.blood`](../src/registry.blood), [`src/admin_routes.blood`](../src/admin_routes.blood), [`src/admin_ui.blood`](../src/admin_ui.blood) | Changelist (search, allowlisted exact filters, sorting with `aria-sort`, pagination, bulk delete, batched `IN (...)` FK labels), add/change pages, delete confirmation with FK impact, object history timeline, inline child items on projects, flash cookie banners, zero inline JS under strict CSP. |
| Users, groups, and model permissions | [`src/users.blood`](../src/users.blood), [`src/permissions.blood`](../src/permissions.blood) | Argon2id users (`19456 KiB`), DB-backed sessions, HS256 JWT revocation, `transfusion_groups`, group/user `<app>.<action>_<model>` permissions via `user_has_model_perm`, admin self-demotion and self-deactivation guards, webhook edit/toggle/delete with AAD re-sealing. |
| Declarative apps and CLI | [`src/apps_loader.blood`](../src/apps_loader.blood), [`src/manage.blood`](../src/manage.blood), [`src/main.blood`](../src/main.blood) | `startproject`, `startapp --fields`, `makemigrations` backed by `diff_models` and `.snapshot.spec`, `migrate_all`, `showmigrations --apps-dir`, reserved table prefix rejection, generic `/admin/:app/:model/*` and `/api/v1/apps/:app/:model/*`, and `run_cli_with_registry` for compiled Blood apps. |
| Routing, middleware, templates, static, uploads | [`src/web_framework.blood`](../src/web_framework.blood), [`src/router_dispatch.blood`](../src/router_dispatch.blood) | Composable `UrlRouter` (`include`, `match_route`, `reverse`, `<int:>`, `<slug:>`, `<str:>`), pure `MiddlewareStack` (`use_before`/`use_after`), auto-escaping template engine (`{{ var }}`, filters `safe`/`upper`/`lower`/`default`/`length`, `{% extends %}`, `{% block %}`, `{% include %}`, `{% if %}`/`{% else %}`, `{% for %}`/`{% empty %}`), safe `/static/*` resolver (no symlinks/dotfiles/traversal, 2 MiB cap), binary-safe `multipart/form-data` parsing, and opt-in CSRF-protected `/admin/upload`. |

## Original gap inventory (PR #3 baseline)

### 1. ORM and migrations

- [ ] **Typed model hydration and relation attributes**: [`libs/transfusion_orm/src/orm.blood`](../libs/transfusion_orm/src/orm.blood) generates SQL, while generic admin and API queries return `Map<str, str>` rows rather than typed Blood model structs with attribute traversal (`post.author`), reverse querysets, `select_related`, deep `prefetch_related`, or many-to-many join tables with `.add()` / `.remove()`.
- [ ] **Rich declarative field schemas**: `apps/*/app.toml` in [`src/apps_loader.blood`](../src/apps_loader.blood) only supports single-table flat fields (`str`, `text`, `int`, `float`, `bool`, `slug`, `email`, `url`, `uuid`). It cannot declare foreign keys, many-to-many, one-to-one, composite indexes or unique constraints, `choices`, `Date`, `DateTime`, `Decimal`, `JSONField`, or `FileField`.
- [ ] **Migration dependency graph**: Per-app migrations apply linear `.sql` files forward only. There is no cross-app dependency graph (`dependencies = [...]`).
- [ ] **Per-app rollbacks, squash, and SQLite rebuild plans**: Missing `migrate <app> <target>`, migration squashing, automatic SQLite table-rebuild SQL for dropped/renamed/retyped columns (those currently emit warnings from `diff_models`), and data migration hooks.
- [ ] **Query depth and model signals**: Missing nested `F()`/`Q()` expressions, subqueries, CTEs, window functions, `annotate()`, `select_for_update()`, model inheritance (abstract/proxy/multi-table), and lifecycle signals (`pre_save`, `post_save`, `pre_delete`, `post_delete`).
- [ ] **Live PostgreSQL runtime and multi-DB routing**: Runtime HTTP traffic still runs exclusively on embedded SQLite (`bsqlite`). PostgreSQL works in `transfusion probe` and SQL generation (`Dialect.Postgres`), not live `serve` requests. Connection pooling and primary/replica database routing are also missing.

### 2. Views, routing, middleware, and templates

- [ ] **Stateful custom views**: In [`src/web_framework.blood`](../src/web_framework.blood), `RouteHandlerKind.PureView` has signature `fn(RouteRequest) -> RouteResponse` with no DB handle, config, session store, or OS capabilities (`Fs`, `Clock`, `Random`), so compiled views cannot query SQLite directly through `UrlRouter`.
- [ ] **Generic views and URL table ownership**: No built-in generic view helpers (`ListView`, `DetailView`, `CreateView`, `UpdateView`, `DeleteView`), no URL namespaces (`blog:detail`), and no regex or custom path converters. `UrlRouter` currently runs as a fallback after hardcoded core routes rather than owning the full dispatch table.
- [ ] **Nested template context**: `TemplateContext` stores flat strings, booleans, and string lists rather than nested structs, maps, or object lists.
- [ ] **Missing template tags and features**: No `{% url %}`, `{% static %}`, `{% csrf_token %}`, `{% elif %}`, expression comparisons (`{% if a == b %}`), `block.super`, compiled template caching, custom tags/filters, or context processors.
- [ ] **Media serving and `FileField` binding**: `/admin/upload` saves files into `media_dir`, but there is no `/media/*` serving route or `FileField` column binding on models.
- [ ] **Streaming and HTTP asset handling**: Requests using `Transfer-Encoding: chunked` return `501`, and there is no streaming response writer. `/static/*` lacks `ETag`/`If-None-Match` and `Range` support. There is no `gzip`/`brotli` compression middleware and no `collectstatic` asset hashing.

### 3. Admin and forms

- [ ] **Generic inline formsets**: Inline creation in [`src/admin_routes.blood`](../src/admin_routes.blood) is wired specifically for `workspace.projects -> items` rather than driven generically from `InlineSpec`, and supports only adding rows rather than editing or deleting child rows together in one formset submission.
- [ ] **Custom registered bulk actions**: Bulk actions currently support only `delete_selected`, with no way to register custom model actions (including CSV/JSON export actions).
- [ ] **ModelAdmin customization options**: Missing `fieldsets`, `readonly_fields`, `list_editable`, searchable FK autocomplete or `raw_id_fields` for large tables, date hierarchy drill-down, and `save_model` / `get_queryset` hooks.
- [ ] **Formsets, file inputs, and custom cleaners**: [`src/forms.blood`](../src/forms.blood) lacks `FormSet` / `InlineFormSet`, `FileField` handling inside `ModelForm`, and per-field custom `clean_<field>()` hooks.

### 4. Auth, sessions, mail, and localization

- [ ] **Extended or swappable user model**: [`src/users.blood`](../src/users.blood) uses a fixed schema (`username`, `password_hash`, `role`, `is_active`) without `email`, `first_name`/`last_name`, `last_login`, `is_staff` vs `is_superuser`, or a swappable `AUTH_USER_MODEL`.
- [ ] **Pluggable auth backends and account flows**: No OIDC, OAuth2, LDAP, or WebAuthn/passkey backends, no password-reset email flow, no email verification, and no row/object-level permissions.
- [ ] **General session bag and multi-level messages**: Sessions store only auth identity and CSRF token, not an arbitrary per-session key-value bag (`request.session[...]`). Flash cookies hold a single string instead of queued multi-level messages (`info`, `success`, `warning`, `error`).
- [ ] **Email, i18n, and timezones**: No SMTP/email backend (`send_mail`), no translation catalogs or locale middleware, and timestamps are plain Unix integers rather than timezone-aware datetimes.

### 5. Developer experience and runtime

- [ ] **Interactive shell REPL**: No `manage.py shell` equivalent, since Blood compiles ahead of time rather than interpreting Python at runtime.
- [ ] **Auto-reloading dev server**: `transfusion dev` checks directory snapshots rather than automatically restarting the server because Blood `0.0.30` lacks non-blocking child spawn/kill in `std.sys.Process`.
- [ ] **Custom-app fixtures**: `dumpdata` and `loaddata` in [`src/manage.blood`](../src/manage.blood) handle only built-in `projects` and `items`, not declarative custom app tables, users, or groups.
- [ ] **In-process test client**: No Django-style `Client()` helper for dispatching requests in-process during unit tests; E2E tests currently spawn a local `transfusion serve` subprocess.
- [ ] **Concurrency, realtime, and proxy headers**: The server runs in a single-process, single-threaded `std.sys.Poll` reactor (`MAX_CONNS = 64`) with no ASGI/WebSocket/SSE server, no background loop inside `serve` for outbound webhook dispatch (currently invoked via `transfusion webhooks dispatch`), and no trusted `X-Forwarded-For` handling behind reverse proxies.

## Original suggested priority roadmap

### Phase A: Highest day-to-day Django impact (no Blood stdlib blockers)

1. Pass DB handle, config, session context, and capabilities into `UrlRouter` views so compiled routes can perform queries directly.
2. Extend `apps/*/app.toml` with foreign keys, `choices`, `FileField`, and generic `InlineSpec` handling (plus `/media/*` serving and inline edit/delete).
3. Upgrade the template engine with nested `TemplateContext` values, `{% url %}`, `{% static %}`, `{% csrf_token %}`, `{% elif %}`, and `{% if a == b %}` comparisons.

### Phase B: Data and admin depth

1. Add per-app rollback (`migrate <app> <target>`), cross-app migration dependencies, and SQLite table-rebuild planning in `diff_models`.
2. Extend `dumpdata`/`loaddata` to custom registered tables and users/groups.
3. Add custom registered admin bulk actions (including CSV/JSON export), `readonly_fields`, `fieldsets`, `list_editable`, multi-level flash messages, and an arbitrary per-session key-value store.
4. Build an in-process HTTP test client wrapper over `dispatch_request` for fast unit-level view tests.

### Phase C: Runtime, ecosystem, and Blood stdlib blockers

1. Wire live PostgreSQL runtime queries (`Dialect.Postgres` + pooling) into `serve` alongside SQLite.
2. Add SMTP email delivery, password reset flows, extended user profile fields, and optional OIDC/WebAuthn once Blood provides audited crypto/auth primitives.
3. Add WebSocket/SSE realtime streaming, background webhook dispatch inside `serve`, `ETag`/`Range` static serving, and compression middleware.
4. Revisit auto-restarting `transfusion dev` once Blood adds non-blocking child spawn/kill to `std.sys.Process`.
