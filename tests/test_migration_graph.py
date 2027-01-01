"""Native app SQL migration order, integrity and explicit reverse scripts."""
import sqlite3
import subprocess
from test_e2e import BIN, clean_env


def test_dependencies_checksum_and_rollback(tmp_path):
    apps = tmp_path / "apps"
    a = apps / "alpha" / "migrations"
    z = apps / "zeta" / "migrations"
    a.mkdir(parents=True)
    z.mkdir(parents=True)
    db = tmp_path / "test.db"
    p = a / "0001_initial.sql"
    p.write_text("-- depends: zeta/0001_initial.sql\nCREATE TABLE child (id INTEGER, parent_id INTEGER REFERENCES parent(id)); INSERT INTO child VALUES (1,1);")
    parent = z / "0001_initial.sql"
    parent_sql = "CREATE TABLE parent(id INTEGER PRIMARY KEY); INSERT INTO parent VALUES (1);"
    parent.write_text(parent_sql)
    (a / "0001_initial.down.sql").write_text("DROP TABLE child;")
    (z / "0001_initial.down.sql").write_text("DROP TABLE parent;")

    def cli(*args, ok=True):
        result = subprocess.run([str(BIN.resolve()), "migrate", *args, "--apps-dir", str(apps), "--db", str(db)],
                                cwd=tmp_path, env=clean_env(), capture_output=True, text=True, timeout=10)
        assert (result.returncode == 0) == ok, result.stderr
        return result

    cli()
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT app_label FROM transfusion_app_migrations ORDER BY id").fetchall() == [("zeta",), ("alpha",)]
        assert con.execute("SELECT parent_id FROM child").fetchone() == (1,)
    assert "dependent" in cli("zeta", "zero", ok=False).stderr
    parent.write_text(parent_sql + "\n-- drift")
    assert "checksum mismatch" in cli(ok=False).stderr
    parent.write_text(parent_sql)
    cli("alpha", "zero")
    cli("zeta", "zero")
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT count(*) FROM transfusion_app_migrations").fetchone() == (0,)
        assert con.execute("SELECT name FROM sqlite_master WHERE name IN ('child','parent')").fetchall() == []
    parent.write_text("-- depends: alpha/0001_initial.sql\n" + parent_sql)
    assert "cycle" in cli(ok=False).stderr
    parent.write_text(parent_sql)
    cli()
