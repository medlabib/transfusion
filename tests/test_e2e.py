"""Live TCP, CLI, stdio MCP, config precedence, and query_spec parity E2E tests for Dracula."""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = Path(os.environ.get("DRACULA_BIN", str(ROOT / "dracula")))
API_KEY = "test-dracula-secret-key"


def req(
    base: str,
    method: str,
    path: str,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(f"{base}{path}", data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        return err.code, {k.lower(): v for k, v in err.headers.items()}, json.loads(raw) if raw else {}


def raw_http(port: int, payload: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(payload)
        sock.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
        return b"".join(chunks)


def test_query_spec_port_not_drifted():
    canonical = ROOT / "ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood"
    vendored = ROOT / "src/query_parser.blood"
    assert hashlib.sha256(canonical.read_bytes()).hexdigest() == hashlib.sha256(vendored.read_bytes()).hexdigest()


def test_cli_exit_codes_and_config_precedence():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "cli.db")
        env = {k: v for k, v in os.environ.items() if not k.startswith("DRACULA_")}
        routes = subprocess.run([str(BIN), "routes"], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "/api/v1/items" in routes.stdout and "/mcp" in routes.stdout

        # Unknown command, bad flag, and missing --stdio exit non-zero.
        assert subprocess.run([str(BIN), "nope"], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "routes", "--bogus"], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "mcp", "--db", db], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0

        # check before migrate fails with non-zero exit code.
        assert subprocess.run([str(BIN), "check", "--db", db], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0

        m1 = subprocess.run([str(BIN), "migrate", "--db", db], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "migrated: 2 applied" in m1.stdout
        m2 = subprocess.run([str(BIN), "migrate", "--db", db], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "migrated: 0 applied" in m2.stdout

        chk = subprocess.run([str(BIN), "check", "--db", db], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "check: ok" in chk.stdout

        # Env vars override dracula.toml and .env.
        (Path(tmp) / "dracula.toml").write_text('host = "127.0.0.1"\nport = "9999"\ndb_path = "toml.db"\napi_key = "toml-key"\n')
        (Path(tmp) / ".env").write_text("DRACULA_PORT=7777\n")
        env2 = dict(env)
        env2["DRACULA_HOST"] = "127.0.0.1"
        env2["DRACULA_PORT"] = "4321"
        env2["DRACULA_DB_PATH"] = db
        env2["DRACULA_API_KEY"] = "env-key"
        doc = subprocess.run([str(BIN), "doctor"], cwd=tmp, env=env2, capture_output=True, text=True, check=True)
        assert "127.0.0.1:4321" in doc.stdout and db in doc.stdout and "bearer (configured)" in doc.stdout
        assert "verify.spec=not_run" in doc.stdout

        # Invalid DRACULA_PORT exits non-zero.
        bad_env = dict(env)
        bad_env["DRACULA_PORT"] = "99999"
        assert subprocess.run([str(BIN), "doctor"], cwd=tmp, env=bad_env, capture_output=True, text=True).returncode != 0

        # Fail-closed without DRACULA_API_KEY and without --dev exits non-zero.
        (Path(tmp) / "dracula.toml").unlink()
        refused = subprocess.run([str(BIN), "serve", "--port", "0", "--db", db], cwd=tmp, env=env, capture_output=True, text=True)
        assert refused.returncode != 0 and "DRACULA_API_KEY is required" in refused.stderr


def test_live_http_rest_edge_cases_and_mcp():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "live.db")
        env = dict(os.environ)
        env["DRACULA_API_KEY"] = API_KEY
        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db],
            cwd=tmp,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            line = proc.stderr.readline()
            m = re.search(r"http://127\.0\.0\.1:(\d+)", line)
            assert m, f"failed to detect bound port from: {line!r}"
            port = int(m.group(1))
            base = f"http://127.0.0.1:{port}"
            auth = {"Authorization": f"Bearer {API_KEY}"}

            # Public routes
            st, _, body = req(base, "GET", "/health")
            assert st == 200 and body["status"] == "ok"
            st, _, body = req(base, "GET", "/ready")
            assert st == 200 and body["schema_version"] == 2
            st, _, body = req(base, "GET", "/.well-known/agent.json")
            assert st == 200 and "list_items" in body["tools"]
            st, _, body = req(base, "GET", "/openapi.json")
            assert st == 200 and "bearerAuth" in body["components"]["securitySchemes"]

            # Auth gate blocks missing/invalid tokens and accepts lowercase bearer.
            st, _, body = req(base, "GET", "/api/v1/items")
            assert st == 401 and body["error"]["code"] == "unauthorized" and "hint" in body["error"]
            st, _, body = req(base, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"Authorization": "Bearer wrong"})
            assert st == 401
            st, _, body = req(base, "GET", "/api/v1/items", headers={"Authorization": f"bearer {API_KEY}"})
            assert st == 200 and body["count"] == 0

            # Dry-run variants (mixed case, percent-encoded, header, invalid rejected).
            for path, hdr in [
                ("/api/v1/items?dry_run=true", auth),
                ("/api/v1/items?dry_run=True", auth),
                ("/api/v1/items?dry_run=%74%72%75%65", auth),
                ("/api/v1/items", {**auth, "X-Dracula-Dry-Run": "1"}),
            ]:
                st, _, body = req(base, "POST", path, {"title": "Dry run task", "priority": 4}, hdr)
                assert st == 200 and body["dry_run"] is True
            st, _, body = req(base, "POST", "/api/v1/items?dry_run=maybe", {"title": "Bad"}, auth)
            assert st == 400 and body["error"]["code"] == "invalid_dry_run"
            st, _, body = req(base, "POST", "/api/v1/items", {"title": "Bad"}, {**auth, "X-Dracula-Dry-Run": "nope"})
            assert st == 400 and body["error"]["code"] == "invalid_dry_run"
            st, _, body = req(base, "GET", "/api/v1/items", headers=auth)
            assert st == 200 and body["count"] == 0

            # Idempotent create, replay, body-hash conflict, path conflict, and non-caching of 400.
            idem_hdrs = {**auth, "Idempotency-Key": "create-alpha-1"}
            st1, _, b1 = req(base, "POST", "/api/v1/items", {"title": "Alpha 100% task", "status": "open", "priority": 5, "notes": "castle"}, idem_hdrs)
            assert st1 == 201 and b1["id"] == 1
            st2, h2, b2 = req(base, "POST", "/api/v1/items", {"title": "Alpha 100% task", "status": "open", "priority": 5, "notes": "castle"}, idem_hdrs)
            assert st2 == 201 and b2 == b1 and h2.get("x-idempotency-replayed") == "true"
            st_bh, _, b_bh = req(base, "POST", "/api/v1/items", {"title": "Different body", "status": "open", "priority": 5}, idem_hdrs)
            assert st_bh == 409 and b_bh["error"]["code"] == "idempotency_conflict"
            st_cf, _, b_cf = req(base, "DELETE", "/api/v1/items/1", headers=idem_hdrs)
            assert st_cf == 409 and b_cf["error"]["code"] == "idempotency_conflict"
            bad_idem = {**auth, "Idempotency-Key": "err-key"}
            st_e1, _, _ = req(base, "POST", "/api/v1/items", {"title": ""}, bad_idem)
            assert st_e1 == 400
            st_e2, h_e2, b_e2 = req(base, "POST", "/api/v1/items", {"title": "Beta task", "status": "done", "priority": 1}, bad_idem)
            assert st_e2 == 201 and b_e2["id"] == 2 and h_e2.get("x-idempotency-replayed") is None

            # Django-style query_spec filtering, LIKE escaping, sorting, SQLi rejection, audit limit validation.
            st, _, listed = req(base, "GET", "/api/v1/items?status__eq=open&priority__gte=4&title__contains=100%25&sort=-priority&limit=10", headers=auth)
            assert st == 200 and listed["count"] == 1 and listed["items"][0]["title"] == "Alpha 100% task"
            st, _, sqli = req(base, "GET", "/api/v1/items?select=1", headers=auth)
            assert st == 400 and sqli["error"]["code"] == "invalid_query"
            st, _, bad_aud = req(base, "GET", "/api/v1/audit?limit=abc", headers=auth)
            assert st == 400

            # Patch + delete + 404
            st, _, patched = req(base, "PATCH", "/api/v1/items/1", {"status": "in_progress", "priority": 4}, {**auth, "Idempotency-Key": "patch-1"})
            assert st == 200 and patched["status"] == "in_progress" and patched["priority"] == 4
            st, hp, patched2 = req(base, "PATCH", "/api/v1/items/1", {"status": "in_progress", "priority": 4}, {**auth, "Idempotency-Key": "patch-1"})
            assert st == 200 and patched2 == patched and hp.get("x-idempotency-replayed") == "true"
            st, _, deleted = req(base, "DELETE", "/api/v1/items/2", headers=auth)
            assert st == 200 and deleted["deleted"] is True
            st, _, missing = req(base, "GET", "/api/v1/items/2", headers=auth)
            assert st == 404 and missing["error"]["code"] == "not_found"

            # Audit log contains real and dry-run mutations
            st, _, audit = req(base, "GET", "/api/v1/audit?limit=20", headers=auth)
            assert st == 200 and audit["count"] >= 5
            assert any(e["dry_run"] is True for e in audit["events"])

            # HTTP framing edge cases: chunked 501, oversized body 413, 10 KiB header accepted (not 400).
            r_chunk = raw_http(port, b"POST /api/v1/items HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + API_KEY.encode() + b"\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n0\r\n\r\n")
            assert r_chunk.startswith(b"HTTP/1.1 501")
            r_big = raw_http(port, b"POST /api/v1/items HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + API_KEY.encode() + b"\r\nContent-Length: 2000000\r\nConnection: close\r\n\r\n")
            assert r_big.startswith(b"HTTP/1.1 413")
            big_hdr = b"GET /health HTTP/1.1\r\nHost: x\r\nX-Pad: " + (b"a" * 10000) + b"\r\nConnection: close\r\n\r\n"
            assert raw_http(port, big_hdr).startswith(b"HTTP/1.1 200")
            too_big_hdr = b"GET /health HTTP/1.1\r\nHost: x\r\nX-Pad: " + (b"a" * 17000) + b"\r\nConnection: close\r\n\r\n"
            assert raw_http(port, too_big_hdr).startswith(b"HTTP/1.1 431")

            # MCP over HTTP: initialize, notification 202 w/o Content-Type, invalid dry_run, tools/call.
            st, _, init = req(base, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, auth)
            assert st == 200 and init["result"]["serverInfo"]["name"] == "dracula"
            st_n, h_n, _ = req(base, "POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, auth)
            assert st_n == 202 and "content-type" not in h_n
            st, _, bad_rpc = req(base, "POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "create_item", "arguments": {"title": "x", "dry_run": "true"}}}, auth)
            assert st == 200 and bad_rpc["error"]["code"] == -32602
            st, _, call = req(
                base,
                "POST",
                "/mcp",
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_items", "arguments": {"query": "status__eq=in_progress"}}},
                auth,
            )
            assert st == 200 and call["result"]["isError"] is False
            payload = json.loads(call["result"]["content"][0]["text"])
            assert payload["count"] == 1 and payload["items"][0]["id"] == 1
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def test_mcp_stdio_and_utf8_chunks():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "stdio.db")
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "create_item", "arguments": {"title": "From stdio 🧛", "priority": 3}}},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "dracula://openapi"}},
        ]
        raw = ("\n".join(json.dumps(m, ensure_ascii=False) for m in msgs) + "\n").encode("utf-8")
        # Pipe across a split multi-byte UTF-8 boundary to verify byte buffering.
        proc = subprocess.Popen(
            [str(BIN), "mcp", "--stdio", "--db", db],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=tmp,
        )
        assert proc.stdin is not None and proc.stdout is not None
        cut = raw.index("🧛".encode("utf-8")) + 2
        proc.stdin.write(raw[:cut])
        proc.stdin.flush()
        proc.stdin.write(raw[cut:])
        proc.stdin.close()
        out = proc.stdout.read().decode("utf-8")
        assert proc.wait(timeout=5) == 0
        lines = [json.loads(line) for line in out.strip().splitlines()]
        assert len(lines) == 3
        assert lines[0]["result"]["serverInfo"]["name"] == "dracula"
        assert lines[1]["result"]["isError"] is False and "From stdio 🧛" in lines[1]["result"]["content"][0]["text"]
        assert "bearerAuth" in lines[2]["result"]["contents"][0]["text"]
