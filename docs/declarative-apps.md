# Declarative app fields and related admin records

Transfusion reads one model from each `apps/<app>/app.toml` file. Add fields to an existing app by passing the complete descriptor to `transfusion makemigrations <app> --fields '…'`. Run `transfusion migrate --apps-dir apps` to apply the generated SQL.

```toml
name = "library"
model = "book"
table = "books"
fields = "title:str,author_id:fk(authors|name|SET NULL)?,state:choices(draft|published),cover:file?"
```

| Descriptor | Meaning |
| --- | --- |
| `fk(authors\|name\|SET NULL)?` | Stores an integer reference to `authors.id` and displays `authors.name`. Admin and API writes check the referenced row in the current tenant. The optional delete action defaults to `RESTRICT`. It also accepts `NO ACTION`, `CASCADE`, and `SET NULL` for nullable references. |
| `choices(draft\|published)` | Stores a text value from the declared choices and renders a selection control in Admin. Use 1 to 32 distinct lowercase identifiers with up to 64 characters each. The generated DDL includes a `CHECK` constraint. |
| `file?` | Stores a generated filename in a text column. Admin supports multipart uploads when `media_dir` is configured. Leaving the upload empty on edit keeps the current file. Omit `?` to require a file on creation. |

The `?` suffix allows SQL `NULL`. Existing scalar descriptors remain supported. Checkboxes use two states. The parent table in an FK declaration must have an integer `id` and a `tenant_id` column. SQLite checks FK identity and the framework checks the tenant on its writes and label lookups. For a populated table, add new required fields in a nullable migration first and backfill them before manually rebuilding the table with the required constraint.

Multipart forms enforce a 512 KiB maximum per file and the server's request size limit. Uploaded bytes are stored in the current tenant's media directory. Authenticated admins can download files in their tenant from `/media/<filename>`. The JSON API can read filenames and update other fields, and file bytes are submitted through Admin. Replacing a file or deleting its record leaves the existing disk file available for separate retention management.

To show child rows on a parent change page, add an `inlines` entry to the **parent** manifest.

```toml
name = "authors"
model = "author"
table = "authors"
fields = "name:str"
inlines = "library.book:author_id"
```

Each comma-separated value names a registered child as `app.model:fk_column`. The child's FK must reference the parent's `id`. Admin displays the related rows and exposes separate add, edit, and delete controls according to the user's child-model permissions. Each submission handles one row and binds it to the current parent. The form ignores attempted overrides of the parent FK.
