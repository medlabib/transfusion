"""Exercise the native MCP approval workflows over HTTP and stdio."""

import http.cookiejar
import json
import select
import sqlite3
import subprocess
import urllib.request
from contextlib import contextmanager

from test_e2e import API_KEY, BIN, clean_env, jreq, wait_port


def tool_call(name, /, **arguments):
    return {
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }


def tool_result(reply):
    assert reply["result"]["isError"] is False, reply
    return reply["result"]["structuredContent"]


@contextmanager
def stdio_client(tmp_path, env, db):
    with subprocess.Popen(
        [str(BIN), "mcp", "--stdio", "--db", str(db)],
        cwd=tmp_path, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, bufsize=0,
    ) as proc:
        def call(name, /, **arguments):
            proc.stdin.write(json.dumps(tool_call(name, **arguments)).encode() + b"\n")
            ready, _, _ = select.select([proc.stdout], [], [], 5)
            assert ready, "stdio tool call timed out"
            return json.loads(proc.stdout.readline())

        try:
            yield call
        finally:
            proc.stdin.close()
            if proc.wait(timeout=5) != 0:
                raise AssertionError(proc.stderr.read().decode())


def test_stdio_mcp_policy_requires_out_of_band_approval(tmp_path):
    env = clean_env(TRANSFUSION_MCP_REQUIRE_APPROVAL="true")
    db = tmp_path / "stdio.db"

    def approve(approval_id, action, target):
        return subprocess.run(
            [str(BIN), "mcp", "approve", str(approval_id), "--action", action,
             "--target-id", str(target), "--db", str(db)],
            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=5,
        )

    with stdio_client(tmp_path, env, db) as call:
        item = tool_result(call("create_item", title="Protect this item", idempotency_key="create-key"))["id"]
        project = tool_result(call("create_project", name="Protect this project", slug="safe"))["id"]
        assert "approval_token required" in call("delete_item", id=item)["error"]["message"]
        assert "approval_token required" in call("delete_project", id=project, require_approval=False)["error"]["message"]
        tool_result(call("delete_item", id=item, dry_run=True))
        assert tool_result(call("get_item", id=item))["id"] == item
        approval = tool_result(call("request_approval", action="delete_item", target_id=str(item)))
        token, aid = approval["approval_token"], approval["id"]
        assert approval["status"] == "pending"
        assert "local mcp approve" in call("approve_action", approval_id=aid)["error"]["message"]
        assert call("delete_item", id=item, approval_token=token)["error"]["code"] == -32003
        assert approve(aid, "delete_item", item + 1).returncode != 0
        assert approve(aid, "delete_project", item).returncode != 0
        granted = approve(aid, "delete_item", item)
        assert granted.returncode == 0, granted.stderr
        assert approve(aid, "delete_item", item).returncode != 0

        with stdio_client(tmp_path, env, db) as other_call:
            assert other_call("delete_item", id=item, approval_token=token)["error"]["code"] == -32003

        assert call("delete_project", id=project, approval_token=token)["error"]["code"] == -32003
        tool_result(call("delete_item", id=item, dry_run=True, approval_token=token))
        conflict = call("delete_item", id=item, approval_token=token, idempotency_key="create-key")
        assert "idempotency_conflict" in json.dumps(conflict)
        deleted = call("delete_item", id=item, approval_token=token, idempotency_key="one-delete")
        tool_result(deleted)
        assert call("delete_item", id=item, approval_token=token, idempotency_key="one-delete") == deleted
        assert call("delete_item", id=item, approval_token=token, idempotency_key="fresh")["error"]["code"] == -32003
        assert call("get_item", id=item)["result"]["isError"] is True

        expired = tool_result(call("request_approval", action="delete_project", target_id=str(project)))
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE transfusion_approvals SET expires_at = 0 WHERE id = ?", (expired["id"],))
        assert approve(expired["id"], "delete_project", project).returncode != 0
        assert call("delete_project", id=project, approval_token=expired["approval_token"])["error"]["code"] == -32003
        assert tool_result(call("get_project", id=project))["id"] == project


