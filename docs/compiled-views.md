# Compiled views

Register a `.StatefulView` route with a tag and implement `RouteViews` in your compiled application. Provide the layer in your entry point and call `run_cli_with_views` to use it for HTTP and HTTPS requests. Pure, template, redirect, JSON, and generic model views also work with `run_cli_with_registry`.

```blood
pub layer BlogViews: transfusion.RouteViews needs { std.sys.Fs } {
    fn dispatch(tag: str, _req: transfusion.RouteRequest, mut db: bsqlite.Database, ctx: transfusion.RouteViewContext) -> transfusion.RouteResponse {
        if tag != "project-count" { return transfusion.RouteResponse.text(404u16, "Unknown view") }
        let count = transfusion.registry_count_rows(mut db, transfusion.workspace_projects_admin(), ctx.tenant_id)
        transfusion.RouteResponse.json(200u16, "{\"count\":${count}}")
    }
}

pub fn main() {
    provide { std.sys.Host, std.os.Libc, BlogViews } {
        let routes = transfusion.UrlRouter.new()
        routes.add("project_count", "GET", "/counts/projects", .StatefulView { tag: "project-count" }, "Count projects", "auth")
        transfusion.run_cli_with_views(transfusion.default_app_registry(), move routes, transfusion.MiddlewareStack.new())
    }
}
```

The layer declares the capabilities it needs, such as `std.sys.Fs` for database statements, `std.sys.Clock` for timestamps, and `std.sys.Random` for randomness. Its database parameter is a mutable borrow of the existing SQLite connection for one invocation. Custom SQL should use parameter bindings and apply tenant and application permission checks based on the verified identity in `RouteViewContext`.

`RouteViewContext` provides verified identity, scopes, request ID, and web settings. A verified cookie session provides `session` for reading and updating session values and `csrf_token` for rendering forms. On unsafe methods, cookie-authenticated custom requests must supply that token in `X-CSRF-Token` or a URL-encoded `csrf_token` form field. This applies to authenticated sessions visiting `public` routes as well.

## Namespaces and model views

Use `include_namespaced(prefix, name, router)` to mount a subrouter. Mounted names can be reversed with `router.reverse("blog:detail", [("id", "12")])`. Nesting mounts joins their names with `:`. `include` keeps the original names.

`add_model_view` registers JSON CRUD handlers for an existing model in the application registry. The handlers reuse the model API's tenant scoping, permissions, validation, audit records, and cache invalidation.

| Operation | Method | Pattern example | Input |
| --- | --- | --- | --- |
| `.List` | GET | `/posts` | Optional search, sort, filters, and page query parameters |
| `.Detail` | GET | `/posts/<int:id>` | Positive object ID |
| `.Create` | POST | `/posts` | JSON object with editable fields |
| `.Update` | PATCH | `/posts/<int:id>` | JSON object with changed fields |
| `.Delete` | DELETE | `/posts/<int:id>` | Positive object ID |

```blood
routes.add_model_view("detail", "/posts/<int:id>", "blog", "post", .Detail)
```

## In-process request tests

Create `TestClient {}` and pass your app to `client.request(mut app, method, target, headers, body)`. Use the application view layer in the test's `provide` block or `RouteViews.Unconfigured` when testing routes that don't use stateful views. The client uses the production HTTP parser and dispatcher, including authentication, rate limiting, middleware, and response headers. It returns the response status, headers, and raw body bytes. `response.text()` decodes UTF-8 bodies. Pass a `Cookie` header explicitly to reuse a login session in subsequent requests.
