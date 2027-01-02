# Django-style project structure (`models` / `urls` / `middleware`)

Transfusion organizes apps using the same separation of concerns as Django, implemented natively in Blood with zero second runtime:

| Django | Transfusion | Module / Generated file |
| --- | --- | --- |
| `models.py` | `models.blood` + `transfusion_orm` | `src/apps_loader.blood`, `src/registry.blood`, `libs/transfusion_orm/` |
| Model signals (`pre_save`, `post_save`, `pre_delete`, `post_delete`) | `ModelSignalHooks` on `ModelAdminSpec` | `src/signals.blood` |
| `urls.py` (`urlpatterns`, `include`, `reverse`, converters) | `urls.blood` (`UrlRouter`, `include_namespaced`, `<int:>`, `<slug:>`, `<str:>`, `<uuid:>`, `<path:>`, `HEAD`→`GET`, `405 Allow`) | `src/web_framework.blood` |
| `middleware.py` (`MIDDLEWARE`) | `middleware.blood` (`MiddlewareStack` running globally once per request across core, admin, API, and custom routes) | `src/middleware.blood`, `src/router_dispatch.blood` |
| `admin.py` (`ModelAdmin`) | `admin.blood` (`ModelAdminSpec`, `fieldsets`, `readonly_fields`, `inlines`, opt-in CSV/JSON exports) | `src/registry.blood`, `src/admin_routes.blood`, `src/admin_ui.blood`, `src/admin_actions.blood` |
| `migrations/` | Numbered SQL graph + `.down.sql` rollbacks + checksum verification | `src/migration_graph.blood`, `src/manage.blood` |

## Built-in declarative field types (`app.toml` / `startapp` / `makemigrations`)

- Scalar: `str`, `text`, `int`, `float`, `bool`, `slug` (unique), `email`, `url`, `uuid`, `json`
- Nullable suffix: append `?` (e.g. `note:text?`, `author_id:fk(authors|name|SET NULL)?`)
- Choices: `choices(draft|published)` (SQL `CHECK` + form select/radio)
- Foreign key: `fk(table|display_col[|RESTRICT|NO ACTION|CASCADE|SET NULL])`
- One-to-one: `o2o(table|display_col[|RESTRICT|NO ACTION|CASCADE|SET NULL])` (`UNIQUE` FK)
- File upload: `file` (tenant-scoped multipart binding + `/media/<key>` download)

## Built-in middleware (`src/middleware.blood`)

- `block_dotfiles_middleware`: returns `404` for dotfile segments (`/.env`, `/.git/*`) while preserving `/.well-known/*`
- `nosniff_after_middleware`: ensures `X-Content-Type-Options: nosniff`
- `vary_cookie_origin_after_middleware`: sets `Vary: Cookie, Origin` on non-static routes
- `host_allowed(raw_host, allowed_hosts)`: Django `ALLOWED_HOSTS` matching
- `append_slash_redirect(router, method, path)`: Django `APPEND_SLASH` lookup
- `default_django_middleware()`: bundles dotfiles guard + `nosniff` + `Vary`

Framing headers (`Content-Length`, `Transfer-Encoding`, `Connection`, `Host`, `Content-Type`, `Upgrade`, `TE`, `Trailer`) cannot be injected or overridden by middleware.
