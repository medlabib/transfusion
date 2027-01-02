# Search (`transfusion_search` and FTS5)

Transfusion ships two opt-in native search building blocks with strict bounds and tenant isolation:

1. **`libs/transfusion_search`** — pure, zero-capability exact cosine similarity library.
   - `cosine_similarity(a, b)` validates equal dimensions, finite values (`NaN`/`Inf` rejected), and positive finite norm.
   - `rank_cosine(docs, tenant_id, query, top_k)` filters by `tenant_id`, returns deterministic top-`k` hits (descending score, ascending `id`), and enforces a `4,194,304` float-cell bound (32 MiB) per call.
   - This is **exact linear scan**, not an approximate HNSW index or persistent vector database.

2. **`src/search_index.blood`** — opt-in SQLite FTS5 literal-phrase search helper.
   - `ensure_search_index(db)` creates the `transfusion_fts` virtual table (`tenant_id`, `scope`, `doc_id`, `title`, `body`, `tokenize='unicode61'`; `bsqlite` does not support the `UNINDEXED` modifier).
   - `index_search_document(...)` atomically deletes and inserts the document inside `transaction_immediate`.
   - `search_documents(...)` quotes user input as a literal FTS5 phrase (preventing FTS operator injection), binds all values with parameterized SQL, filters by `tenant_id` and `scope`, and bounds query length (512 B) and result count (100).

Run the standalone library tests with:

```sh
(cd libs/transfusion_search && blood test)
```
