"""Live TCP, HTTPS/TLS, Admin UI, CSRF, RBAC, ORM, sessions, jobs, cache, rate-limit, and MCP E2E tests."""
from __future__ import annotations
import errno

import hashlib
import http.cookiejar
import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = Path(os.environ.get("TRANSFUSION_BIN", str(ROOT / "transfusion")))
API_KEY = "test-transfusion-secret-key"


def clean_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("TRANSFUSION_")}
    env.update(extra)
    return env


def req(
    base: str,
    method: str,
    path: str,
    body: dict | bytes | None = None,
    headers: dict[str, str] | None = None,
    opener: urllib.request.OpenerDirector | None = None,
    ctx: ssl.SSLContext | None = None,
) -> tuple[int, dict[str, str], str]:
    if isinstance(body, dict):
        data = json.dumps(body).encode("utf-8")
        ctype = "application/json"
    elif isinstance(body, bytes):
        data = body
        ctype = None
    else:
        data = None
        ctype = None
    hdrs = dict(headers or {})
    if ctype:
        hdrs.setdefault("Content-Type", ctype)
    r = urllib.request.Request(f"{base}{path}", data=data, headers=hdrs, method=method)
    try:
        if opener is not None:
            resp = opener.open(r, timeout=5)
        else:
            resp = urllib.request.urlopen(r, timeout=5, context=ctx)
        with resp:
            raw = resp.read().decode("utf-8")
            hdrs_out: dict[str, str] = {}
            for k, v in resp.headers.items():
                lk = k.lower()
                hdrs_out[lk] = f"{hdrs_out[lk]}\n{v}" if lk in hdrs_out else v
            return resp.status, hdrs_out, raw
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        hdrs_out = {}
        for k, v in err.headers.items():
            lk = k.lower()
            hdrs_out[lk] = f"{hdrs_out[lk]}\n{v}" if lk in hdrs_out else v
        return err.code, hdrs_out, raw


def jreq(*args, **kwargs) -> tuple[int, dict[str, str], dict]:
    st, hdrs, raw = req(*args, **kwargs)
    return st, hdrs, json.loads(raw) if raw else {}


