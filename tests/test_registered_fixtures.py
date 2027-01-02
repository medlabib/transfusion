"""End-to-end tests for registered custom app fixtures (dumpdata --apps / loaddata --apps)."""
import json
import os
import sqlite3
import subprocess

from test_e2e import API_KEY, BIN, clean_env


def test_registered_app_fixtures_roundtrip_and_idempotency(tmp_path):
    apps = tmp_path / "apps"
    db1 = tmp_path / "src.db"
    db2 = tmp_path / "dst.db"
    env = clean_env(TRANSFUSION_API_KEY=API_KEY)

    def cli(*args):
        return subprocess.run([str(BIN.resolve()), *args], check=True, env=env, capture_output=True, text=True)

    def cli_fail(*args):
        return subprocess.run([str(BIN.resolve()), *args], check=False, env=env, capture_output=True, text=True)

    cli("startapp", "note", "--fields", "title:str,slug:slug,count:int,done:bool", "--out", str(tmp_path))
    cli("migrate", "--db", str(db1), "--apps-dir", str(apps))
    cli("migrate", "--db", str(db2), "--apps-dir", str(apps))

    with sqlite3.connect(db1) as conn:
        conn.execute(
            "INSERT INTO notes (title, slug, count, done, tenant_id, created_at, updated_at) VALUES (?, ?, ?, ?, 'default', 1, 1)",
            ("Alpha Note", "alpha-note", 7, 1),
        )
        conn.execute(
            "INSERT INTO notes (title, slug, count, done, tenant_id, created_at, updated_at) VALUES (?, ?, ?, ?, 'other', 1, 1)",
            ("Secret Tenant", "secret-tenant", 99, 0),
        )

    dumped = cli("dumpdata", "--apps", "--db", str(db1), "--apps-dir", str(apps)).stdout
    payload = json.loads(dumped)
    assert payload["format"] == "transfusion_app_fixtures_v1"
    assert len(payload["records"]) == 1
    rec = payload["records"][0]
    assert rec["app"] == "note" and rec["model"] == "note"
    assert rec["data"]["title"] == "Alpha Note"
    assert rec["data"]["count"] == 7
    assert rec["data"]["done"] is True
    assert "Secret Tenant" not in dumped
    assert "password_hash" not in dumped

    fixture_path = tmp_path / "notes.json"
    fixture_path.write_text(dumped)

    res1 = json.loads(cli("loaddata", "--apps", "--db", str(db2), "--apps-dir", str(apps), "--file", str(fixture_path)).stdout)
    assert res1["inserted"] == 1 and res1["skipped"] == 0

    # Re-importing the same fixture skips existing rows cleanly by declared unique key.
    res2 = json.loads(cli("loaddata", "--apps", "--db", str(db2), "--apps-dir", str(apps), "--file", str(fixture_path)).stdout)
    assert res2["inserted"] == 0 and res2["skipped"] == 1

    # Symlink fixtures path must be rejected.
    sym = tmp_path / "link.json"
    os.symlink(fixture_path, sym)
    assert cli_fail("loaddata", "--apps", "--db", str(db2), "--apps-dir", str(apps), "--file", str(sym)).returncode != 0

    # Invalid typed field rolls back the entire transaction.
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({
        "format": "transfusion_app_fixtures_v1",
        "records": [
            {"app": "note", "model": "note", "data": {"title": "Should Rollback", "slug": "rollback-me", "count": 1, "done": False}},
            {"app": "note", "model": "note", "data": {"title": "Bad Type", "slug": "bad-type", "count": "oops", "done": False}},
        ],
    }))
    assert cli_fail("loaddata", "--apps", "--db", str(db2), "--apps-dir", str(apps), "--file", str(bad)).returncode != 0
    with sqlite3.connect(db2) as conn:
        rows = conn.execute("SELECT slug FROM notes").fetchall()
        assert rows == [("alpha-note",)]
