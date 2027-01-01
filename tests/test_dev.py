"""End-to-end coverage for the development server watcher."""
from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import time

from test_e2e import BIN, clean_env, jreq


SERVER_PORT = re.compile(r"listening on http://127\.0\.0\.1:(\d+)")


def wait_for_log(proc, log_path, predicate):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        log = log_path.read_text()
        if predicate(log):
            return log
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    raise AssertionError(f"expected development server log (exit={proc.poll()}): {log}")


def test_dev_check_once_does_not_start_server(tmp_path):
    (tmp_path / "main.blood").write_text("fn main() {}")
    (tmp_path / "local.db").write_text("ignored")
    result = subprocess.run(
        [str(BIN), "dev", "--check-once", "--watch", "."],
        cwd=tmp_path, env=clean_env(), capture_output=True, text=True, check=True, timeout=10,
    )
    snapshot = json.loads(result.stdout)
    assert snapshot["file_count"] == 1
    assert snapshot["total_bytes"] == len("fn main() {}")
    assert snapshot["auto_restart"] is False
    assert not (tmp_path / "transfusion.db").exists()


def test_dev_restarts_for_edits_and_stops_the_server_on_shutdown(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    source = project / "main.blood"
    source.write_text("fn foo() {}")
    sentinel = project / "newer.blood"
    sentinel.write_text("fn bar() {}")
    future = time.time() + 3600
    os.utime(sentinel, (future, future))
    database = project / "local state.sqlite3"
    log_path = tmp_path / "dev.log"

    with log_path.open("w") as log_file:
        with subprocess.Popen(
            [str(BIN), "dev", "--port", "0", "--db", str(database), "--watch", "."],
            cwd=project, env=clean_env(), stdout=log_file, stderr=log_file, start_new_session=True,
        ) as proc:
            try:
                first = wait_for_log(proc, log_path, SERVER_PORT.search)
                first_port = int(SERVER_PORT.findall(first)[0])
                assert jreq(f"http://127.0.0.1:{first_port}", "GET", "/api/v1/items")[0] == 200
                status, _, _ = jreq(f"http://127.0.0.1:{first_port}", "POST", "/api/v1/items", {"title": "Persists"})
                assert status == 201

                # A same-size edit leaves the directory's original aggregate snapshot unchanged.
                time.sleep(0.65)
                assert len(SERVER_PORT.findall(log_path.read_text())) == 1
                source.write_text("fn baz() {}")
                restarted = wait_for_log(proc, log_path, lambda log: len(SERVER_PORT.findall(log)) >= 2)
                assert restarted.count("restarting server") == 1
                assert "shutting down gracefully" in restarted
                last_port = int(SERVER_PORT.findall(restarted)[-1])
                status, _, data = jreq(f"http://127.0.0.1:{last_port}", "GET", "/api/v1/items")
                assert status == 200
                assert [item["title"] for item in data["items"]] == ["Persists"]

                proc.send_signal(signal.SIGINT)
                assert proc.wait(timeout=10) == 0
                with socket.socket() as conn:
                    conn.settimeout(1)
                    assert conn.connect_ex(("127.0.0.1", last_port)) != 0
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
