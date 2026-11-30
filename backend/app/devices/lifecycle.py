"""Authoritative device/session lifecycle. All slot changes share a transaction.

The user document is the per-account Mongo write-conflict boundary. Individual
limit changes serialize against activation in every worker through that record.
No in-process lock is used as a production concurrency guarantee.
"""
from __future__ import annotations

import copy
import hashlib
import secrets
from uuid import uuid4

from flask import current_app, session
from pymongo import ReturnDocument

from app.repositories.store import MemoryStore, ensure_utc, utcnow


class LifecycleError(ValueError):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def password_marker(user):
    # Detect password changes without copying password hashes into history.
    return hashlib.sha256(str(user.get("password_hash") or "").encode("utf-8")).hexdigest()


class Transaction:
    def __init__(self, store, mongo_session=None):
        self.store, self.session = store, mongo_session

    def find(self, collection, query):
        if self.session is None:
            return self.store.find_one(collection, query)
        return self.store.db[collection].find_one(query, session=self.session)

    def rows(self, collection, query):
        if self.session is None:
            return self.store.list(collection, query, limit=1_000_000)[0]
        return list(self.store.db[collection].find(query, session=self.session))

    def update(self, collection, query, changes):
        if self.session is None:
            return self.store.update_one(collection, query, changes)
        return self.store.db[collection].find_one_and_update(
            query, {"$set": {**changes, "updated_at": utcnow()}},
            return_document=ReturnDocument.AFTER, session=self.session)

    def insert(self, collection, values):
        values = {"_id": str(uuid4()), "created_at": utcnow(), **values}
        if self.session is None:
            return self.store.insert_one(collection, values)
        self.store.db[collection].insert_one(values, session=self.session)
        return values


def atomic(store, operation):
    if isinstance(store, MemoryStore):
        with store._lock:
            snapshot = copy.deepcopy(store._data)
            try:
                return operation(Transaction(store))
            except Exception:
                store._data = snapshot
                raise
    with store.client.start_session() as mongo_session:
        return mongo_session.with_transaction(lambda s: operation(Transaction(store, s)))


def policy(tx):
    return {"minimum": 1, "maximum": 5, "source": "users.device_limit"}


def effective_limit(user, settings=None):
    value = user.get("device_limit")
    if type(value) is not int or not 1 <= value <= 5:
        raise LifecycleError("An individual device limit from 1 to 5 must be initialized for this account", 409)
    return value


def initialize_user_limit(tx, user):
    """Initialization only: once present, the stored value is never recomputed."""
    if "device_limit" in user:
        effective_limit(user)
        return user
    legacy = user.get("concurrent_device_limit")
    value = legacy if type(legacy) is int and 1 <= legacy <= 5 else 2 if user.get("role_id") == "superadmin" else 1
    updated = tx.update("users", {"_id": user["_id"], "device_limit": {"$exists": False}}, {"device_limit": value})
    return updated or tx.find("users", {"_id": user["_id"]})


def lock_user(tx, user_id, *, require_active=True):
    user = tx.find("users", {"_id": user_id, **({"active": True} if require_active else {})})
    if not user:
        raise LifecycleError("Active user not found", 404)
    # Distinct values guarantee actual writes even within one clock tick.
    tx.update("users", {"_id": user_id}, {"device_lifecycle_revision": secrets.token_hex(16)})
    return initialize_user_limit(tx, user)


def audit_event(tx, action, user_id, actor_id=None, **metadata):
    now = utcnow()
    tx.insert("audit_logs", {"action": action, "entity": "device", "entity_type": "device",
        "entity_id": metadata.get("device_id") or user_id, "user_id": actor_id,
        "timestamp": now, "metadata": {"target_user_id": user_id, "actor_user_id": actor_id, **metadata}})


def notice(tx, user_id, event_key, title, *, device=None, message="", kind="device_session"):
    query = {"user_id": user_id, "device_event_key": event_key}
    if tx.find("notifications", query):
        return
    tx.insert("notifications", {**query, "type": kind, "title": title, "message": message,
        "read": False, "target_user_id": (device or {}).get("user_id", user_id),
        "device_id": (device or {}).get("device_ref"), "href": "/login-devices" if device else "/my-devices"})