def raw_http(port: int, payload: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(payload)
        # Oversized requests may already have been rejected and closed.
        try:
            sock.shutdown(socket.SHUT_WR)
        except OSError as err:
            if err.errno not in (errno.ENOTCONN, errno.EPIPE, errno.ECONNRESET):
                raise
        chunks = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
        return b"".join(chunks)


def wait_port(proc: subprocess.Popen, scheme: str = "http") -> int:
    assert proc.stderr is not None
    lines = []
    for _ in range(20):
        line = proc.stderr.readline()
        lines.append(line.rstrip())
        if not line:
            break
        m = re.search(rf"{scheme}://127\.0\.0\.1:(\d+)", line)
        if m:
            return int(m.group(1))
    raise AssertionError(f"failed to detect bound server port (exit={proc.poll()}, diagnostics={lines!r})")


def test_query_spec_port_not_drifted():
    canonical = ROOT / "ports/query_spec/blood/query_spec_py_parse_query_spec/port.blood"
    vendored = ROOT / "src/query_parser.blood"
    assert hashlib.sha256(canonical.read_bytes()).hexdigest() == hashlib.sha256(vendored.read_bytes()).hexdigest()


def test_cli_exit_codes_config_precedence_users_and_jobs():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "cli.db")
        env = clean_env()
        routes = subprocess.run([str(BIN), "routes"], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "/api/v1/projects" in routes.stdout and "/admin" in routes.stdout and "/mcp" in routes.stdout

        # Schema export does not load config, touch the database, or require a server.
        schema_env = clean_env(TRANSFUSION_PORT="invalid")
        exports = {}
        for fmt in ("graphql", "openapi", "json", "agent", "asyncapi", "proto"):
            result = subprocess.run([str(BIN), "schema", fmt], cwd=tmp, env=schema_env,
                                    capture_output=True, text=True, check=True)
            exports[fmt] = result.stdout
        assert "type Query" in exports["graphql"]
        openapi_doc = json.loads(exports["openapi"])
        assert "/graphql" in openapi_doc["paths"] and "/api/v1/api-keys" in openapi_doc["paths"] and "/api/v1/outbox" in openapi_doc["paths"]
        assert "Project" in json.loads(exports["json"])["schemas"]
        agent_doc = json.loads(exports["agent"])
        assert agent_doc["protocols"]["graphql"] == "/graphql" and len(agent_doc["tools"]) == 28
        assert json.loads(exports["asyncapi"])["asyncapi"] == "3.0.0"
        assert "service TransfusionService" in exports["proto"]
        assert not list(Path(tmp).iterdir())
        assert subprocess.run([str(BIN), "schema", "unknown"], cwd=tmp, env=env, capture_output=True).returncode != 0
        assert subprocess.run([str(BIN), "schema", "graphql", "--unexpected"], cwd=tmp, env=env, capture_output=True).returncode != 0

        assert subprocess.run([str(BIN), "nope"], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "routes", "--bogus"], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "mcp", "--db", db], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "check", "--db", db], cwd=tmp, env=env, capture_output=True, text=True).returncode != 0

        m1 = subprocess.run([str(BIN), "migrate", "--db", db], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "migrated: 8 core, 0 app applied" in m1.stdout
        m2 = subprocess.run([str(BIN), "migrate", "--db", db], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "migrated: 0 core, 0 app applied" in m2.stdout
        chk = subprocess.run([str(BIN), "check", "--db", db], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "check: ok" in chk.stdout

        su = subprocess.run([str(BIN), "createsuperuser", "--db", db, "--username", "vlad", "--password", "fangs-12345", "--role", "admin"], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "created user id=1" in su.stdout
        jl = subprocess.run([str(BIN), "jobs", "list", "--db", db], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "prune_idempotency" in jl.stdout and "prune_sessions" in jl.stdout

        # Precedence: process env > .env (TRANSFUSION_*) > transfusion.toml > defaults.
        (Path(tmp) / "transfusion.toml").write_text('host = "127.0.0.1"\nport = "9999"\ndb_path = "toml.db"\napi_key = "toml-key"\n')
        (Path(tmp) / ".env").write_text("TRANSFUSION_PORT=7777\n")
        doc_dotenv = subprocess.run([str(BIN), "doctor"], cwd=tmp, env=env, capture_output=True, text=True, check=True)
        assert "127.0.0.1:7777" in doc_dotenv.stdout

        env_override = clean_env(TRANSFUSION_HOST="127.0.0.1", TRANSFUSION_PORT="4321", TRANSFUSION_DB_PATH=db, TRANSFUSION_API_KEY="env-key")
        doc_env = subprocess.run([str(BIN), "doctor"], cwd=tmp, env=env_override, capture_output=True, text=True, check=True)
        assert "127.0.0.1:4321" in doc_env.stdout and db in doc_env.stdout and "ports/query_spec" in doc_env.stdout

        # Invalid boolean, port, encryption key, or short JWT secret fails fast instead of falling back silently.
        assert subprocess.run([str(BIN), "doctor"], cwd=tmp, env=clean_env(TRANSFUSION_PORT="99999"), capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "doctor"], cwd=tmp, env=clean_env(TRANSFUSION_COOKIE_SECURE="tru"), capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "doctor"], cwd=tmp, env=clean_env(TRANSFUSION_ENCRYPTION_KEY="z" * 64), capture_output=True, text=True).returncode != 0
        assert subprocess.run([str(BIN), "doctor"], cwd=tmp, env=clean_env(TRANSFUSION_JWT_SECRET="short"), capture_output=True, text=True).returncode != 0
        (Path(tmp) / "transfusion.toml").unlink()
        (Path(tmp) / ".env").unlink()
        refused = subprocess.run([str(BIN), "serve", "--port", "0", "--db", db], cwd=tmp, env=env, capture_output=True, text=True)
        assert refused.returncode != 0 and "TRANSFUSION_API_KEY is required" in refused.stderr


def test_live_http_full_batteries_admin_csrf_rbac_and_poll_concurrency():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "live.db")
        env = clean_env(TRANSFUSION_API_KEY=API_KEY)
        subprocess.run([str(BIN), "createsuperuser", "--db", db, "--username", "admin", "--password", "castle-pass-9", "--role", "admin"], cwd=tmp, env=env, check=True, capture_output=True)
        subprocess.run([str(BIN), "createsuperuser", "--db", db, "--username", "alice", "--password", "alice-pass-99", "--role", "user"], cwd=tmp, env=env, check=True, capture_output=True)
        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db],
            cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            port = wait_port(proc, "http")
            base = f"http://127.0.0.1:{port}"
            auth = {"Authorization": f"Bearer {API_KEY}"}

            # Non-blocking poll check: hold a stalled client open while another request succeeds immediately.
            stalled = socket.create_connection(("127.0.0.1", port), timeout=5)
            stalled.sendall(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1")
            try:
                st, hdrs, body = jreq(base, "GET", "/health")
                assert st == 200 and body["status"] == "ok" and hdrs.get("x-content-type-options") == "nosniff"
                assert "form-action 'self'" in hdrs.get("content-security-policy", "")
            finally:
                stalled.close()

            tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
            st, r_hdrs, body = jreq(base, "GET", "/ready", headers={"traceparent": tp})
            assert st == 200 and body["schema_version"] == 8 and "pending_jobs" in body and "pending_outbox" in body
            assert r_hdrs.get("traceparent") == tp
            st, b_hdrs, _ = jreq(base, "GET", "/ready", headers={"traceparent": "00-INVALID"})
            assert st == 200 and "traceparent" not in b_hdrs
            st, _, body = jreq(base, "GET", "/.well-known/agent.json")
            assert st == 200 and "list_projects" in body["tools"] and "request_approval" in body["tools"] and len(body["tools"]) == 28
            st, _, body = jreq(base, "GET", "/openapi.json")
            assert st == 200 and "sessionCookie" in body["components"]["securitySchemes"] and "/api/v1/approvals" in body["paths"]

            # Projects + items FK relation + query cache HIT/MISS + invalidation on write.
            st, _, proj = jreq(base, "POST", "/api/v1/projects", {"name": "Castle", "slug": "castle", "description": "HQ"}, auth)
            assert st == 201 and proj["id"] == 1
            st, h1, listed1 = jreq(base, "GET", "/api/v1/items", headers=auth)
            assert st == 200 and listed1["count"] == 0 and h1.get("x-cache") == "MISS"
            st, h2, listed2 = jreq(base, "GET", "/api/v1/items", headers=auth)
            assert st == 200 and listed2["count"] == 0 and h2.get("x-cache") == "HIT"
            # Invalid X-Transfusion-Dry-Run header returns 400.
            st_bd, _, _ = jreq(base, "GET", "/api/v1/items", headers={**auth, "X-Transfusion-Dry-Run": "maybe"})
            assert st_bd == 400

            idem = {**auth, "Idempotency-Key": "item-1"}
            st, _, item = jreq(base, "POST", "/api/v1/items", {"title": "Alpha 100% task", "priority": 5, "project_id": 1, "notes": "<script>xss()</script>"}, idem)
            assert st == 201 and item["project_id"] == 1
            st_rep, h_rep, item_rep = jreq(base, "POST", "/api/v1/items", {"title": "Alpha 100% task", "priority": 5, "project_id": 1, "notes": "<script>xss()</script>"}, idem)
            assert st_rep == 201 and item_rep == item and h_rep.get("x-idempotency-replayed") == "true"
            st_cf, _, _ = jreq(base, "POST", "/api/v1/items", {"title": "Different body", "priority": 5}, idem)
            assert st_cf == 409

            st, h3, listed3 = jreq(base, "GET", "/api/v1/items?title__contains=100%25&project_id__eq=1", headers=auth)
            assert st == 200 and listed3["count"] == 1 and h3.get("x-cache") == "MISS"
            # Query containing literal "dry_run" as a filter value stays cacheable.
            st, _, _ = jreq(base, "GET", "/api/v1/items?title__contains=dry_run", headers=auth)
            assert st == 200
            st, h_dr, _ = jreq(base, "GET", "/api/v1/items?title__contains=dry_run", headers=auth)
            assert st == 200 and h_dr.get("x-cache") == "HIT"

            # PATCH + DELETE REST flow on a throwaway item.
            st, _, tmp_it = jreq(base, "POST", "/api/v1/items", {"title": "Temp"}, auth)
            assert st == 201
            st, _, patched = jreq(base, "PATCH", f"/api/v1/items/{tmp_it['id']}", {"status": "done"}, auth)
            assert st == 200 and patched["status"] == "done"
            st, _, _ = jreq(base, "DELETE", f"/api/v1/items/{tmp_it['id']}", headers=auth)
            assert st == 200

            # Background jobs REST endpoint.
            st, _, enq = jreq(base, "POST", "/api/v1/jobs", {"name": "noop", "cron_expr": ""}, auth)
            assert st == 201 and enq["name"] == "noop"
            st, _, run = jreq(base, "POST", "/api/v1/jobs/run", {}, auth)
            assert st == 200 and run["executed"] >= 1 and run["failed"] == 0

            # Login CSRF & Content-Type checks on POST /api/v1/auth/login.
            st_lo, _, _ = jreq(base, "POST", "/api/v1/auth/login", {"username": "admin", "password": "castle-pass-9"}, {"Origin": "https://evil.example"})
            assert st_lo == 403
            st_ct, _, _ = req(base, "POST", "/api/v1/auth/login", b'{"username":"admin","password":"x"}', {"Content-Type": "text/plain"})
            assert st_ct == 415

            # JSON Session login + CSRF enforcement + cookie flags.
            cj = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            st, h_lg, login = jreq(base, "POST", "/api/v1/auth/login", {"username": "admin", "password": "castle-pass-9"}, opener=opener)
            assert st == 200 and login["user"]["role"] == "admin"
            assert "httponly" in h_lg.get("set-cookie", "").lower() and "samesite=lax" in h_lg.get("set-cookie", "").lower()
            csrf_tok = login["csrf_token"]

            st, _, me = jreq(base, "GET", "/api/v1/auth/me", opener=opener)
            assert st == 200 and me["auth_type"] == "session" and me["actor"] == "admin"
            st_no_csrf, _, body_nc = jreq(base, "POST", "/api/v1/items", {"title": "No CSRF"}, opener=opener)
            assert st_no_csrf == 403 and body_nc["error"]["code"] == "csrf_failed"
            st_bad_orig, _, _ = jreq(base, "POST", "/api/v1/items", {"title": "Evil Origin"}, {"X-CSRF-Token": csrf_tok, "Origin": "https://evil.example"}, opener=opener)
            assert st_bad_orig == 403
            st_ok_csrf, _, _ = jreq(base, "POST", "/api/v1/items", {"title": "With CSRF"}, {"X-CSRF-Token": csrf_tok}, opener=opener)
            assert st_ok_csrf == 201

            # HTML Admin UI pages render escaped content, enforce CSRF, and accept valid form POST.
            st, _, dash_html = req(base, "GET", "/admin", opener=opener)
            assert st == 200 and "Transfusion" in dash_html and "Projects" in dash_html
            st, _, items_html = req(base, "GET", "/admin/items", opener=opener)
            assert st == 200 and "&lt;script&gt;xss()&lt;/script&gt;" in items_html and "<script>xss()</script>" not in items_html
            st, _, users_html = req(base, "GET", "/admin/users", opener=opener)
            assert st == 200 and "admin" in users_html and "Deactivate" in users_html
            form_bad = urllib.parse.urlencode({"title": "Forged", "status": "open", "priority": "3"}).encode()
            st_fb, _, _ = req(base, "POST", "/admin/items", form_bad, {"Content-Type": "application/x-www-form-urlencoded"}, opener=opener)
            assert st_fb == 403
            form_ok = urllib.parse.urlencode({"title": "AdminFormItem", "status": "open", "priority": "2", "csrf_token": csrf_tok}).encode()
            st_fo, _, fo_html = req(base, "POST", "/admin/items", form_ok, {"Content-Type": "application/x-www-form-urlencoded"}, opener=opener)
            assert st_fo == 200 and "AdminFormItem" in fo_html

            # Low-privilege user RBAC: allowed items list/create, denied audit/jobs/delete/admin-users.
            cj_u = http.cookiejar.CookieJar()
            opener_u = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj_u))
            st, _, u_login = jreq(base, "POST", "/api/v1/auth/login", {"username": "alice", "password": "alice-pass-99"}, opener=opener_u)
            assert st == 200 and u_login["user"]["role"] == "user"
            u_csrf = u_login["csrf_token"]
            assert jreq(base, "GET", "/api/v1/audit", opener=opener_u)[0] == 403
            assert jreq(base, "GET", "/api/v1/jobs", opener=opener_u)[0] == 403
            assert jreq(base, "POST", "/api/v1/jobs/run", {}, {"X-CSRF-Token": u_csrf}, opener=opener_u)[0] == 403
            assert jreq(base, "DELETE", "/api/v1/items/1", headers={"X-CSRF-Token": u_csrf}, opener=opener_u)[0] == 403
            assert req(base, "GET", "/admin/users", opener=opener_u)[0] == 403
            assert req(base, "GET", "/admin/audit", opener=opener_u)[0] == 403
            assert req(base, "GET", "/admin/jobs", opener=opener_u)[0] == 403
            assert req(base, "GET", "/admin/outbox", opener=opener_u)[0] == 403
            assert req(base, "GET", "/admin/webhooks", opener=opener_u)[0] == 403
            assert req(base, "GET", "/admin/approvals", opener=opener_u)[0] == 403
            assert req(base, "GET", "/admin/api-keys", opener=opener_u)[0] == 403
            for apath in ("/admin/outbox", "/admin/webhooks", "/admin/approvals", "/admin/api-keys"):
                st_ap, _, ap_html = req(base, "GET", apath, opener=opener)
                assert st_ap == 200 and 'aria-current="page"' in ap_html and "color-scheme" in ap_html
            # Admin self-deactivation is blocked.
            tog_self = urllib.parse.urlencode({"active": "0", "csrf_token": csrf_tok}).encode()
            assert req(base, "POST", "/admin/users/1/toggle", tog_self, {"Content-Type": "application/x-www-form-urlencoded"}, opener=opener)[0] == 400
            # Admin deactivates alice via /admin/users/2/toggle -> alice's session immediately invalidated.
            tog = urllib.parse.urlencode({"active": "0", "csrf_token": csrf_tok}).encode()
            st_tg, _, _ = req(base, "POST", "/admin/users/2/toggle", tog, {"Content-Type": "application/x-www-form-urlencoded"}, opener=opener)
            assert st_tg == 200
            assert jreq(base, "GET", "/api/v1/auth/me", opener=opener_u)[0] == 401

            # Logout clears both session and CSRF cookies.
            st_out, h_out, _ = req(base, "POST", "/api/v1/auth/logout", {}, {"X-CSRF-Token": csrf_tok}, opener=opener)
            assert st_out == 200 and jreq(base, "GET", "/api/v1/auth/me", opener=opener)[0] == 401
            assert "max-age=0" in h_out.get("set-cookie", "").lower()

            # HTTP framing edge cases.
            check_chunked_requests(port)
            assert raw_http(port, b"POST /api/v1/items HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + API_KEY.encode() + b"\r\nContent-Length: 2000000\r\nConnection: close\r\n\r\n").startswith(b"HTTP/1.1 413")
            assert raw_http(port, b"GET /health HTTP/1.1\r\nHost: x\r\nX-Pad: " + (b"a" * 17000) + b"\r\nConnection: close\r\n\r\n").startswith(b"HTTP/1.1 431")

            # MCP HTTP notification -> 202 without Content-Type + 28 annotated tools, templates, and prompts.
            st_n, h_n, _ = req(base, "POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, auth)
            assert st_n == 202 and "content-type" not in h_n
            st, _, tools = jreq(base, "POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, auth)
            tool_objs = tools["result"]["tools"]
            tool_names = [t["name"] for t in tool_objs]
            assert st == 200 and len(tool_names) == 28
            assert all("annotations" in t and "readOnlyHint" in t["annotations"] for t in tool_objs)
            assert {"create_project", "get_project", "update_project", "delete_project", "request_approval", "approve_action", "describe_schema", "list_outbox", "replay_outbox", "list_webhooks", "create_webhook", "list_api_keys", "create_api_key", "revoke_api_key", "list_users", "toggle_user"}.issubset(tool_names)
            st_rt, _, rt = jreq(base, "POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "resources/templates/list"}, auth)
            assert st_rt == 200 and len(rt["result"]["resourceTemplates"]) == 2
            st_pl, _, pl = jreq(base, "POST", "/mcp", {"jsonrpc": "2.0", "id": 3, "method": "prompts/list"}, auth)
            assert st_pl == 200 and len(pl["result"]["prompts"]) == 3
            st_ds, _, ds = jreq(base, "POST", "/mcp", {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "describe_schema", "arguments": {"format": "openapi"}}}, auth)
            assert st_ds == 200 and ds["result"]["structuredContent"]["openapi"] == "3.1.0"

            # Outbox events, scoped tenant API key lifecycle, negative security gates, and revocation over live HTTP.
            st_ob, _, ob = jreq(base, "GET", "/api/v1/outbox?limit=10", headers=auth)
            assert st_ob == 200 and len(ob["events"]) >= 1
            assert jreq(base, "GET", "/api/v1/outbox?limit=+5", headers=auth)[0] == 400
            assert req(base, "POST", "/mcp", b'{"jsonrpc":"2.0","id":1,"method":"ping"}', {**auth, "Content-Type": "text/plain"})[0] == 415
            assert req(base, "POST", "/api/v1/items", b'{"title":"no-json"}', {**auth, "Content-Type": "text/plain"})[0] == 415
            assert jreq(base, "GET", "/api/v1/api-keys", headers=auth)[0] == 403
            st_ad, _, ad_login = jreq(base, "POST", "/api/v1/auth/login", {"username": "admin", "password": "castle-pass-9"}, opener=opener)
            assert st_ad == 200
            ad_csrf = ad_login["csrf_token"]
            st_ck, _, ck = jreq(base, "POST", "/api/v1/api-keys", {"name": "t-b", "role": "admin", "scopes": "admin,read,write", "tenant_id": "tenant_b", "ttl_s": 300}, {"X-CSRF-Token": ad_csrf}, opener=opener)
            assert st_ck == 201 and ck["api_key"].startswith("tf_")
            tb_hdr = {"Authorization": f"Bearer {ck['api_key']}"}
            assert jreq(base, "GET", "/api/v1/items", headers=tb_hdr)[2]["count"] == 0
            # Tenant-scoped admin key cannot escalate into cluster-global admin endpoints.
            assert jreq(base, "GET", "/api/v1/api-keys", headers=tb_hdr)[0] == 403
            assert jreq(base, "GET", "/api/v1/outbox", headers=tb_hdr)[0] == 403
            assert jreq(base, "GET", "/api/v1/audit", headers=tb_hdr)[0] == 403
            assert jreq(base, "GET", "/api/v1/jobs", headers=tb_hdr)[0] == 403
            assert jreq(base, "GET", "/api/v1/webhooks", headers=tb_hdr)[0] == 403
            assert jreq(base, "GET", "/api/v1/approvals", headers=tb_hdr)[0] == 403
            # Same project slug allowed in tenant_b (v6 per-tenant UNIQUE).
            assert jreq(base, "POST", "/api/v1/projects", {"name": "TenantB Castle", "slug": "castle"}, tb_hdr)[0] == 201
            assert jreq(base, "DELETE", f"/api/v1/api-keys/{ck['id']}", headers={"X-CSRF-Token": ad_csrf}, opener=opener)[0] == 200
            assert jreq(base, "GET", "/api/v1/items", headers=tb_hdr)[0] == 401
        finally:
            proc.terminate()
            try:
                rc = proc.wait(timeout=3)
                assert rc == 0, f"expected graceful SIGTERM exit 0, got {rc}"
            except subprocess.TimeoutExpired:
                proc.kill()


def test_rate_limit_persists_across_reconnects():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "rl.db")
        env = clean_env(TRANSFUSION_API_KEY=API_KEY, TRANSFUSION_RATE_LIMIT_RPM="1", TRANSFUSION_RATE_LIMIT_BURST="2")
        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db],
            cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            port = wait_port(proc, "http")
            statuses = []
            for _ in range(4):
                resp = raw_http(port, b"GET /api/v1/items HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer wrong\r\nConnection: close\r\n\r\n")
                statuses.append(resp.splitlines()[0].decode("ascii"))
            assert statuses[0].startswith("HTTP/1.1 401")
            assert statuses[1].startswith("HTTP/1.1 401")
            assert any(s.startswith("HTTP/1.1 429") for s in statuses[2:]), statuses
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def check_chunked_requests(port, ctx=None):
    # A chunk boundary can cut through any byte in the JSON document.
    head = (b"POST /api/v1/items HTTP/1.1\r\nHost: localhost\r\n"
            b"Authorization: Bearer " + API_KEY.encode() +
            b"\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n")
    body = b'{"title":"Streamed"}'
    chunks = b"".join(b"1\r\n" + bytes([c]) + b"\r\n" for c in body) + b"0\r\n\r\n"

    def connect():
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        return ctx.wrap_socket(sock, server_hostname="localhost") if ctx else sock

    with connect() as conn:
        conn.sendall(head + b"\r\n" + chunks[:6])
        conn.sendall(chunks[6:])
        resp = http.client.HTTPResponse(conn)
        resp.begin()
        assert resp.status == 201 and json.loads(resp.read())["title"] == "Streamed"
        assert not resp.will_close
        conn.sendall(b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        resp = http.client.HTTPResponse(conn)
        resp.begin()
        assert resp.status == 200 and json.loads(resp.read())["status"] == "ok"

    for trailer, status in (
        (b"\r\nzz\r\n", 400),
        (b"\r\n100001\r\n", 413),
        (b"\r\n0\r\nAuthorization: bad\r\n\r\n", 400),
        (b"Content-Length: 0\r\n\r\n0\r\n\r\n", 400),
    ):
        with connect() as conn:
            conn.sendall(head + b"Connection: close\r\n" + trailer)
            resp = http.client.HTTPResponse(conn)
            resp.begin()
            assert resp.status == status, (trailer, resp.status, resp.read())
            assert resp.will_close

    with connect() as conn:
        conn.sendall(head + b"\r\n" + chunks +
                     b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        data = bytearray()
        while part := conn.recv(8192):
            data.extend(part)
        assert data.count(b"HTTP/1.1 ") == 2 and b"HTTP/1.1 201" in data and b"HTTP/1.1 200" in data


def test_opt_in_tls_https():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        cert = str(Path(tmp) / "cert.pem")
        key = str(Path(tmp) / "key.pem")
        # Use a self-contained certificate profile and a PKCS#8 key on both
        # platforms, independent of the runner's default OpenSSL configuration.
        profile = Path(tmp) / "openssl.cnf"
        profile.write_text("""[req]
distinguished_name=dn
prompt=no
x509_extensions=server
[dn]
CN=localhost
[server]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=DNS:localhost,IP:127.0.0.1
""")
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:prime256v1", "-out", key], check=True, capture_output=True)
        subprocess.run(["openssl", "req", "-x509", "-new", "-sha256", "-key", key,
                        "-out", cert, "-days", "1", "-config", str(profile)], check=True, capture_output=True)
        db = str(Path(tmp) / "tls.db")
        env = clean_env(TRANSFUSION_API_KEY=API_KEY)
        subprocess.run([str(BIN), "createsuperuser", "--db", db, "--username", "admin", "--password", "tls-pass-123", "--role", "admin"], cwd=tmp, env=env, check=True, capture_output=True)
        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db, "--tls-cert", cert, "--tls-key", key],
            cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            port = wait_port(proc, "https")
            ctx = ssl._create_unverified_context()
            base = f"https://127.0.0.1:{port}"
            st, _, body = jreq(base, "GET", "/health", ctx=ctx)
            assert st == 200 and body["status"] == "ok"

            # Verify __Host- and Secure cookie flags on TLS login.
            st, hdrs, login = jreq(base, "POST", "/api/v1/auth/login", {"username": "admin", "password": "tls-pass-123"}, ctx=ctx)
            assert st == 200 and login["csrf_token"]
            sc = hdrs.get("set-cookie", "")
            assert "__Host-transfusion_session=" in sc and "; Secure" in sc

            # Verify POST body and oversized Content-Length rejection over TLS.
            auth = {"Authorization": f"Bearer {API_KEY}"}
            st, _, created = jreq(base, "POST", "/api/v1/items", {"title": "Over TLS"}, auth, ctx=ctx)
            assert st == 201 and created["title"] == "Over TLS"
            check_chunked_requests(port, ctx)
            with socket.create_connection(("127.0.0.1", port), timeout=5) as raw_sock:
                with ctx.wrap_socket(raw_sock, server_hostname="localhost") as tls_sock:
                    tls_sock.sendall(
                        b"POST /api/v1/items HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer "
                        + API_KEY.encode()
                        + b"\r\nContent-Length: 2000000\r\nConnection: close\r\n\r\n"
                    )
                    data = b""
                    while True:
                        chunk = tls_sock.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    assert data.startswith(b"HTTP/1.1 413"), data[:80]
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
            {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "transfusion://openapi"}},
        ]
        raw = ("\n".join(json.dumps(m, ensure_ascii=False) for m in msgs) + "\n").encode("utf-8")
        proc = subprocess.Popen([str(BIN), "mcp", "--stdio", "--db", db], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=tmp, env=clean_env())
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
        assert lines[1]["result"]["isError"] is False and "From stdio 🧛" in lines[1]["result"]["content"][0]["text"]
        assert "sessionCookie" in lines[2]["result"]["contents"][0]["text"]


