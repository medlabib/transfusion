"""End-to-end coverage for declarative choices, FKs, FileField, and inline CRUD."""
import http.cookiejar
import sqlite3
import subprocess
import urllib.parse
import urllib.request

from test_e2e import API_KEY, BIN, clean_env, jreq, req, wait_port


def test_declarative_fields_and_related_admin_rows(tmp_path):
    apps = tmp_path / "apps"
    database = tmp_path / "apps.db"
    media = tmp_path / "media"
    env = clean_env(TRANSFUSION_API_KEY=API_KEY, TRANSFUSION_RATE_LIMIT_BURST="100")

    def cli(*args):
        return subprocess.run([str(BIN.resolve()), *args], check=True, env=env, capture_output=True, text=True)

    for app in ("writer", "article"):
        cli("startapp", app, "--fields", "title:str", "--out", str(tmp_path))

    writer_manifest = apps / "writer" / "app.toml"
    writer_manifest.write_text(
        writer_manifest.read_text() + '\ninlines = "article.article:author_id"\n'
    )
    fields = "title:str,author_id:fk(writers|title|SET NULL)?,state:choices(draft|published)?,attachment:file?"
    cli("makemigrations", "article", "--fields", fields, "--out", str(tmp_path))
    cli("migrate", "--db", str(database), "--apps-dir", str(apps))
    cli("createsuperuser", "--username", "admin", "--password", "admin-pass-99", "--db", str(database), "--apps-dir", str(apps))

    with sqlite3.connect(database) as db:
        ddl = db.execute("SELECT sql FROM sqlite_master WHERE name = 'articles'").fetchone()[0]
        assert "REFERENCES writers(id) ON DELETE SET NULL" in ddl
        assert "CHECK (state IN ('draft', 'published'))" in ddl
        db.executemany(
            "INSERT INTO writers(id, title, tenant_id, created_at, updated_at) VALUES (?, ?, ?, 0, 0)",
            [(1, "Local author", "default"), (2, "Other local author", "default"), (3, "Private author", "other")],
        )

    proc = subprocess.Popen(
        [str(BIN.resolve()), "serve", "--host", "127.0.0.1", "--port", "0",
         "--db", str(database), "--apps-dir", str(apps), "--media-dir", str(media)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        base = f"http://127.0.0.1:{wait_port(proc)}"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        status, _, login = jreq(base, "POST", "/api/v1/auth/login",
                               {"username": "admin", "password": "admin-pass-99"}, opener=opener)
        assert status == 200
        csrf = login["csrf_token"]
        form = {"Content-Type": "application/x-www-form-urlencoded"}
        bearer = {"Authorization": f"Bearer {API_KEY}"}

        def post(path, fields):
            body = urllib.parse.urlencode({"csrf_token": csrf, **fields}).encode()
            return req(base, "POST", path, body, form, opener=opener)

        status, _, add = req(base, "GET", "/admin/article/article/add", opener=opener)
        assert status == 200 and 'enctype="multipart/form-data"' in add and 'type="file"' in add
        assert "Local author" in add and "Private author" not in add
        assert "draft" in add and "published" in add
        code, _, _ = post("/admin/article/article/add", {"title": "Invalid", "state": "missing"})
        assert code == 400
        code, _, _ = post("/admin/article/article/add", {"title": "Invalid", "author_id": "3"})
        assert code == 400
        code, _, _ = post("/admin/article/article/add", {"title": "Invalid", "attachment": "bogus.txt"})
        assert code == 400

        inline = "/admin/writer/writer/1/inlines/article.article"
        payload = b"test-file\x00\xff"
        fields = {"csrf_token": csrf, "title": "Inline article", "state": "draft", "author_id": "2"}
        boundary = "declarative-file-boundary"
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            for name, value in fields.items()
        ]
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="attachment"; filename="article.txt"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n'.encode()
            + payload + f"\r\n--{boundary}--\r\n".encode()
        )
        code, _, page = req(base, "POST", f"{inline}/add", b"".join(parts),
                            {"Content-Type": f"multipart/form-data; boundary={boundary}"}, opener=opener)
        assert code == 200 and "Inline article" in page
        with sqlite3.connect(database) as db:
            record_id, author_id, key = db.execute("SELECT id, author_id, attachment FROM articles").fetchone()
            assert author_id == 1

        with opener.open(f"{base}/media/{key}") as response:
            assert response.read() == payload
            assert response.headers["Content-Disposition"].startswith("attachment")
        assert req(base, "GET", f"/media/{key}")[0] == 401

        wrong_inline = "/admin/writer/writer/2/inlines/article.article"
        assert post(f"{wrong_inline}/{record_id}/change", {"title": "Wrong parent"})[0] == 404
        assert post(f"{wrong_inline}/{record_id}/delete", {})[0] == 404
        assert post(f"{inline}/{record_id}/change", {"title": "Edited article", "state": "published"})[0] == 200
        code, _, row = jreq(base, "GET", f"/api/v1/apps/article/article/{record_id}", headers=bearer)
        assert code == 200
        assert (row["title"], row["state"], row["attachment"]) == ("Edited article", "published", key)

        assert post(f"{inline}/{record_id}/delete", {})[0] == 200
        assert jreq(base, "GET", f"/api/v1/apps/article/article/{record_id}", headers=bearer)[0] == 404
    finally:
        proc.terminate()
        proc.wait(timeout=5)