def end_session(tx, row, reason, actor_id=None, replacement=None):
    if row.get("state") not in {"active", "pending", "blocked"}:
        return
    now = utcnow()
    state = "blocked" if reason == "device_denied" and row.get("state") == "pending" else "logged_out" if reason == "logout" else "revoked"
    tx.update("auth_sessions", {"_id": row["_id"]}, {"state": state,
        "ended_at": now, "end_reason": reason, "ended_by": actor_id,
        "replacement_session_id": (replacement or {}).get("_id"),
        "replacement_device_id": (replacement or {}).get("device_id")})
    audit_event(tx, "DEVICE_SESSION_TERMINATED", row["user_id"], actor_id,
        device_id=row["device_id"], session_id=row["_id"], reason=reason,
        replacement_session_id=(replacement or {}).get("_id"), replacement_device_id=(replacement or {}).get("device_id"))
    device = tx.find("devices", {"_id": row["device_id"], "user_id": row["user_id"]}) or {}
    history = [*(device.get("device_history") or []), {"action": "SESSION_LOGGED_OUT" if reason == "logout" else "SESSION_REVOKED",
        "timestamp": now, "session_id": row["_id"], "actor_user_id": actor_id, "reason": reason,
        "replacement_session_id": (replacement or {}).get("_id"), "replacement_device_id": (replacement or {}).get("device_id")}]
    tx.update("devices", {"_id": row["device_id"]}, {"device_history": history})
    if reason != "reauthenticated":
        notice(tx, row["user_id"], f"session-ended:{row['_id']}", "Moneda session signed out", device=device,
            message="A newer device was activated; this session was replaced." if replacement else reason)


def active_sessions(tx, user_id):
    now = utcnow()
    user = tx.find("users", {"_id": user_id, "active": True})
    if not user:
        return []
    return [row for row in tx.rows("auth_sessions", {"user_id": user_id, "state": "active"})
        if ensure_utc(row.get("expires_at")) and ensure_utc(row["expires_at"]) > now
        and row.get("password_snapshot") == password_marker(user)
        and (tx.find("devices", {"_id": row["device_id"], "user_id": user_id}) or {}).get("device_status") == "approved"]


def reconcile(tx, user, newest=None, actor_id=None):
    limit = effective_limit(user)
    rows = active_sessions(tx, user["_id"])
    # Device slots, not browser tabs. Reauthentication replaces earlier sessions
    # for that credential; approval time determines replacement order.
    rows.sort(key=lambda row: (str(row.get("activated_at") or row.get("created_at")), row["_id"]), reverse=True)
    if newest:
        rows.sort(key=lambda row: row["device_id"] == newest["device_id"], reverse=True)
    kept = set()
    affected = []
    for row in rows:
        if row["device_id"] in kept or len(kept) >= limit:
            end_session(tx, row, "device_limit_replaced", actor_id, newest)
            affected.append(row["_id"])
        else:
            kept.add(row["device_id"])
            tx.update("auth_sessions", {"_id": row["_id"]}, {"role_snapshot": user.get("role_id")})
    return affected