def _b64url(data: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _resp_encode(*args: str) -> bytes:
    out = f"*{len(args)}\r\n".encode("utf-8")
    for a in args:
        b = a.encode("utf-8")
        out += f"${len(b)}\r\n".encode("utf-8") + b + b"\r\n"
    return out


def _resp_read_line(sock: socket.socket, buf: bytearray) -> bytes:
    while True:
        idx = buf.find(b"\r\n")
        if idx != -1:
            line = bytes(buf[:idx])
            del buf[: idx + 2]
            return line
        chunk = sock.recv(4096)
        if not chunk:
            raise EOFError("unexpected EOF from RESP2 server")
        buf.extend(chunk)


def _resp_read_exact(sock: socket.socket, buf: bytearray, n: int) -> bytes:
    while len(buf) < n:
        chunk = sock.recv(4096)
        if not chunk:
            raise EOFError("unexpected EOF from RESP2 server")
        buf.extend(chunk)
    data = bytes(buf[:n])
    del buf[:n]
    return data


def _resp_read(sock: socket.socket, buf: bytearray):
    line = _resp_read_line(sock, buf)
    prefix, rest = line[:1], line[1:]
    if prefix == b"+":
        return ("simple", rest.decode("utf-8"))
    if prefix == b"-":
        return ("err", rest.decode("utf-8"))
    if prefix == b":":
        return ("int", int(rest))
    if prefix == b"$":
        n = int(rest)
        if n == -1:
            return ("bulk", None)
        data = _resp_read_exact(sock, buf, n)
        assert _resp_read_exact(sock, buf, 2) == b"\r\n"
        return ("bulk", data.decode("utf-8"))
    if prefix == b"*":
        n = int(rest)
        if n == -1:
            return ("array", None)
        return ("array", [_resp_read(sock, buf) for _ in range(n)])
    raise AssertionError(f"unexpected RESP2 frame: {line!r}")


def _resp_cmd(sock: socket.socket, buf: bytearray, *args: str):
    sock.sendall(_resp_encode(*args))
    return _resp_read(sock, buf)


def test_v030_transfusion_libraries_and_live_redis():
    assert BIN.exists(), f"missing binary at {BIN}"
    enc_key = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
    jwt_secret = "transfusion-test-jwt-secret-key-32b!"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "v030.db")
        env = clean_env(
            TRANSFUSION_API_KEY=API_KEY,
            TRANSFUSION_ENCRYPTION_KEY=enc_key,
            TRANSFUSION_JWT_SECRET=jwt_secret,
            TRANSFUSION_CORS_ORIGINS="https://app.example",
        )
        subprocess.run([str(BIN), "createsuperuser", "--db", db, "--username", "admin", "--password", "castle-pass-9", "--role", "admin"], cwd=tmp, env=env, check=True, capture_output=True)
        subprocess.run([str(BIN), "createsuperuser", "--db", db, "--username", "alice", "--password", "alice-pass-99", "--role", "user"], cwd=tmp, env=env, check=True, capture_output=True)

        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db],
            cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            port = wait_port(proc, "http")
            base = f"http://127.0.0.1:{port}"
            admin_auth = {"Authorization": f"Bearer {API_KEY}"}

            # 1. JSON Schema Draft 2020-12 catalog.
            st, _, schemas = jreq(base, "GET", "/api/v1/schemas")
            assert st == 200
            for name in ("Project", "Item", "Login"):
                assert schemas["schemas"][name]["$schema"].startswith("https://json-schema.org/draft/2020-12")

            # 2. CORS preflight: allowed origin reflected; disallowed omitted.
            st, h_ok, _ = req(base, "OPTIONS", "/api/v1/items", headers={"Origin": "https://app.example"})
            assert st == 204 and h_ok.get("access-control-allow-origin") == "https://app.example"
            assert h_ok.get("access-control-allow-credentials") == "true"
            st, h_bad, _ = req(base, "OPTIONS", "/api/v1/items", headers={"Origin": "https://evil.example"})
            assert st == 204 and "access-control-allow-origin" not in h_bad

            # 3. Login payload validated via transfusion_schema.
            st, _, err_v = jreq(base, "POST", "/api/v1/auth/token", {"username": "a"})
            assert st == 400 and err_v["error"]["code"] == "validation_error" and len(err_v["error"]["issues"]) >= 1

            # 4. JWT HS256 issuance, Bearer access, alg:none rejection, and user RBAC.
            st, _, tok_admin = jreq(base, "POST", "/api/v1/auth/token", {"username": "admin", "password": "castle-pass-9"})
            assert st == 200 and tok_admin["token_type"] == "Bearer"
            jwt_admin = tok_admin["access_token"]
            jwt_hdr = {"Authorization": f"Bearer {jwt_admin}"}
            st, _, me = jreq(base, "GET", "/api/v1/auth/me", headers=jwt_hdr)
            assert st == 200 and me["actor"] == "admin" and me["role"] == "admin"

            st, _, tok_user = jreq(base, "POST", "/api/v1/auth/token", {"username": "alice", "password": "alice-pass-99"})
            assert st == 200
            jwt_user_hdr = {"Authorization": f"Bearer {tok_user['access_token']}"}

            forged_none = f"{_b64url(b'{\"alg\":\"none\",\"typ\":\"JWT\"}')}.{_b64url(b'{\"sub\":\"admin\",\"role\":\"admin\",\"iss\":\"transfusion\",\"aud\":\"transfusion-api\",\"exp\":4102444800}')}."
            assert jreq(base, "GET", "/api/v1/items", headers={"Authorization": f"Bearer {forged_none}"})[0] == 401
            parts = jwt_admin.split(".")
            tampered = f"{parts[0]}.{parts[1]}.{'A' * len(parts[2])}"
            assert jreq(base, "GET", "/api/v1/items", headers={"Authorization": f"Bearer {tampered}"})[0] == 401

            # 5. Auth-gated Prometheus /metrics with cache hit/miss counters + CORS on GET.
            assert req(base, "GET", "/metrics")[0] == 401
            assert req(base, "GET", "/metrics", headers=jwt_user_hdr)[0] == 403
            st_i1, h_i1, _ = jreq(base, "GET", "/api/v1/items", headers={**jwt_hdr, "Origin": "https://app.example"})
            assert st_i1 == 200 and h_i1.get("access-control-allow-origin") == "https://app.example"
            assert jreq(base, "GET", "/api/v1/items", headers=jwt_hdr)[0] == 200
            st, h_m, metrics_txt = req(base, "GET", "/metrics", headers=jwt_hdr)
            assert st == 200 and "text/plain" in h_m.get("content-type", "")
            assert "http_requests_total{service=\"transfusion\"}" in metrics_txt
            assert "cache_lookups_total{service=\"transfusion\",result=\"hit\"} 1" in metrics_txt
            assert "cache_lookups_total{service=\"transfusion\",result=\"miss\"} 1" in metrics_txt

            # 6. AEAD envelope encryption/decryption API (HKDF subkey, strict Content-Type/aad).
            assert jreq(base, "POST", "/api/v1/crypto/seal", {"plaintext": "nope"}, jwt_user_hdr)[0] == 403
            assert req(base, "POST", "/api/v1/crypto/seal", b'{"plaintext":"x"}', {**admin_auth, "Content-Type": "text/plain"})[0] == 415
            assert jreq(base, "POST", "/api/v1/crypto/seal", {"plaintext": "x", "aad": 123}, admin_auth)[0] == 400
            st, _, sealed = jreq(base, "POST", "/api/v1/crypto/seal", {"plaintext": "secret fangs", "aad": "item:42"}, admin_auth)
            assert st == 200 and sealed["envelope"].startswith("v1:api-k1:")
            st, _, opened = jreq(base, "POST", "/api/v1/crypto/open", {"envelope": sealed["envelope"], "aad": "item:42"}, admin_auth)
            assert st == 200 and opened["plaintext"] == "secret fangs"
            assert jreq(base, "POST", "/api/v1/crypto/open", {"envelope": sealed["envelope"], "aad": "item:99"}, admin_auth)[0] == 400
            assert jreq(base, "POST", "/api/v1/crypto/seal", {"plaintext": "x", "aad": "a" * 1025}, admin_auth)[0] == 400

            # 7. JWT logout revokes jti immediately.
            assert jreq(base, "POST", "/api/v1/auth/logout", {}, jwt_hdr)[0] == 200
            assert jreq(base, "GET", "/api/v1/auth/me", headers=jwt_hdr)[0] == 401
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

        # 8. Live pure-Blood RESP2 server reading TRANSFUSION_REDIS_PASSWORD from .env, with --aof persistence & AUTH throttle.
        aof_file = str(Path(tmp) / "redis.aof")
        (Path(tmp) / ".env").write_text("TRANSFUSION_REDIS_PASSWORD=redis-pass-123\n")
        r_env = clean_env()
        rproc = subprocess.Popen(
            [str(BIN), "redis-serve", "--host", "127.0.0.1", "--port", "0", "--aof", aof_file],
            cwd=tmp, env=r_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            rport = wait_port(rproc, "redis")
            with socket.create_connection(("127.0.0.1", rport), timeout=5) as sock:
                buf = bytearray()
                t, v = _resp_cmd(sock, buf, "PING")
                assert t == "err" and "NOAUTH" in v
                t, v = _resp_cmd(sock, buf, "AUTH", "wrong")
                assert t == "err" and "WRONGPASS" in v
                assert _resp_cmd(sock, buf, "AUTH", "redis-pass-123") == ("simple", "OK")
                assert _resp_cmd(sock, buf, "PING") == ("simple", "PONG")
                # CRLF injection attempt in unknown command must stay a single error frame.
                t, v = _resp_cmd(sock, buf, "FOO\r\n+INJECTED")
                assert t == "err" and "\r" not in v and "\n" not in v
                assert _resp_cmd(sock, buf, "SET", "k", "hello") == ("simple", "OK")
                assert _resp_cmd(sock, buf, "SET", "persisted", "survived") == ("simple", "OK")
                assert _resp_cmd(sock, buf, "GET", "k") == ("bulk", "hello")
                t, v = _resp_cmd(sock, buf, "HSET", "k", "f", "v")
                assert t == "err" and "WRONGTYPE" in v
                t, v = _resp_cmd(sock, buf, "EXPIRE", "k", "92233720368547758")
                assert t == "err" and "invalid expire" in v
                assert _resp_cmd(sock, buf, "SET", "maxc", "9223372036854775807") == ("simple", "OK")
                t, v = _resp_cmd(sock, buf, "INCR", "maxc")
                assert t == "err" and "overflow" in v
                assert _resp_cmd(sock, buf, "INCR", "ctr") == ("int", 1)
                assert _resp_cmd(sock, buf, "INCR", "ctr") == ("int", 2)
                assert _resp_cmd(sock, buf, "EXPIRE", "k", "60") == ("int", 1)
                t, ttl = _resp_cmd(sock, buf, "TTL", "k")
                assert t == "int" and 1 <= ttl <= 60
                assert _resp_cmd(sock, buf, "HSET", "u:1", "name", "vlad") == ("int", 1)
                assert _resp_cmd(sock, buf, "HGET", "u:1", "name") == ("bulk", "vlad")
                assert _resp_cmd(sock, buf, "LPUSH", "q", "b", "a") == ("int", 2)
                assert _resp_cmd(sock, buf, "LRANGE", "q", "0", "-1") == ("array", [("bulk", "a"), ("bulk", "b")])
                assert _resp_cmd(sock, buf, "SADD", "tags", "blood", "fast", "blood") == ("int", 2)
                t, members = _resp_cmd(sock, buf, "SMEMBERS", "tags")
                assert t == "array" and {m[1] for m in members} == {"blood", "fast"}
                assert _resp_cmd(sock, buf, "ZADD", "lb", "20", "bob", "10", "alice") == ("int", 2)
                assert _resp_cmd(sock, buf, "ZRANGE", "lb", "0", "-1") == ("array", [("bulk", "alice"), ("bulk", "bob")])
                assert _resp_cmd(sock, buf, "DEL", "k") == ("int", 1)
                assert _resp_cmd(sock, buf, "GET", "k") == ("bulk", None)
                assert _resp_cmd(sock, buf, "QUIT") == ("simple", "OK")

            # Verify 3 consecutive failed AUTH attempts close the connection.
            with socket.create_connection(("127.0.0.1", rport), timeout=5) as sock2:
                buf2 = bytearray()
                for _ in range(3):
                    t, v = _resp_cmd(sock2, buf2, "AUTH", "bad")
                    assert t == "err" and "WRONGPASS" in v
                assert sock2.recv(64) == b""
        finally:
            rproc.terminate()
            try:
                rproc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                rproc.kill()

        # Restart redis-serve against the same AOF file and confirm persisted state replays.
        rproc2 = subprocess.Popen(
            [str(BIN), "redis-serve", "--host", "127.0.0.1", "--port", "0", "--aof", aof_file],
            cwd=tmp, env=r_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            rport2 = wait_port(rproc2, "redis")
            with socket.create_connection(("127.0.0.1", rport2), timeout=5) as sock3:
                buf3 = bytearray()
                assert _resp_cmd(sock3, buf3, "AUTH", "redis-pass-123") == ("simple", "OK")
                assert _resp_cmd(sock3, buf3, "GET", "persisted") == ("bulk", "survived")
                assert _resp_cmd(sock3, buf3, "GET", "ctr") == ("bulk", "2")
                assert _resp_cmd(sock3, buf3, "GET", "k") == ("bulk", None)
        finally:
            rproc2.terminate()
            try:
                rproc2.wait(timeout=3)
            except subprocess.TimeoutExpired:
                rproc2.kill()



def test_graphql_read_only_schema_projection_and_security():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "graphql.db")
        env = clean_env(
            # The conformance corpus exceeds the default burst on fast runners.
            TRANSFUSION_RATE_LIMIT_BURST="1000",
            TRANSFUSION_API_KEY=API_KEY,
            TRANSFUSION_CORS_ORIGINS="https://app.example",
            TRANSFUSION_JWT_SECRET="transfusion-test-jwt-secret-key-32b!",
        )
        subprocess.run(
            [str(BIN), "createsuperuser", "--db", db, "--username", "reader",
             "--password", "reader-pass-99", "--role", "user"],
            cwd=tmp, env=env, check=True, capture_output=True,
        )
        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db],
            cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            base = f"http://127.0.0.1:{wait_port(proc)}"
            auth = {"Authorization": f"Bearer {API_KEY}"}
            assert jreq(base, "POST", "/graphql", {"query": "{ projects { id } }"})[0] == 401
            assert req(base, "GET", "/graphql/schema")[0] == 401
            st, _, sdl = req(base, "GET", "/graphql/schema", headers=auth)
            assert st == 200 and "type Query" in sdl and "type Mutation" in sdl and "type Item" in sdl
            assert "schema { query: Query mutation: Mutation }" in sdl
            assert "projects(limit: Int! = 20, offset: Int! = 0): [Project!]!" in sdl and "scalar Long" in sdl
            offline = subprocess.run([str(BIN), "schema", "graphql"], cwd=tmp, env=env,
                                     check=True, capture_output=True, text=True)
            assert offline.stdout == sdl
            st, _, manifest = jreq(base, "GET", "/.well-known/agent.json")
            assert st == 200 and manifest["protocols"]["graphql"] == "/graphql"
            assert "transfusion_graphql" in manifest["libraries"]
            st, _, openapi = jreq(base, "GET", "/openapi.json")
            assert st == 200 and "/graphql" in openapi["paths"]

            st, _, proj = jreq(base, "POST", "/api/v1/projects",
                               {"name": "Castle", "slug": "castle", "description": "Hidden unless requested"}, auth)
            assert st == 201
            st, _, item = jreq(base, "POST", "/api/v1/items",
                               {"title": 'Task "A"', "project_id": proj["id"], "notes": "private notes"}, auth)
            assert st == 201

            # Independent spec implementation as a test oracle only. The generated SDL
            # must be valid, and the supported subset must produce equivalent results.
            from graphql import build_schema, graphql_sync

            reference_schema = build_schema(sdl)
            def filter_items(rows, flt):
                matches = list(rows)
                if flt:
                    for key, value in flt.items():
                        if value is None:
                            continue
                        if key == "status":
                            value = value.lower()
                        matches = [row for row in matches if row[key] == value]
                return matches

            def make_item_ref():
                return {**item, "project": proj_ref}

            def resolve_proj_items(_info, limit=20, offset=0, filter=None):
                matches = filter_items([make_item_ref()], filter)
                matches = [row for row in matches if row["project_id"] == proj["id"]]
                return matches[offset:offset + limit]

            proj_ref = {**proj, "items": resolve_proj_items}
            item_ref = make_item_ref()

            def reference_items(_info, limit=20, offset=0, filter=None):
                return filter_items([item_ref], filter)[offset:offset + limit]

            def reference_projects_page(_info, limit=20, offset=0):
                rows = [proj_ref]
                return {"items": rows[offset:offset + limit], "total": len(rows), "limit": limit, "offset": offset, "has_more": offset < len(rows) and limit < (len(rows) - offset)}

            def reference_items_page(_info, limit=20, offset=0, filter=None):
                rows = filter_items([item_ref], filter)
                return {"items": rows[offset:offset + limit], "total": len(rows), "limit": limit, "offset": offset, "has_more": offset < len(rows) and limit < (len(rows) - offset)}

            reference_root = {
                "projects": lambda _info, limit=20, offset=0: [proj_ref][offset:offset + limit],
                "items": reference_items,
                "project": lambda _info, id: proj_ref if id == proj["id"] else None,
                "item": lambda _info, id: item_ref if id == item["id"] else None,
                "projectsPage": reference_projects_page,
                "itemsPage": reference_items_page,
            }
            reference_cases = [
                ("{ __typename projects { __typename id name } items { title project_id } }", None),
                ("{ projects { id name items(limit: 5) { id title project { slug } } } }", None),
                ("{ items { id title project { id name slug } } }", None),
                ("{ projectsPage(limit: 1, offset: 0) { total limit offset has_more items { id items { title } } } }", None),
                ("{ itemsPage(limit: 1, offset: 0, filter: {status: OPEN}) { total limit offset has_more items { title } } }", None),
                ("{ items(filter: {status: OPEN}) { id title } }", None),
                ("{ items(filter: {status: DONE}) { id } }", None),
                ("query Filter($f: ItemFilter) { items(filter: $f) { title } }", {"f": {"status": "OPEN", "project_id": proj["id"]}}),
                ("query Filter($s: ItemStatus!, $p: Int) { items(filter: {status: $s, priority: $p}) { id } }", {"s": "OPEN"}),
                ("{ items(filter: {status: null, project_id: null}) { id } }", None),
                ("{ items(filter: {status: OPEN, priority: 3}) { id } items(filter: {priority: 3, status: OPEN}) { title } }", None),
                ("query Compare($id: Int!, $n: Int = 2) { p: project(id: $id) { name } i: items(limit: $n){ id } }", {"id": proj["id"]}),
                ("query Page($offset: Int) { projects(offset: $offset){ slug } }", None),
                ("query Page($offset: Int) { projects(offset: $offset){ slug } }", {"offset": 0.0}),
                ("{ missing: item(id: 999) { id } items(offset: 1) { id } }", None),
            ]
            reference_cases.extend([
                ("fragment ProjectFields on Project { id name } query Catalog { projects { ...ProjectFields ... on Project { slug name } } projects { id } }", None),
                ("query List($n: Int = 2) { items(limit: $n) { ...ItemFields } } fragment ItemFields on Item { title project_id }", None),
                ("query Visible($show: Boolean!, $hide: Boolean = true) { projects @skip(if: $hide) { slug } projects { id ...Details @include(if: $show) ... on Project @skip(if: $hide) { slug } } } fragment Details on Project { name }", {"show": True}),
                ("query Visible($show: Boolean!) { projects @include(if: $show) { id } items { ... on Item @include(if: false) { title } id @skip(if: true) } }", {"show": False}),
                ("{ projects { id @include(if: false) id @skip(if: false) } missing: item(id: 999) @skip(if: true) { id } }", None),
                ("{ projects @skip(if: true) { id } }", None),
            ])
            for doc, variables in reference_cases:
                expected = graphql_sync(reference_schema, doc, root_value=reference_root, variable_values=variables)
                assert not expected.errors, expected.errors
                body = {"query": doc}
                if variables is not None:
                    body["variables"] = variables
                status, _, actual = jreq(base, "POST", "/graphql", body, auth)
                assert status == 200 and actual == {"data": expected.data}, (doc, actual, expected.data)

            multi = "query First { projects { name } } query Second($id: Int!) { item(id: $id) { ...Details } } fragment Details on Item { title }"
            expected = graphql_sync(reference_schema, multi, root_value=reference_root,
                                    operation_name="Second", variable_values={"id": item["id"]})
            assert not expected.errors
            status, _, actual = jreq(base, "POST", "/graphql",
                                     {"query": multi, "operationName": "Second", "variables": {"id": item["id"]}}, auth)
            assert status == 200 and actual == {"data": expected.data}
            for invalid_doc in (
                "query A { projects { id } } query B { secret }",
                "query A { projects { ...Wrong } } fragment Wrong on Item { id }",
                "query A { projects { ...Loop } } fragment Loop on Project { ...Loop }",
                "query A { projects { ...Missing } }",
                "query A { projects { id } } fragment Unused on Project { name }",
            ):
                status, _, actual = jreq(base, "POST", "/graphql",
                                         {"query": invalid_doc, "operationName": "A"}, auth)
                assert status == 400 and "errors" in actual

            st, hdr, data = jreq(
                base, "POST", "/graphql",
                {"query": "query Catalog { p: projects(limit: 1) { id name } items { title project_id } absent: item(id: 999) { id } }",
                 "operationName": "Catalog"}, {**auth, "Origin": "https://app.example"},
            )
            assert st == 200 and data == {"data": {"p": [{"id": proj["id"], "name": "Castle"}],
                                                    "items": [{"title": 'Task "A"', "project_id": proj["id"]}],
                                                    "absent": None}}
            assert hdr["content-type"].startswith("application/graphql-response+json")
            assert hdr["cache-control"] == "no-store"
            assert hdr["access-control-allow-origin"] == "https://app.example"
            st, _, data = jreq(base, "POST", "/graphql",
                               {"query": "{ first: project(id: 1) { id } second: project(id: 999) { id } }"}, auth)
            assert st == 200 and data == {"data": {"first": {"id": 1}, "second": None}}

            st, _, data = jreq(base, "POST", "/graphql",
                               {"query": "{ kind: __typename projects { __typename name } item(id: 1) { type: __typename title } }"}, auth)
            assert st == 200 and data == {"data": {"kind": "Query",
                                                    "projects": [{"__typename": "Project", "name": "Castle"}],
                                                    "item": {"type": "Item", "title": 'Task "A"'}}}
            for bad in ("{ __typename { id } }", "{ __typename(a: 1) }", "{ item(id: 1) { __typename(a: 1) } }"):
                st, _, data = jreq(base, "POST", "/graphql", {"query": bad}, auth)
                assert st == 400 and "errors" in data

            query = "query Find($id: Int!, $n: Int = 5) { project(id: $id) { name } items(limit: $n) { title } }"
            st, _, data = jreq(base, "POST", "/graphql",
                               {"query": query, "operationName": "Find", "variables": {"id": proj["id"]}}, auth)
            assert st == 200 and data == {"data": {"project": {"name": "Castle"}, "items": [{"title": 'Task "A"'}]}}
            st, _, data = jreq(base, "POST", "/graphql",
                               {"query": "query List($n: Int){ items(limit: $n) { id } }"}, auth)
            assert st == 200 and data == {"data": {"items": [{"id": item["id"]}]}}
            for variables in ({}, {"id": 1, "n": 21}, {"id": 1, "n": None}, {"id": 1, "n": [1]}, {"id": "1"}, {"id": None}, {"id": 1, "unused": 2}):
                st, _, data = jreq(base, "POST", "/graphql", {"query": query, "variables": variables}, auth)
                assert st == 400 and "errors" in data
            st, _, data = jreq(base, "POST", "/graphql",
                               {"query": "query Find($id: Int) { project(id: $id){ id }}", "variables": {"id": 1}}, auth)
            assert st == 400 and "errors" in data

            for query in (
                "{ projects { password_hash } }", "{ items }", "{ item { title } }",
                "{ items(limit: 21) { id } }", "{ items(offset: -1) { id } }",
                "{ items(filter: {status: UNKNOWN}) { id } }",
                '{ items(filter: {status: "OPEN"}) { id } }',
                "{ items(filter: {priority: 6}) { id } }",
                "{ items(filter: {status: OPEN, other: 1}) { id } }",
                "{ items(filter: {status: OPEN, status: DONE}) { id } }",
                "{ items(limit: null) { id } }", "{ items(limit: 1.0) { id } }", "{ items(limit: [1]) { id } }",
                "{ items(limit: 2147483648) { id } }",
                "{ items(limit: 99999999999999999999999999) { id } }",
                "{ item(id: 1 extra: 2) { title } }", "{ items { title { id } } }",
                "{ items @skip(if: true) { secret } }",
                "{ items(limit: true) { id } }",
                "{ items @include(if: 1) { id } }",
                "query Q($v: Boolean) { items @include(if: $v) { id } }",
                "query Q($v: Int = 1) { items @skip(if: $v) { id } }",
                "subscription { items { id } }",
                "mutation { __schema { queryType { name } } }",
                "mutation { createProject(input: {name: \"MissingSlug\"}) { id } }",
                "{ a: items { id } a: projects { id } }",
                "{ a: items { id } b: items { id } c: items { id } d: items { id } e: items { id } }",
            ):
                st, _, data = jreq(base, "POST", "/graphql", {"query": query}, auth)
                assert st == 400 and "errors" in data and "data" not in data, (query, st, data)
            st, _, _ = req(base, "POST", "/graphql", b'{"query":"{ items { id } }"} {}',
                           {**auth, "Content-Type": "application/json"})
            assert st == 400
            assert req(base, "POST", "/graphql", b"{}", {**auth, "Content-Type": "text/plain"})[0] == 415
            st, hdr, _ = req(base, "GET", "/graphql", headers=auth)
            assert st == 405 and hdr["allow"] == "POST"

            # A normal user gets the same read access as REST, but no unauthenticated or
            # cookie-authenticated POST without CSRF. JWTs remain supported.
            cj = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            credentials = {"username": "reader", "password": "reader-pass-99"}
            st, _, login = jreq(base, "POST", "/api/v1/auth/login", credentials, opener=opener)
            assert st == 200
            q = {"query": "{ items { title } }"}
            assert jreq(base, "POST", "/graphql", q, opener=opener)[0] == 403
            st, _, data = jreq(base, "POST", "/graphql", q,
                               {"X-CSRF-Token": login["csrf_token"]}, opener=opener)
            assert st == 200 and data == {"data": {"items": [{"title": 'Task "A"'}]}}
            st, _, token = jreq(base, "POST", "/api/v1/auth/token", credentials)
            assert st == 200
            assert jreq(base, "POST", "/graphql", q,
                        {"Authorization": f"Bearer {token['access_token']}"})[0] == 200
            assert jreq(base, "GET", "/api/v1/items/1", headers=auth)[0] == 200

            # Introspection differential parity against graphql-core (split to stay within MAX_FIELDS = 64).
            intro_schema_q = """{
                __schema {
                    __typename
                    description
                    queryType { name }
                    mutationType { name }
                    subscriptionType { name }
                    directives {
                        name
                        description
                        locations
                        isRepeatable
                        args { name description type { kind name ofType { kind name } } defaultValue isDeprecated deprecationReason }
                    }
                    types {
                        kind
                        name
                        description
                        specifiedByURL
                        isOneOf
                        interfaces { name }
                        possibleTypes { name }
                        enumValues { name description isDeprecated deprecationReason }
                        inputFields { name description type { kind name ofType { kind name } } defaultValue isDeprecated deprecationReason }
                    }
                }
            }"""
            exp_s = graphql_sync(reference_schema, intro_schema_q)
            assert not exp_s.errors, exp_s.errors
            st, hdr, act_s = jreq(base, "POST", "/graphql", {"query": intro_schema_q}, auth)
            assert st == 200 and hdr["cache-control"] == "no-store", (st, act_s)
            intro_fields_q = """{
                __schema {
                    types {
                        name
                        fields { name description type { kind name ofType { kind name } } args { name defaultValue } isDeprecated deprecationReason }
                    }
                }
            }"""
            exp_sf = graphql_sync(reference_schema, intro_fields_q)
            assert not exp_sf.errors, exp_sf.errors
            st, _, act_sf = jreq(base, "POST", "/graphql", {"query": intro_fields_q}, auth)
            assert st == 200, (st, act_sf)
            exp_fields_by_name = {t["name"]: t["fields"] for t in exp_sf.data["__schema"]["types"]}
            act_fields_by_name = {t["name"]: t["fields"] for t in act_sf["data"]["__schema"]["types"]}
            for t in exp_s.data["__schema"]["types"]:
                t["fields"] = exp_fields_by_name[t["name"]]
            for t in act_s["data"]["__schema"]["types"]:
                t["fields"] = act_fields_by_name[t["name"]]
            exp_schema = exp_s.data["__schema"]
            act_schema = act_s["data"]["__schema"]
            assert act_schema["__typename"] == exp_schema["__typename"]
            assert act_schema["queryType"] == exp_schema["queryType"]
            assert act_schema["mutationType"] == exp_schema["mutationType"]
            assert act_schema["subscriptionType"] == exp_schema["subscriptionType"]
            exp_dirs = {d["name"]: d for d in exp_schema["directives"] if d["name"] in ("include", "skip")}
            act_dirs = {d["name"]: d for d in act_schema["directives"]}
            assert set(act_dirs) == {"include", "skip"}
            for dname in ("include", "skip"):
                ed = {k: v for k, v in exp_dirs[dname].items() if k != "description"}
                ad = {k: v for k, v in act_dirs[dname].items() if k != "description"}
                ed["args"] = [{k: v for k, v in a.items() if k != "description"} for a in ed["args"]]
                ad["args"] = [{k: v for k, v in a.items() if k != "description"} for a in ad["args"]]
                assert ad == ed, (dname, ad, ed)
            builtins = {"Boolean", "Int", "String", "Float", "ID"}
            def norm_types(items):
                out = {}
                for t in items:
                    nt = dict(t)
                    if nt["name"] in builtins or nt["name"].startswith("__"):
                        nt.pop("description", None)
                        if nt["fields"] is not None:
                            nt["fields"] = [{k: v for k, v in f.items() if k != "description"} for f in nt["fields"]]
                        if nt["inputFields"] is not None:
                            nt["inputFields"] = [{k: v for k, v in f.items() if k != "description"} for f in nt["inputFields"]]
                        if nt["enumValues"] is not None:
                            nt["enumValues"] = [{k: v for k, v in ev.items() if k != "description"} for ev in nt["enumValues"]]
                    out[nt["name"]] = nt
                return out
            exp_types = norm_types(exp_schema["types"])
            act_types = norm_types(act_schema["types"])
            assert set(act_types) == set(exp_types), (set(act_types) ^ set(exp_types))
            for tname in exp_types:
                assert act_types[tname] == exp_types[tname], (tname, act_types[tname], exp_types[tname])

            for tname in ("Project", "Item", "ItemStatus", "ItemFilter", "Long", "DoesNotExist"):
                tq = f"""{{
                    t: __type(name: "{tname}") {{
                        __typename kind name specifiedByURL isOneOf
                        fields(includeDeprecated: true) {{ name type {{ kind name ofType {{ kind name }} }} args(includeDeprecated: null) {{ name defaultValue }} }}
                        interfaces {{ name }}
                        possibleTypes {{ name }}
                        enumValues(includeDeprecated: false) {{ name isDeprecated }}
                        inputFields {{ name defaultValue }}
                        ofType {{ name }}
                    }}
                }}"""
                exp_t = graphql_sync(reference_schema, tq)
                assert not exp_t.errors, (tname, exp_t.errors)
                st, _, act_t = jreq(base, "POST", "/graphql", {"query": tq}, auth)
                assert st == 200 and act_t == {"data": exp_t.data}, (tname, act_t, exp_t.data)

            wrap_q = '{ __type(name: "Query") { fields { name type { kind name ofType { kind name ofType { kind name } } } } } }'
            exp_w = graphql_sync(reference_schema, wrap_q)
            assert not exp_w.errors
            st, _, act_w = jreq(base, "POST", "/graphql", {"query": wrap_q}, auth)
            assert st == 200 and act_w == {"data": exp_w.data}

            frag_intro = (
                'fragment TypeName on __Type { __typename kind name } '
                'query Intro($skip: Boolean = true, $show: Boolean!) { '
                's: __schema @skip(if: $skip) { queryType { name } } '
                'p: __type(name: "Project") @include(if: $show) { ...TypeName } }'
            )
            exp_f = graphql_sync(reference_schema, frag_intro, variable_values={"show": True})
            assert not exp_f.errors
            st, _, act_f = jreq(base, "POST", "/graphql", {"query": frag_intro, "variables": {"show": True}}, auth)
            assert st == 200 and act_f == {"data": exp_f.data}

            var_intro = "query Intro($name: String!, $dep: Boolean) { __type(name: $name) { name fields(includeDeprecated: $dep) { name } } }"
            for ivars in ({"name": "Project", "dep": True}, {"name": "Item", "dep": None}, {"name": "Item"}):
                exp_v = graphql_sync(reference_schema, var_intro, variable_values=ivars)
                assert not exp_v.errors, (ivars, exp_v.errors)
                st, _, act_v = jreq(base, "POST", "/graphql", {"query": var_intro, "variables": ivars}, auth)
                assert st == 200 and act_v == {"data": exp_v.data}, (ivars, act_v, exp_v.data)

            # Auth 401 and session CSRF 403 on introspection.
            intro_ping = {"query": "{ __schema { queryType { name } } }"}
            assert jreq(base, "POST", "/graphql", intro_ping)[0] == 401
            assert jreq(base, "POST", "/graphql", intro_ping, opener=opener)[0] == 403
            st, _, data = jreq(base, "POST", "/graphql", intro_ping,
                               {"X-CSRF-Token": login["csrf_token"]}, opener=opener)
            assert st == 200 and data == {"data": {"__schema": {"queryType": {"name": "Query"}}}}

            # Live HTTP malformed-input, budget, and invalid introspection gates.
            json_hdr = {**auth, "Content-Type": "application/json"}
            for raw_bad in (
                b'{"query":"{ item(id: 1) { title } }","variables":{"x":"\\uD800"}}',
                b'{"query":"\xff"}',
                json.dumps({"query": "{ __typename }", "pad": "a" * 33000}).encode("utf-8"),
                json.dumps({"query": "{" + " __typename" * 900 + "}"}).encode("utf-8"),
            ):
                st, _, _ = req(base, "POST", "/graphql", raw_bad, json_hdr)
                assert st == 400, (raw_bad[:60], st)
            for payload in (
                {"query": "{ __typename }", "extensions": {"persisted": True}},
                {"query": "{ __typename }", "operationName": ""},
                {"query": "query Only { __typename }", "operationName": "Other"},
                {"query": '{ __type(name: "Query") { fields { type { ofType { ofType { ofType { name } } } } } } }'},
                {"query": "{ __type { name } }"},
                {"query": "{ __type(name: null) { name } }"},
                {"query": "{ __schema(foo: 1) { queryType { name } } }"},
            ):
                st, _, data = jreq(base, "POST", "/graphql", payload, auth)
                assert st == 400 and "errors" in data, (payload, st, data)

        finally:
            proc.terminate()
            proc.wait(timeout=5)


