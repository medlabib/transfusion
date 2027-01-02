"""End-to-end coverage for admin exports, readonly_fields, multipart boundary safety, JSON PATCH types, Postgres fail-closed, and overlapping asset roots."""
import http.cookiejar
import json
import sqlite3
import subprocess
import urllib.parse
import urllib.request

from test_e2e import API_KEY, BIN, clean_env, jreq, req, wait_port


def test_fail_closed_postgres_and_overlapping_roots(tmp_path):
    static = tmp_path / "static"
    media_inside = static / "uploads"
    static.mkdir()
    media_inside.mkdir()
    env = clean_env(TRANSFUSION_API_KEY=API_KEY)

    pg_res = subprocess.run(
        [str(BIN.resolve()), "serve", "--host", "127.0.0.1", "--port", "0", "--db", str(tmp_path / "db.sqlite")],
        env=clean_env(TRANSFUSION_API_KEY=API_KEY, TRANSFUSION_DATABASE_URL="postgres://user:pass@127.0.0.1:5432/app"),
        capture_output=True, text=True, timeout=10,
    )
    assert pg_res.returncode != 0
    assert "not yet implemented" in pg_res.stderr or "SQLite fallback" in pg_res.stderr

    ov_cfg = subprocess.run(
        [str(BIN.resolve()), "config", "check", "--static-dir", str(static), "--media-dir", str(media_inside)],
        env=env, capture_output=True, text=True, timeout=10,
    )
    assert ov_cfg.returncode != 0
    assert "overlap" in ov_cfg.stderr.lower()

    ov_serve = subprocess.run(
        [str(BIN.resolve()), "serve", "--host", "127.0.0.1", "--port", "0",
         "--db", str(tmp_path / "db.sqlite"), "--static-dir", str(static), "--media-dir", str(media_inside)],
        env=env, capture_output=True, text=True, timeout=10,
    )
    assert ov_serve.returncode != 0
    assert "overlap" in ov_serve.stderr.lower()


def test_admin_export_readonly_multipart_and_json_patch_types(tmp_path):
    apps = tmp_path / "apps"
    db = tmp_path / "app.db"
    media = tmp_path / "media"
    env = clean_env(TRANSFUSION_API_KEY=API_KEY, TRANSFUSION_RATE_LIMIT_BURST="100")

    def cli(*args):
        return subprocess.run([str(BIN.resolve()), *args], check=True, env=env, capture_output=True, text=True)

    cli("startapp", "ticket", "--fields", "title:str,note:text?,priority:int?,attachment:file?", "--out", str(tmp_path))
    manifest = apps / "ticket" / "app.toml"
    manifest.write_text(
        manifest.read_text() + '\nactions = "export_csv,export_json"\nreadonly_fields = "title"\nfieldsets = "Summary:title,note;Metadata:priority"\n'
    )
    cli("migrate", "--db", str(db), "--apps-dir", str(apps))
    cli("createsuperuser", "--username", "admin", "--password", "admin-pass-99", "--db", str(db), "--apps-dir", str(apps))

    proc = subprocess.Popen(
        [str(BIN.resolve()), "serve", "--host", "127.0.0.1", "--port", "0",
         "--db", str(db), "--apps-dir", str(apps), "--media-dir", str(media)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        base = f"http://127.0.0.1:{wait_port(proc)}"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        st, _, login = jreq(base, "POST", "/api/v1/auth/login", {"username": "admin", "password": "admin-pass-99"}, opener=opener)
        assert st == 200
        csrf = login["csrf_token"]
        bearer = {"Authorization": f"Bearer {API_KEY}"}
        form_hdr = {"Content-Type": "application/x-www-form-urlencoded"}

        def post_form(path, fields):
            body = urllib.parse.urlencode({"csrf_token": csrf, **fields}, doseq=True).encode()
            return req(base, "POST", path, body, form_hdr, opener=opener)

        # Create ticket via API with CSV formula payload.
        st, _, created = jreq(base, "POST", "/api/v1/apps/ticket/ticket",
                              {"title": "=cmd|'/C calc'!A0", "note": "hello, \"world\"", "priority": 5}, bearer)
        assert st == 201 and created["priority"] == 5
        tid = created["id"]

        # JSON PATCH rejects invalid types and non-nullable nulls, clears nullable fields on null.
        assert jreq(base, "PATCH", f"/api/v1/apps/ticket/ticket/{tid}", {"priority": "bad"}, bearer)[0] == 400
        assert jreq(base, "PATCH", f"/api/v1/apps/ticket/ticket/{tid}", {"title": None}, bearer)[0] == 400
        st, _, cleared = jreq(base, "PATCH", f"/api/v1/apps/ticket/ticket/{tid}", {"priority": None}, bearer)
        assert st == 200 and (cleared["priority"] is None or cleared["priority"] == "")

        # Admin change form renders configured fieldsets and readonly_fields prevents overwriting title.
        st, _, chg_html = req(base, "GET", f"/admin/ticket/ticket/{tid}/change", opener=opener)
        assert st == 200 and "<legend>Summary</legend>" in chg_html and "<legend>Metadata</legend>" in chg_html
        st, _, _ = post_form(f"/admin/ticket/ticket/{tid}/change", {"title": "TAMPERED", "note": 'updated, "quoted"'})
        assert st == 200
        st, _, after = jreq(base, "GET", f"/api/v1/apps/ticket/ticket/{tid}", headers=bearer)
        assert st == 200 and after["title"] == "=cmd|'/C calc'!A0" and after["note"] == 'updated, "quoted"'

        # Opt-in CSV export neutralizes spreadsheet formula injection.
        st, csv_hdrs, csv_body = post_form("/admin/ticket/ticket/action", {"action": "export_csv", "selected_ids": [str(tid)]})
        assert st == 200
        assert csv_hdrs.get("content-disposition", "").startswith("attachment;")
        assert "'=cmd|'/C calc'!A0" in csv_body
        assert '"updated, ""quoted"""' in csv_body

        # Opt-in JSON export returns selected row array.
        st, json_hdrs, json_body = post_form("/admin/ticket/ticket/action", {"action": "export_json", "selected_ids": [str(tid)]})
        assert st == 200
        assert json_hdrs.get("content-disposition", "").startswith("attachment;")
        exported = json.loads(json_body)
        assert len(exported) == 1 and exported[0]["note"] == 'updated, "quoted"'

        # Binary multipart upload containing boundary-like bytes inline is preserved intact.
        boundary = "MPBND"
        binary_payload = b"prefix--MPBNDmiddle\x00\xffend--MPBND"
        mp = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"csrf_token\"\r\n\r\n{csrf}\r\n".encode()
            + f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"bin.dat\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode()
            + binary_payload
            + f"\r\n--{boundary}--\r\n".encode()
        )
        st, _, mp_html = req(base, "POST", "/admin/upload", mp, {"Content-Type": f"multipart/form-data; boundary={boundary}"}, opener=opener)
        assert st == 200 and "Uploaded" in mp_html
        import hashlib, os
        tdir = os.path.join(media, "tenant-" + hashlib.sha256(b"default").hexdigest())
        files = os.listdir(tdir)
        assert len(files) == 1 and files[0].endswith("_bin.dat")
        assert open(os.path.join(tdir, files[0]), "rb").read() == binary_payload
    finally:
        proc.terminate()
        proc.wait(timeout=5)
