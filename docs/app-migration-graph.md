# App migration dependencies and rollbacks

Each app stores ordered numbered SQL migrations in its `migrations/` directory, for example `apps/blog/migrations/0001_initial.sql`. Transfusion applies these in dependency order and records the filename and SHA-256 checksum in the existing v7 app migration ledger. A pending migration can declare explicit cross-app dependencies in its leading SQL comments.

```sql
-- depends: accounts/0001_initial.sql, catalog/0002_categories.sql
CREATE TABLE posts (
    id INTEGER PRIMARY KEY,
    author_id INTEGER REFERENCES authors(id)
);
```

The runner also automatically orders migrations inside each app by their four-digit number. Missing dependencies, duplicate numbers, cycles, modified or removed applied migrations, transaction-control SQL, and references to the internal migration ledgers are rejected. A pending batch is applied within one SQLite transaction.

To make a migration reversible, add a matching `.down.sql` file alongside the forward file. For example, `0001_initial.down.sql` might contain `DROP TABLE posts;`. Reverse scripts are project-authored and must preserve any data you intend to keep. Transfusion does not infer destructive reversals.

```sh
transfusion migrate --apps-dir apps --db db.sqlite
transfusion migrate blog 0001 --apps-dir apps --db db.sqlite
transfusion migrate blog zero --apps-dir apps --db db.sqlite
```

A targeted migration command reverses already-applied migrations after the selected number (or all migrations in the named app with `zero`). It rejects a rollback when a remaining applied migration depends on one being reversed. An unapplied target requires a normal forward migration. The reverse batch is transactional, so missing or failing reverse scripts leave schema and ledger unchanged.

Back up the database before a rollback. The existing `serve` command automatically applies pending migrations on startup. If you need to remain at an older schema, check out the corresponding source/migration files first. Do not change a migration that remains applied. Automatic migration squashing and destructive table rebuild generation are separate work.

When `--fields` is omitted, `makemigrations` uses the existing app manifest. A no-change diff creates no new migration. If the schema diff requires a manual rebuild or constraint change, generation refuses to modify the migration, manifest or snapshot. Use an explicit reviewed SQL migration and update the model descriptor deliberately.