def test_graphql_mutations_rbac_idempotency_and_cache():
    assert BIN.exists(), f"missing binary at {BIN}"
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "graphql_p2.db")
        env = clean_env(
            TRANSFUSION_API_KEY=API_KEY,
            TRANSFUSION_JWT_SECRET="transfusion-test-jwt-secret-key-32b!",
        )
        subprocess.run(
            [str(BIN), "createsuperuser", "--db", db, "--username", "reader",
             "--password", "reader-pass-99", "--role", "user"],
            cwd=tmp, env=env, check=True, capture_output=True,
        )
        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db],
            cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            base = f"http://127.0.0.1:{wait_port(proc)}"
            auth = {"Authorization": f"Bearer {API_KEY}"}
            cj = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            st, _, login = jreq(base, "POST", "/api/v1/auth/login",
                                {"username": "reader", "password": "reader-pass-99"}, opener=opener)
            assert st == 200
            user_hdr = {"X-CSRF-Token": login["csrf_token"]}

            st, _, proj = jreq(base, "POST", "/api/v1/projects", {"name": "Castle", "slug": "castle"}, auth)
            assert st == 201
            st, _, item = jreq(base, "POST", "/api/v1/items", {"title": "Guard", "project_id": proj["id"]}, auth)
            assert st == 201

            # RBAC parity with REST: user cannot read auditEvents or delete projects/items.
            assert jreq(base, "POST", "/graphql", {"query": "{ auditEvents { id } }"}, user_hdr, opener=opener)[0] == 403
            assert jreq(base, "POST", "/graphql", {"query": f"mutation {{ deleteItem(id: {item['id']}) {{ deleted }} }}"}, user_hdr, opener=opener)[0] == 403
            assert jreq(base, "POST", "/graphql", {"query": f"mutation {{ deleteProject(id: {proj['id']}) {{ deleted }} }}"}, user_hdr, opener=opener)[0] == 403
            # Mixed query + mutation lets user run the read operation.
            mixed = "query Read { projects { slug } } mutation Del($id: Int!) { deleteItem(id: $id) { deleted } }"
            st, _, data = jreq(base, "POST", "/graphql", {"query": mixed, "operationName": "Read"}, user_hdr, opener=opener)
            assert st == 200 and data == {"data": {"projects": [{"slug": "castle"}]}}
            # Session mutation without CSRF token returns 403.
            create_proj_doc = {"query": 'mutation { createProject(input: {name: "Tower", slug: "tower"}) { id name slug } }'}
            assert jreq(base, "POST", "/graphql", create_proj_doc, opener=opener)[0] == 403

            # Warm REST items cache (MISS -> HIT).
            st, hdr, _ = jreq(base, "GET", "/api/v1/items", headers=auth)
            assert st == 200 and hdr["x-cache"] == "MISS"
            st, hdr, _ = jreq(base, "GET", "/api/v1/items", headers=auth)
            assert st == 200 and hdr["x-cache"] == "HIT"

            # Idempotent GraphQL createProject via header key + replay + conflict.
            idem_hdr = {**auth, "Idempotency-Key": "e2e-gql-proj-1"}
            st, _, cp1 = jreq(base, "POST", "/graphql", create_proj_doc, idem_hdr)
            assert st == 200 and cp1["data"]["createProject"]["slug"] == "tower"
            new_pid = cp1["data"]["createProject"]["id"]
            st, _, cp2 = jreq(base, "POST", "/graphql", create_proj_doc, idem_hdr)
            assert st == 200 and cp2 == cp1
            conflict_doc = {"query": 'mutation { createProject(input: {name: "Keep", slug: "keep"}) { id } }'}
            assert jreq(base, "POST", "/graphql", conflict_doc, idem_hdr)[0] == 409
            # Different actor using the same Idempotency-Key does not replay or conflict.
            other_actor_doc = {"query": 'mutation { createProject(input: {name: "ReaderProj", slug: "reader-proj"}) { id slug } }'}
            st, _, rp = jreq(base, "POST", "/graphql", other_actor_doc, {**user_hdr, "Idempotency-Key": "e2e-gql-proj-1"}, opener=opener)
            assert st == 200 and rp["data"]["createProject"]["slug"] == "reader-proj"
            # Explicit empty or whitespace Idempotency-Key header returns 400.
            assert jreq(base, "POST", "/graphql", conflict_doc, {**auth, "Idempotency-Key": "   "})[0] == 400
            assert jreq(base, "POST", "/graphql", conflict_doc, {**auth, "Idempotency-Key": ""})[0] == 400

            # GraphQL mutation invalidates REST query cache.
            create_item_doc = {"query": f'mutation {{ createItem(input: {{title: "Watch", status: IN_PROGRESS, priority: 2, project_id: {new_pid}}}) {{ id status project {{ slug }} }} }}'}
            st, _, ci = jreq(base, "POST", "/graphql", create_item_doc, {**auth, "Idempotency-Key": "e2e-gql-item-1"})
            assert st == 200 and ci["data"]["createItem"]["status"] == "in_progress"
            assert ci["data"]["createItem"]["project"] == {"slug": "tower"}
            new_iid = ci["data"]["createItem"]["id"]
            st, hdr, rest_items = jreq(base, "GET", "/api/v1/items", headers=auth)
            assert st == 200 and hdr["x-cache"] == "MISS"
            assert any(r["id"] == new_iid for r in rest_items["items"])

            # Update and privileged deletes.
            upd_doc = {"query": f'mutation {{ updateItem(id: {new_iid}, input: {{status: DONE}}) {{ id status }} }}'}
            st, _, ui = jreq(base, "POST", "/graphql", upd_doc, auth)
            assert st == 200 and ui["data"]["updateItem"]["status"] == "done"
            st, _, di = jreq(base, "POST", "/graphql", {"query": f"mutation {{ deleteItem(id: {new_iid}) {{ deleted id }} }}"}, auth)
            assert st == 200 and di == {"data": {"deleteItem": {"deleted": True, "id": new_iid}}}
            st, _, dp = jreq(base, "POST", "/graphql", {"query": f"mutation {{ deleteProject(id: {new_pid}) {{ deleted id }} }}"}, auth)
            assert st == 200 and dp == {"data": {"deleteProject": {"deleted": True, "id": new_pid}}}

            # Verify transactional audit records via REST /api/v1/audit and GraphQL auditEvents.
            st, _, audit_rest = jreq(base, "GET", "/api/v1/audit?limit=50", headers=auth)
            assert st == 200
            actions = [ev["action"] for ev in audit_rest["events"]]
            assert actions.count("graphql.createProject") == 2, actions
            assert any(ev["actor"] == "reader" and ev["action"] == "graphql.createProject" for ev in audit_rest["events"]), audit_rest["events"]
            for expected_act in ("graphql.createItem", "graphql.updateItem", "graphql.deleteItem", "graphql.deleteProject"):
                assert actions.count(expected_act) == 1, (expected_act, actions)
            st, _, audit_gql = jreq(base, "POST", "/graphql", {"query": "{ auditEvents(limit: 10) { action } }"}, auth)
            assert st == 200 and len(audit_gql["data"]["auditEvents"]) >= 5
        finally:
            proc.terminate()
            proc.wait(timeout=5)