def create_session(user, device):
    store = current_app.extensions["store"]
    session_id = secrets.token_urlsafe(32)
    def execute(tx):
        fresh = lock_user(tx, str(user["_id"]))
        saved = tx.find("devices", {"_id": device["_id"], "user_id": user["_id"]})
        if not saved:
            raise LifecycleError("Device no longer exists")
        state = "active" if saved.get("device_status") == "approved" else "pending"
        if saved.get("device_status") in {"denied", "revoked"}:
            state = "blocked"
        # An Admin's exemption applies only to the original registered device.
        if saved.get("device_status") == "pending":
            first_id = fresh.get("admin_first_device_id")
            if fresh.get("role_id") == "admin" and not first_id:
                first = sorted(tx.rows("devices", {"user_id": user["_id"]}), key=lambda d: (str(d.get("registered_at") or d.get("created_at") or ""), d["_id"]))
                first_id = first[0]["_id"] if first else None
                tx.update("users", {"_id": fresh["_id"]}, {"admin_first_device_id": first_id})
            manual = saved.get("approval_manual_required") or saved.get("reinstated_at") or any(
                event.get("action") in {"DEVICE_DENIED", "DEVICE_REVOKED"} for event in saved.get("device_history") or [])
            exempt = not manual and (fresh.get("role_id") == "superadmin" or (fresh.get("role_id") == "admin" and first_id == saved["_id"]))
            if exempt:
                saved = tx.update("devices", {"_id": saved["_id"], "device_status": "pending"}, {
                    "device_status": "approved", "approval_state": "approved", "approval_required": False,
                    "approved_at": utcnow(), "approved_by_name": "Role policy",
                    "device_history": [*(saved.get("device_history") or []), {"action": "DEVICE_AUTOMATICALLY_APPROVED",
                        "timestamp": utcnow(), "actor_user_id": None, "reason": "Role policy",
                        "previous_status": "pending", "new_status": "approved"}]})
                state = "active"
                audit_event(tx, "DEVICE_AUTOMATICALLY_APPROVED", fresh["_id"], device_id=saved["_id"])
                notice(tx, fresh["_id"], f"automatic:{saved['_id']}", "Moneda device approved", device=saved,
                    message="Approved under the account's role policy.")
        now = utcnow()
        row = tx.insert("auth_sessions", {"_id": session_id, "user_id": fresh["_id"], "device_id": device["_id"],
            "login_event_id": device.get("latest_login_event_id"),
            "state": state, "activated_at": now if state == "active" else None,
            "expires_at": now + current_app.permanent_session_lifetime,
            "last_activity_at": now, "role_snapshot": fresh.get("role_id"),
            "password_snapshot": password_marker(fresh), "csrf_token": secrets.token_urlsafe(32)})
        tx.update("login_events", {"_id": device.get("latest_login_event_id"), "user_id": fresh["_id"], "device_id": device["_id"]},
            {"status": saved.get("device_status"), "session_id": row["_id"]})
        tx.update("devices", {"_id": device["_id"]}, {"last_login_result": saved.get("device_status")})
        for old in tx.rows("auth_sessions", {"user_id": fresh["_id"], "device_id": device["_id"]}):
            if old["_id"] != row["_id"] and old.get("state") in {"active", "pending", "blocked"}:
                end_session(tx, old, "reauthenticated", replacement=row)
        if state == "active":
            reconcile(tx, fresh, row)
        return row, saved
    row, saved = atomic(store, execute)
    session["auth_session_id"] = row["_id"]
    session["csrf_token"] = row["csrf_token"]
    return saved


def validated_session(user):
    row = current_app.extensions["store"].find_one("auth_sessions", {
        "_id": session.get("auth_session_id"), "user_id": user["_id"], "device_id": session.get("device_id")})
    if not row or row.get("state") not in {"active", "pending", "blocked"}:
        return None
    store = current_app.extensions["store"]
    device = store.find_one("devices", {"_id": row.get("device_id"), "user_id": user["_id"]})
    if not device or not device.get("token_hash") or store.count("devices", {"user_id": user["_id"], "token_hash": device["token_hash"]}) != 1:
        return None
    expires = ensure_utc(row.get("expires_at"))
    if not expires or expires <= utcnow() or row.get("password_snapshot") != password_marker(user):
        return None
    if row.get("role_snapshot") != user.get("role_id"):
        def execute(tx):
            fresh = lock_user(tx, user["_id"])
            reconcile(tx, fresh)
            tx.update("auth_sessions", {"_id": row["_id"]}, {"role_snapshot": fresh.get("role_id")})
        atomic(current_app.extensions["store"], execute)
        row = current_app.extensions["store"].find_one("auth_sessions", {"_id": row["_id"]})
        if row.get("state") not in {"active", "pending", "blocked"}:
            return None
    return row


def revoke_session(user_id, session_id, actor_id, reason="logout"):
    def execute(tx):
        actor = tx.find("users", {"_id": actor_id, "active": True})
        if not actor or (actor_id != user_id and actor.get("role_id") != "superadmin"):
            raise LifecycleError("You cannot revoke another user's session", 403)
        lock_user(tx, user_id)
        row = tx.find("auth_sessions", {"_id": session_id, "user_id": user_id})
        if not row:
            raise LifecycleError("Session not found", 404)
        end_session(tx, row, reason, actor_id)
    atomic(current_app.extensions["store"], execute)


