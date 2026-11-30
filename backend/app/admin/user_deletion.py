"""Atomic account erasure; business documents and audit records are retained."""
import copy
from app.repositories.store import MemoryStore, utcnow
from app.admin.user_policy import UserPolicyError, require_superadmin


class DeletionRejected(ValueError):
    pass


def delete_user(store, user_id, actor_id):
    def execute(find, rows, remove, update, insert):
        try:
            require_superadmin(find("users", {"_id": actor_id}))
        except UserPolicyError as exc:
            raise DeletionRejected(str(exc)) from exc
        target = find("users", {"_id": user_id})
        if not target:
            raise DeletionRejected("User not found")
        if user_id == actor_id:
            raise DeletionRejected("You cannot delete your own account")
        if target.get("role_id") == "superadmin" and len(rows("users", {"role_id": "superadmin", "active": True})) <= 1:
            raise DeletionRejected("The last Superadmin cannot be deleted")
        # Serialize concurrent privileged deletions through a shared write.
        update("users", {"_id": actor_id}, {"last_user_deletion_at": utcnow()})
        for device in rows("devices", {"user_id": user_id}):
            remove("notifications", {"device_id": device["_id"]})
        for collection in ("devices", "auth_sessions", "login_approvals", "login_events", "security_email_outbox", "notifications", "incentive_configurations", "oauth_states", "carts", "cart_items"):
            remove(collection, {"user_id": user_id})
        remove("incentive_configurations", {"recipient_user_id": user_id})
        remove("otp_challenges", {"email": target.get("email")})
        remove("otp_challenges", {"user_id": user_id})
        for row in rows("users", {"manager_id": user_id}):
            update("users", {"_id": row["_id"]}, {"manager_id": None})
        for row in rows("customers", {}):
            assigned = row.get("assigned_user_ids") or []
            if user_id in assigned:
                update("customers", {"_id": row["_id"]}, {"assigned_user_ids": [v for v in assigned if v != user_id]})
        # Original creator IDs remain historical attribution, not live access.
        insert("audit_logs", {"action": "user.permanently_deleted", "actor_user_id": actor_id,
                              "entity_id": user_id, "created_at": utcnow(),
                              "details": {"name": target.get("name"), "role_id": target.get("role_id")}})
        remove("users", {"_id": user_id})

    if isinstance(store, MemoryStore):
        with store._lock:
            snapshot = copy.deepcopy(store._data)
            try:
                def remove(collection, query):
                    for row in store.list(collection, query, limit=1000000)[0]:
                        if not store.delete_one(collection, {"_id": row["_id"]}):
                            raise RuntimeError("Deletion failed")
                execute(store.find_one, lambda c, q: store.list(c, q, limit=1000000)[0],
                        remove, store.update_one, store.insert_one)
            except Exception:
                store._data = snapshot
                raise
    else:
        # MongoDB replica set/sharded transactions are mandatory; no fallback.
        with store.client.start_session() as session:
            def transaction(s):
                execute(lambda c, q: store.db[c].find_one(q, session=s),
                        lambda c, q: list(store.db[c].find(q, session=s)),
                        lambda c, q: store.db[c].delete_many(q, session=s),
                        lambda c, q, v: store.db[c].update_one(q, {"$set": v}, session=s),
                        lambda c, v: store.db[c].insert_one(v, session=s))
            session.with_transaction(transaction)