def test_http_mcp_policy_binds_approval_to_requester_tenant_and_action(tmp_path):
    env = clean_env(TRANSFUSION_API_KEY=API_KEY, TRANSFUSION_MCP_REQUIRE_APPROVAL="true")
    db = tmp_path / "http.db"
    password = "approval-test-password"
    for username in ("requester", "approver"):
        subprocess.run(
            [str(BIN), "createsuperuser", "--username", username, "--password", password, "--db", str(db)],
            cwd=tmp_path, env=env, check=True, capture_output=True, timeout=5,
        )
    with subprocess.Popen(
        [str(BIN), "serve", "--host", "127.0.0.1", "--port", "0", "--db", str(db)],
        cwd=tmp_path, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as proc:
        try:
            base = f"http://127.0.0.1:{wait_port(proc)}"

            def sign_in(username):
                opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
                status, _, body = jreq(base, "POST", "/api/v1/auth/login", {"username": username, "password": password}, opener=opener)
                assert status == 200, body
                return {"opener": opener, "headers": {"X-CSRF-Token": body["csrf_token"]}}

            requester, approver = sign_in("requester"), sign_in("approver")

            def call(auth, name, /, **arguments):
                status, _, body = jreq(base, "POST", "/mcp", tool_call(name, **arguments), **auth)
                assert status == 200, body
                return body

            def key_auth(name, tenant):
                status, _, key = jreq(base, "POST", "/api/v1/api-keys", {
                    "name": name, "role": "admin", "scopes": "read,write,delete,mcp,admin", "tenant_id": tenant,
                }, **requester)
                assert status == 201, key
                return {"headers": {"Authorization": f"Bearer {key['api_key']}"}}

            credential = key_auth("admin-key", "default")
            foreign = key_auth("foreign-admin-key", "other")
            project = tool_result(call(requester, "create_project", name="Protected", slug="protected"))["id"]
            assert call(requester, "delete_project", id=project, require_approval=False)["error"]["code"] == -32003
            status, _, legacy_approval = jreq(base, "POST", "/api/v1/approvals", {
                "action": "delete_project", "target_id": str(project),
            }, **requester)
            assert status == 201, legacy_approval
            assert jreq(base, "POST", f"/api/v1/approvals/{legacy_approval['id']}/approve", {}, **requester)[0] == 200
            assert call(requester, "delete_project", id=project, approval_token=legacy_approval["approval_token"])["error"]["code"] == -32003
            approval = tool_result(call(requester, "request_approval", action="delete_project", target_id=str(project)))
            token = approval["approval_token"]
            approval_path = f"/api/v1/approvals/{approval['id']}/approve"
            assert call(requester, "approve_action", approval_id=approval["id"])["error"]["code"] == -32003
            assert jreq(base, "POST", approval_path, {}, **requester)[0] == 404
            assert jreq(base, "POST", approval_path, {}, **credential)[0] == 404
            assert jreq(base, "POST", approval_path, {}, **foreign)[0] == 403
            assert call(requester, "delete_project", id=project, approval_token=token)["error"]["code"] == -32003
            assert jreq(base, "POST", approval_path, {}, **approver)[0] == 200

            assert call(approver, "delete_project", id=project, approval_token=token)["error"]["code"] == -32003
            assert call(foreign, "delete_project", id=project, approval_token=token)["error"]["code"] == -32003
            assert call(requester, "delete_item", id=project, approval_token=token)["error"]["code"] == -32003
            assert call(requester, "delete_project", id=project + 1, approval_token=token)["error"]["code"] == -32003
            tool_result(call(requester, "delete_project", id=project, approval_token=token))
            assert call(requester, "delete_project", id=project, approval_token=token)["error"]["code"] == -32003
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
