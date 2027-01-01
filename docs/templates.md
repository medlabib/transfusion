# Templates

Create a `TemplateContext` and pass it to `render_template_str` or `render_template_file`. Use `set`, `set_bool`, and `set_list` for strings, booleans, and string lists. Use `set_value` for typed values that can contain objects and lists.

```blood
let fields = Map.new<str, TemplateValue>()
fields.insert("title", .Text { value: "News & notes" })
fields.insert("published", .Bool { value: true })
fields.insert("id", .Integer { value: 42i64 })

let ctx = TemplateContext.new()
ctx.set_value("posts", .List { items: [.Object { fields: move fields }] })
```

Templates use dot lookup for object fields and zero-based list indices. Variables are HTML-escaped by default. Reserve `|safe` for trusted markup.

```html
<p>First post: {{ posts.0.title }}</p>
{% for post in posts %}
  {% if post.id == 42 %}
    <strong>{{ post.title }}</strong>
  {% elif post.published %}
    <span>{{ post.title }}</span>
  {% endif %}
{% empty %}
  <p>No posts.</p>
{% endfor %}
```

Conditions accept truth tests, `not`, and one comparison per expression (`==`, `!=`, `<`, `<=`, `>`, `>=`). Compare dotted values, quoted strings, booleans, and integer literals. A numeric string compares numerically when the other operand is an integer. `elif` selects the first matching branch.

| Tag or expression | Usage |
| --- | --- |
| `{% url 'blog:detail' id=post.id %}` | Reverses a named route from the context router. Use positional or named arguments. Route names can also come from context. |
| `{% static 'css/site.css' %}` | Generates a URL under `/static/` from a safe relative asset path. The tag also accepts a context value. |
| `{% csrf_token %}` | Writes the hidden `csrf_token` input when the render context has a token. Use it inside a POST form. |
| `{{ block.super }}` | Renders the corresponding parent block inside an overriding block. Parent markup is preserved and interpolated values are escaped. |

HTTP template views supply the mounted URL router and the authenticated session's CSRF token. Standalone renders can supply them with `ctx.set_router(router)` and `ctx.set_csrf_token(token)`.
