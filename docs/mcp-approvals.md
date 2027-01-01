# MCP delete approvals

Set `TRANSFUSION_MCP_REQUIRE_APPROVAL=true` on the server or stdio process to require an approved token for `delete_item` and `delete_project`. The equivalent `transfusion.toml` setting is `mcp_require_approval = true`. The default is `false`, so clients can continue to opt in with `require_approval: true` on individual calls. With the policy enabled, omitting `require_approval` or passing `false` has no effect on enforcement. The policy applies to MCP. REST, GraphQL, and admin CRUD follow their own authorization rules.

1. Inspect the record or preview the delete with `dry_run: true`. A preview leaves the record and token status intact.
2. Call `request_approval` with `action` set to `delete_item` or `delete_project` and `target_id` set to the record's ID as a decimal string. The response contains the approval `id`, a secret `approval_token`, and `status: "pending"`. Requests expire after five minutes by default. The maximum lifetime is one hour.
3. Give the operator the approval ID, action, and target. Keep the token with the requesting client. Use the approval channel for the transport below.
4. Retry the delete with the numeric `id` and the `approval_token` from the original request. A successful delete consumes the token in the same transaction. An identical idempotent retry with the same key may return the saved response and performs no second delete.

## HTTP

With the server policy enabled, an independent admin account in the default tenant approves in `/admin/approvals` or by posting to `/api/v1/approvals/<approval-id>/approve`. The REST approval endpoint accepts an authenticated admin user session with its CSRF token or an admin user's JWT. An API key cannot approve a policy-protected request. An admin who requested the approval cannot approve it using a different session or JWT for the same account. The requesting tenant and principal must submit the token to the exact tool and target. Create policy-protected approvals using MCP `request_approval`.

## Local stdio

Launch the client with `transfusion mcp --stdio --db /path/to/transfusion.db` and keep that process running for the request and delete. The approval is tied to that process and expires independently of it. A new stdio process needs its own approval even when it uses the same database.

After reviewing the request, an operator runs the approval from a separate shell with access to the same database. For approval `42` to delete item `17`, run the following command.

```sh
transfusion mcp approve 42 --action delete_item --target-id 17 --db /path/to/transfusion.db
```

The command checks the approval ID, action, target, pending status, and expiry before recording the approval. Stdio `approve_action` calls and HTTP approval endpoints cannot approve stdio requests. The local command relies on OS access to the database, so keep shell and database-file access under the operator's control when exposing only MCP to a client.