def test_manage_cli_and_admin_bootstrap():
    with tempfile.TemporaryDirectory() as tmp:
        proj_dir = os.path.join(tmp, "myproj")
        db_path = os.path.join(tmp, "manage.db")
        r = subprocess.run([BIN, "startproject", proj_dir], capture_output=True, text=True, check=True)
        assert "manage.sh" in r.stdout and os.path.isfile(os.path.join(proj_dir, "config", "settings.toml"))
        assert os.path.isfile(os.path.join(proj_dir, "apps", "core", "app.toml"))

        subprocess.run([BIN, "manage", "startapp", "blog", "--out", proj_dir], capture_output=True, text=True, check=True)
        subprocess.run([BIN, "manage", "makemigrations", "blog", "--fields", "title:str,published:bool", "--name", "posts", "--out", proj_dir], capture_output=True, text=True, check=True)
        apps_out = subprocess.run([BIN, "manage", "apps", "list", "--dir", proj_dir], capture_output=True, text=True, check=True)
        apps_data = json.loads(apps_out.stdout)
        assert apps_data["count"] == 2
        assert {a["name"] for a in apps_data["apps"]} == {"core", "blog"}

        # config check passes inside startproject dir.
        subprocess.run([BIN, "config", "check"], cwd=proj_dir, env={**os.environ, "TRANSFUSION_API_KEY": API_KEY}, capture_output=True, text=True, check=True)

        # migrate, showmigrations, loaddata, dumpdata round-trip, showurls, check --deploy.
        env_base = {**os.environ, "TRANSFUSION_API_KEY": API_KEY, "TRANSFUSION_DB_PATH": db_path, "TRANSFUSION_COOKIE_SECURE": "true"}
        subprocess.run([BIN, "manage", "migrate", "--db", db_path], env=env_base, capture_output=True, text=True, check=True)
        sm = subprocess.run([BIN, "manage", "showmigrations", "--db", db_path], env=env_base, capture_output=True, text=True, check=True)
        assert "[X] 006_tenant_scoped_project_slug" in sm.stdout and "[X] 007_django_auth_and_app_migrations" in sm.stdout
        subprocess.run([BIN, "manage", "loaddata", "--db", db_path], env=env_base, capture_output=True, text=True, check=True)
        dump = subprocess.run([BIN, "manage", "dumpdata", "--db", db_path], env=env_base, capture_output=True, text=True, check=True)
        dump_data = json.loads(dump.stdout)
        assert len(dump_data["projects"]) >= 2 and len(dump_data["items"]) >= 3
        dump_file = os.path.join(tmp, "dump.json")
        with open(dump_file, "w") as f:
            f.write(dump.stdout)
        db2 = os.path.join(tmp, "manage2.db")
        subprocess.run([BIN, "manage", "migrate", "--db", db2], env=env_base, capture_output=True, text=True, check=True)
        load2 = subprocess.run([BIN, "manage", "loaddata", "--db", db2, "--file", dump_file], env=env_base, capture_output=True, text=True, check=True)
        assert json.loads(load2.stdout)["created_projects"] == len(dump_data["projects"])

        urls = subprocess.run([BIN, "manage", "showurls"], env=env_base, capture_output=True, text=True, check=True)
        assert "/admin/api-keys" in urls.stdout and "/admin/outbox" in urls.stdout and "28 tools" in urls.stdout

        bad_dep = subprocess.run([BIN, "manage", "check", "--deploy", "--db", db_path], env={**os.environ, "TRANSFUSION_REQUIRE_AUTH": "false", "TRANSFUSION_API_KEY": "short"}, capture_output=True, text=True)
        assert bad_dep.returncode == 1 and "issue:" in bad_dep.stderr
        ok_dep = subprocess.run([BIN, "manage", "check", "--deploy", "--db", db_path], env={**env_base, "TRANSFUSION_HOST": "0.0.0.0"}, capture_output=True, text=True, check=True)
        assert "check --deploy: ok" in ok_dep.stdout

        # Env-var admin bootstrap + changepassword + live login verification.
        boot_env = clean_env(TRANSFUSION_API_KEY=API_KEY, TRANSFUSION_DB_PATH=db_path, TRANSFUSION_COOKIE_SECURE="true", TRANSFUSION_ADMIN_USERNAME="bootadmin", TRANSFUSION_ADMIN_PASSWORD="boot-password-1")
        proc = subprocess.Popen([str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db_path], env=boot_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            port = wait_port(proc, "http")
            base = f"http://127.0.0.1:{port}"
            st, _, _ = jreq(base, "POST", "/api/v1/auth/login", {"username": "bootadmin", "password": "boot-password-1"})
            assert st == 200
        finally:
            proc.terminate()
            proc.wait(timeout=5)
        cp = subprocess.run([str(BIN), "manage", "changepassword", "--username", "bootadmin", "--password", "rotated-pass-2", "--db", db_path], env=env_base, capture_output=True, text=True, check=True)
        assert "revoked sessions" in cp.stdout
        proc2 = subprocess.Popen([str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db_path], env=env_base, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            port2 = wait_port(proc2, "http")
            base2 = f"http://127.0.0.1:{port2}"
            assert jreq(base2, "POST", "/api/v1/auth/login", {"username": "bootadmin", "password": "boot-password-1"})[0] == 401
            assert jreq(base2, "POST", "/api/v1/auth/login", {"username": "bootadmin", "password": "rotated-pass-2"})[0] == 200
        finally:
            proc2.terminate()
            proc2.wait(timeout=5)


def test_django_admin_crud_groups_custom_apps_and_static():
    with tempfile.TemporaryDirectory() as tmp:
        proj_dir = os.path.join(tmp, "djproj")
        db_path = os.path.join(tmp, "dj.db")
        media_dir = os.path.join(proj_dir, "media")
        apps_dir = os.path.join(proj_dir, "apps")
        static_dir = os.path.join(proj_dir, "static")
        templates_dir = os.path.join(proj_dir, "templates")

        subprocess.run([BIN, "startproject", proj_dir], capture_output=True, text=True, check=True)
        os.makedirs(media_dir, exist_ok=True)
        subprocess.run(
            [BIN, "manage", "startapp", "blog", "--fields", "title:str,slug:slug,body:text,published:bool", "--out", proj_dir],
            capture_output=True, text=True, check=True,
        )
        subprocess.run(
            [BIN, "manage", "makemigrations", "blog", "--fields", "title:str,slug:slug,body:text,published:bool,views:int", "--out", proj_dir],
            capture_output=True, text=True, check=True,
        )
        enc_key = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"
        env = clean_env(
            TRANSFUSION_API_KEY=API_KEY,
            TRANSFUSION_DB_PATH=db_path,
            TRANSFUSION_ENCRYPTION_KEY=enc_key,
            TRANSFUSION_RATE_LIMIT_BURST="500",
        )
        subprocess.run([BIN, "manage", "migrate", "--db", db_path, "--apps-dir", apps_dir], env=env, capture_output=True, text=True, check=True)
        sm = subprocess.run([BIN, "manage", "showmigrations", "--db", db_path, "--apps-dir", apps_dir], env=env, capture_output=True, text=True, check=True)
        assert "[X] 0001_initial.sql" in sm.stdout and "[X] 0002_auto.sql" in sm.stdout
        subprocess.run([BIN, "createsuperuser", "--username", "admin", "--password", "admin-pass-99", "--role", "admin", "--db", db_path, "--apps-dir", apps_dir], env=env, capture_output=True, text=True, check=True)
        subprocess.run([BIN, "createsuperuser", "--username", "alice", "--password", "alice-pass-99", "--role", "user", "--db", db_path, "--apps-dir", apps_dir], env=env, capture_output=True, text=True, check=True)

        proc = subprocess.Popen(
            [
                str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db_path,
                "--apps-dir", apps_dir, "--static-dir", static_dir, "--templates-dir", templates_dir, "--media-dir", media_dir,
            ],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            port = wait_port(proc, "http")
            base = f"http://127.0.0.1:{port}"
            form_hdr = {"Content-Type": "application/x-www-form-urlencoded"}
            auth = {"Authorization": f"Bearer {API_KEY}"}

            # Static files served safely; traversal rejected.
            st_css, h_css, body_css = req(base, "GET", "/static/site.css")
            assert st_css == 200 and "text/css" in h_css.get("content-type", "") and "background" in body_css
            st_trav, _, _ = req(base, "GET", "/static/../transfusion.toml")
            assert st_trav == 400

            # Login as admin via session cookie jar.
            cj = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            st, _, lg = jreq(base, "POST", "/api/v1/auth/login", {"username": "admin", "password": "admin-pass-99"}, opener=opener)
            assert st == 200
            csrf = lg["csrf_token"]

            def post_form(path, data, op=opener):
                encoded = urllib.parse.urlencode({**data, "csrf_token": csrf}).encode()
                return req(base, "POST", path, encoded, form_hdr, opener=op)

            # Dashboard shows custom blog app + zero inline JS.
            st, _, dash = req(base, "GET", "/admin", opener=opener)
            assert st == 200 and "/admin/blog/blog" in dash and "Recent actions" in dash
            assert "<script" not in dash.lower() and "onclick=" not in dash.lower() and "onchange=" not in dash.lower()

            # Project add, change (incl. slug), history, inline item add.
            st, _, p_html = post_form("/admin/projects/add", {"name": "Alpha", "slug": "alpha", "description": "Initial"})
            assert st == 200 and "Alpha" in p_html and "created." in p_html
            # Flash banner cleared on next load.
            st, _, p_html2 = req(base, "GET", "/admin/projects", opener=opener)
            assert st == 200 and "created." not in p_html2
            st, _, p_chg = post_form("/admin/projects/1/change", {"name": "Alpha Renamed", "slug": "alpha-v2", "description": "Updated"})
            assert st == 200 and "Alpha Renamed" in p_chg and "alpha-v2" in p_chg and "saved." in p_chg
            st, _, p_hist = req(base, "GET", "/admin/projects/1/history", opener=opener)
            assert st == 200 and "Added Project." in p_hist and "Updated Project." in p_hist
            st, _, inl = post_form("/admin/projects/1/inlines/items/add", {"title": "Inline Task", "status": "open", "priority": "1"})
            assert st == 200 and "Inline Task" in inl

            # Item edit with FK, search/filter/sort/aria-sort, delete confirm + bulk delete.
            post_form("/admin/items/add", {"title": "Second Task", "status": "done", "priority": "5", "project_id": "1"})
            post_form("/admin/items/add", {"title": "Third Task", "status": "open", "priority": "3", "project_id": ""})
            st, _, it_chg = post_form("/admin/items/1/change", {"title": "Inline Edited", "status": "in_progress", "priority": "2", "project_id": "1", "notes": "n1"})
            assert st == 200 and "Inline Edited" in it_chg and "in_progress" in it_chg
            st, _, it_list = req(base, "GET", "/admin/items?search=Edited&filter_status=in_progress&sort=-priority", opener=opener)
            assert st == 200 and "Inline Edited" in it_list and "Second Task" not in it_list and 'aria-sort="descending"' in it_list
            assert "<script" not in it_list.lower() and "onclick=" not in it_list.lower() and "onchange=" not in it_list.lower()
            st, _, del_conf = req(base, "GET", "/admin/items/2/delete", opener=opener)
            assert st == 200 and "Confirm deletion" in del_conf and "Second Task" in del_conf
            st, _, del_done = post_form("/admin/items/2/delete", {})
            assert st == 200 and "deleted." in del_done
            bulk_body = urllib.parse.urlencode([("csrf_token", csrf), ("action", "delete_selected"), ("selected_ids", "3")]).encode()
            st, _, blk_res = req(base, "POST", "/admin/items/action", bulk_body, form_hdr, opener=opener)
            assert st == 200 and "Deleted 1" in blk_res

            # Admin self-demotion rejected (400); group grants workspace.delete_items to alice.
            st_dem, _, dem_html = post_form("/admin/users/1/change", {"role": "user", "active": "1"})
            assert st_dem == 400 and "cannot remove admin role" in dem_html.lower()
            st_grp, _, grp_html = post_form("/admin/groups", {"name": "deleters"})
            assert st_grp == 200 and "deleters" in grp_html
            grp_perm_body = urllib.parse.urlencode([("csrf_token", csrf), ("name", "deleters"), ("permissions", "workspace.delete_items")]).encode()
            st_gp, _, _ = req(base, "POST", "/admin/groups/1/change", grp_perm_body, form_hdr, opener=opener)
            assert st_gp == 200
            assign_body = urllib.parse.urlencode([("csrf_token", csrf), ("role", "user"), ("active", "1"), ("groups", "1")]).encode()
            st_as, _, _ = req(base, "POST", "/admin/users/2/change", assign_body, form_hdr, opener=opener)
            assert st_as == 200

            cj_a = http.cookiejar.CookieJar()
            op_a = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj_a))
            st, _, a_lg = jreq(base, "POST", "/api/v1/auth/login", {"username": "alice", "password": "alice-pass-99"}, opener=op_a)
            assert st == 200
            st_del_a, _, _ = jreq(base, "DELETE", "/api/v1/items/1", headers={"X-CSRF-Token": a_lg["csrf_token"]}, opener=op_a)
            assert st_del_a == 200

            # Webhook create, edit URL without secret (AAD re-seal), toggle, delete.
            st_wc, _, wc_html = post_form("/admin/webhooks", {"url": "https://hooks.example.com/v1", "secret": "super-secret-key-1234", "events": "*"})
            assert st_wc == 200 and "hooks.example.com/v1" in wc_html
            st_wu, _, wu_html = post_form("/admin/webhooks/1/change", {"url": "https://hooks.example.com/v2", "events": "items.create", "active": "1", "secret": ""})
            assert st_wu == 200 and "hooks.example.com/v2" in wu_html and "saved." in wu_html
            st_wt, _, _ = post_form("/admin/webhooks/1/toggle", {"active": "0"})
            assert st_wt == 200
            st_wd, _, wd_html = post_form("/admin/webhooks/1/delete", {})
            assert st_wd == 200 and "deleted." in wd_html

            # Custom blog app live in Admin and REST API including migrated views:int field.
            st_ba, _, ba_html = post_form("/admin/blog/blog/add", {"title": "First Post", "slug": "first-post", "body": "Hello!", "published": "true", "views": "42"})
            assert st_ba == 200 and "First Post" in ba_html and "42" in ba_html
            st_api_c, _, blog_rec = jreq(base, "POST", "/api/v1/apps/blog/blog", {"title": "API Post", "slug": "api-post", "body": "Body", "published": True, "views": 7}, auth)
            assert st_api_c == 201 and blog_rec["views"] == 7
            bid = blog_rec["id"]
            st_api_p, _, blog_upd = jreq(base, "PATCH", f"/api/v1/apps/blog/blog/{bid}", {"views": 99}, auth)
            assert st_api_p == 200 and blog_upd["views"] == 99 and blog_upd["slug"] == "api-post"
            st_api_l, _, blog_list = jreq(base, "GET", "/api/v1/apps/blog/blog?search=API", headers=auth)
            assert st_api_l == 200 and blog_list["count"] == 1
            st_api_d, _, _ = jreq(base, "DELETE", f"/api/v1/apps/blog/blog/{bid}", headers=auth)
            assert st_api_d == 200

            # Multipart file upload with CSRF check.
            mp_no_csrf = b"--MPBND\r\nContent-Disposition: form-data; name=\"file\"; filename=\"note.txt\"\r\nContent-Type: text/plain\r\n\r\nhello-upload\r\n--MPBND--\r\n"
            st_mp_bad, _, _ = req(base, "POST", "/admin/upload", mp_no_csrf, {"Content-Type": "multipart/form-data; boundary=MPBND"}, opener=opener)
            assert st_mp_bad == 403
            mp_ok = (
                f"--MPBND\r\nContent-Disposition: form-data; name=\"csrf_token\"\r\n\r\n{csrf}\r\n"
                "--MPBND\r\nContent-Disposition: form-data; name=\"file\"; filename=\"note.txt\"\r\nContent-Type: text/plain\r\n\r\nhello-upload\r\n--MPBND--\r\n"
            ).encode()
            st_mp_ok, _, mp_html = req(base, "POST", "/admin/upload", mp_ok, {"Content-Type": "multipart/form-data; boundary=MPBND"}, opener=opener)
            assert st_mp_ok == 200 and "Uploaded" in mp_html
            tenant_dir = os.path.join(media_dir, "tenant-" + hashlib.sha256(b"default").hexdigest())
            saved_files = os.listdir(tenant_dir)
            assert len(saved_files) == 1 and saved_files[0].endswith("_note.txt")
            with open(os.path.join(tenant_dir, saved_files[0]), "rb") as f:
                assert f.read() == b"hello-upload"
        finally:
            proc.terminate()
            proc.wait(timeout=5)


def _ws_client_frame(opcode: int, payload: bytes, mask: bytes = b"\x37\xfa\x21\x3d") -> bytes:
    b0 = 0x80 | (opcode & 0x0F)
    n = len(payload)
    if n < 126:
        hdr = bytes([b0, 0x80 | n])
    else:
        hdr = bytes([b0, 0x80 | 126, (n >> 8) & 0xFF, n & 0xFF])
    masked = bytes(payload[i] ^ mask[i & 3] for i in range(n))
    return hdr + mask + masked


def _ws_read_server_frame(sock: socket.socket, buf: bytearray) -> tuple[int, bytes]:
    while len(buf) < 2:
        chunk = sock.recv(4096)
        assert chunk, "unexpected EOF waiting for WS frame"
        buf.extend(chunk)
    opcode = buf[0] & 0x0F
    masked = (buf[1] & 0x80) != 0
    assert not masked, "server WS frames must be unmasked"
    length = buf[1] & 0x7F
    off = 2
    if length == 126:
        while len(buf) < 4:
            chunk = sock.recv(4096)
            assert chunk
            buf.extend(chunk)
        length = (buf[2] << 8) | buf[3]
        off = 4
    while len(buf) < off + length:
        chunk = sock.recv(4096)
        assert chunk
        buf.extend(chunk)
    payload = bytes(buf[off : off + length])
    del buf[: off + length]
    return opcode, payload


def test_live_websocket_and_sse() -> None:
    import base64

    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "rt.db")
        env = clean_env(
            TRANSFUSION_API_KEY=API_KEY,
            TRANSFUSION_DB_PATH=db_path,
            TRANSFUSION_RATE_LIMIT_BURST="500",
        )
        proc = subprocess.Popen(
            [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", db_path],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            port = wait_port(proc, "http")
            base = f"http://127.0.0.1:{port}"
            ws_key = "dGhlIHNhbXBsZSBub25jZQ=="
            expected_accept = base64.b64encode(
                hashlib.sha1((ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            ).decode()

            # 1) Unauthenticated WS upgrade rejected with 401.
            resp_401 = raw_http(
                port,
                (
                    f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                    f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                    f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {ws_key}\r\n\r\n"
                ).encode(),
            )
            assert resp_401.startswith(b"HTTP/1.1 401")

            # 2) Cross-origin WS upgrade rejected with 403.
            resp_403 = raw_http(
                port,
                (
                    f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                    f"Authorization: Bearer {API_KEY}\r\nOrigin: https://evil.example\r\n"
                    f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                    f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {ws_key}\r\n\r\n"
                ).encode(),
            )
            assert resp_403.startswith(b"HTTP/1.1 403")

            # 3) Authenticated same-origin WS upgrade -> 101, TEXT echo, PING->PONG, CLOSE echo.
            with socket.create_connection(("127.0.0.1", port), timeout=5) as ws:
                ws.sendall(
                    (
                        f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                        f"Authorization: Bearer {API_KEY}\r\nOrigin: http://127.0.0.1:{port}\r\n"
                        f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {ws_key}\r\n\r\n"
                    ).encode()
                )
                buf = bytearray()
                while b"\r\n\r\n" not in buf:
                    chunk = ws.recv(4096)
                    assert chunk
                    buf.extend(chunk)
                sep = buf.index(b"\r\n\r\n") + 4
                hdr_txt = buf[:sep].decode("utf-8")
                del buf[:sep]
                assert hdr_txt.startswith("HTTP/1.1 101 Switching Protocols")
                assert f"Sec-WebSocket-Accept: {expected_accept}" in hdr_txt

                ws.sendall(_ws_client_frame(0x1, b"hello transfusion"))
                op, data = _ws_read_server_frame(ws, buf)
                assert op == 0x1 and data == b"hello transfusion"

                ws.sendall(_ws_client_frame(0x9, b"hb"))
                op, data = _ws_read_server_frame(ws, buf)
                assert op == 0xA and data == b"hb"

                ws.sendall(_ws_client_frame(0x8, b"\x03\xe8bye"))
                op, data = _ws_read_server_frame(ws, buf)
                assert op == 0x8 and data == b"\x03\xe8bye"

            # 4) Unmasked client frame triggers RFC 6455 CLOSE 1002.
            with socket.create_connection(("127.0.0.1", port), timeout=5) as ws:
                ws.sendall(
                    (
                        f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                        f"Authorization: Bearer {API_KEY}\r\n"
                        f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {ws_key}\r\n\r\n"
                    ).encode()
                )
                buf = bytearray()
                while b"\r\n\r\n" not in buf:
                    buf.extend(ws.recv(4096))
                del buf[: buf.index(b"\r\n\r\n") + 4]
                ws.sendall(b"\x81\x02hi")  # unmasked TEXT frame
                op, data = _ws_read_server_frame(ws, buf)
                assert op == 0x8 and data[:2] == b"\x03\xea"  # 1002

            # 5) SSE auth guard + live connected frame + live project mutation push.
            st_sse_401, _, _ = req(base, "GET", "/api/v1/events")
            assert st_sse_401 == 401

            with socket.create_connection(("127.0.0.1", port), timeout=5) as sse:
                sse.sendall(
                    (
                        f"GET /api/v1/events HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                        f"Authorization: Bearer {API_KEY}\r\n\r\n"
                    ).encode()
                )
                data = b""
                while b"event: connected" not in data or b"\n\n" not in data[data.index(b"event: connected") :]:
                    chunk = sse.recv(4096)
                    assert chunk
                    data += chunk
                assert b"HTTP/1.1 200 OK" in data
                assert b"content-type: text/event-stream" in data.lower()
                assert b"cache-control: no-cache, no-transform" in data.lower()

                st_p, _, _ = jreq(
                    base, "POST", "/api/v1/projects",
                    {"name": "Live SSE", "slug": "live-sse", "description": "push"},
                    headers={"Authorization": f"Bearer {API_KEY}"},
                )
                assert st_p == 201

                while b"event: projects.create" not in data:
                    chunk = sse.recv(4096)
                    assert chunk
                    data += chunk
                assert b'"resource":"projects"' in data
        finally:
            proc.terminate()
            proc.wait(timeout=5)
