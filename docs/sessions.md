# Session data and user profiles

Schema v8 adds separate tables for application session data and optional user profiles. Migrating from v7 preserves existing users and sessions. Rolling back to v7 drops the new tables and their contents.

## Session data

Stateful views receive `RouteViewContext.session` when the request authenticated with a session cookie. Use the bag to store string values for that browser session.

```blood
if ctx.session is .Some(session) {
    let saved = session.get(mut db, "cart") ?? .None
    let _ = session.set(mut db, "cart", "item-42")
}
```

Use `remove(mut db, key)` to delete one value and `clear(mut db)` to remove all application data while keeping the session active. Each session can store 64 keys of up to 128 bytes and values of up to 4096 bytes. Sessions for the same user are independent. Session expiry, logout, password changes, and deactivation remove the associated data when the session is deleted.

## User profiles

`get_user_profile(mut db, user_id)` returns an email address, first and last names, and an optional Unix timestamp for the last completed session or JWT login. `update_user_profile(mut db, user_id, email, first_name, last_name)` changes the editable profile fields. Pass an empty string to clear a field. Check that the caller is authorized to edit the target profile when exposing these helpers through a view.