def decide_device(user_id, device_id, actor_id, action, reason="", approval_id=None):
    reason = str(reason or "").strip()[:500]
    def execute(tx):
        actor = tx.find("users", {"_id": actor_id, "active": True})
        if not actor or actor.get("role_id") != "superadmin":
            raise LifecycleError("Only active Superadmins can decide device access", 403)
        if actor_id == user_id and action in {"approve", "deny"}:
            raise LifecycleError("You cannot approve or deny your own device", 403)
        tx.update("users", {"_id": actor_id}, {"device_decision_revision": secrets.token_hex(16)})
        user = lock_user(tx, user_id)
        device = tx.find("devices", {"user_id": user_id, "device_ref": device_id}) or tx.find("devices", {"user_id": user_id, "_id": device_id})
        if not device:
            raise LifecycleError("Device not found", 404)
        expected = {"approve": {"pending"}, "deny": {"pending"}, "revoke": {"approved"}, "reinstate": {"denied", "revoked"}}
        if action not in expected or device.get("device_status") not in expected[action]:
            raise LifecycleError("This device decision is no longer available")
        if action in {"revoke", "reinstate"} and not reason:
            raise LifecycleError("A reason is required", 422)
        now = utcnow()
        approvals = tx.rows("login_approvals", {"user_id": user_id, "device_id": device["_id"], "status": "pending"})
        if action in {"approve", "deny"}:
            valid = [a for a in approvals if ensure_utc(a.get("expires_at")) and ensure_utc(a["expires_at"]) > now
                and tx.find("auth_sessions", {"_id": a.get("session_id"), "user_id": user_id,
                    "device_id": device["_id"], "state": "pending", "expires_at": {"$gt": now}})]
            if approval_id and not any(a["_id"] == approval_id for a in valid):
                raise LifecycleError("This pending request expired or has already been processed", 410)
            if not valid:
                raise LifecycleError("No current pending login request exists", 410)
        target = {"approve": "approved", "deny": "denied", "revoke": "revoked", "reinstate": "pending"}[action]
        changes = {"device_status": target, "approval_state": "declined" if target == "denied" else target,
            "approval_required": target == "pending", "previous_status": device.get("device_status"), "new_status": target,
            "device_history": [*(device.get("device_history") or []), {"action": f"DEVICE_{target.upper()}",
                "timestamp": now, "actor_user_id": actor_id, "reason": reason, "previous_status": device.get("device_status"), "new_status": target}]}
        prefix = {"approve": "approved", "deny": "denied", "revoke": "revoked", "reinstate": "reinstated"}[action]
        changes.update({f"{prefix}_at": now, f"{prefix}_by": actor_id, f"{prefix}_by_name": actor.get("name") or actor.get("username")})
        if action == "deny": changes["denial_reason"] = reason
        if action == "revoke": changes["revoke_reason"] = reason
        if action == "reinstate": changes["reinstatement_reason"] = reason
        if action == "reinstate": changes["approval_manual_required"] = True
        if action == "approve": changes["approval_manual_required"] = False
        if action == "reinstate":
            changes["device_history"][-1]["action"] = "DEVICE_REINSTATED"
        updated = tx.update("devices", {"_id": device["_id"], "device_status": device["device_status"]}, changes)
        if not updated:
            raise LifecycleError("Another administrator already decided this request")
        for approval in approvals:
            applicable = approval["_id"] in {a["_id"] for a in valid} if action in {"approve", "deny"} else False
            tx.update("login_approvals", {"_id": approval["_id"]}, {"status": "approved" if action == "approve" and applicable else "declined" if action == "deny" and applicable else "expired",
                "decided_at": now, "decided_by_user_id": actor_id, "reason": reason})
            tx.update("login_events", {"_id": approval.get("login_event_id"), "user_id": user_id, "device_id": device["_id"]}, {"approval_result": target if applicable else "expired", "approval_decided_at": now})
        pending = tx.rows("auth_sessions", {"user_id": user_id, "device_id": device["_id"], "state": "pending"})
        pending = [r for r in pending if ensure_utc(r.get("expires_at")) and ensure_utc(r["expires_at"]) > now]
        if action == "approve" and pending:
            newest = max(pending, key=lambda r: (str(r["created_at"]), r["_id"]))
            newest = tx.update("auth_sessions", {"_id": newest["_id"]}, {"state": "active", "activated_at": now})
            reconcile(tx, user, newest, actor_id)
        elif action in {"deny", "revoke"}:
            for row in tx.rows("auth_sessions", {"user_id": user_id, "device_id": device["_id"]}):
                end_session(tx, row, f"device_{target}", actor_id)
        audit_event(tx, f"DEVICE_{target.upper()}", user_id, actor_id, device_id=device["_id"],
            previous_status=device["device_status"], new_status=target, reason=reason)
        notice(tx, user_id, f"decision:{device['_id']}:{now.isoformat()}", f"Moneda device {target}", device=updated, message=reason)
        for admin in tx.rows("users", {"role_id": "superadmin", "active": True}):
            notice(tx, admin["_id"], f"decision:{device['_id']}:{now.isoformat()}", f"Moneda device {target} — {user.get('name') or 'User'}", device=updated, message=reason)
        return updated
    return atomic(current_app.extensions["store"], execute)
