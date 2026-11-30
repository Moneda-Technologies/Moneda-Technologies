"""Authenticated device management endpoints, registered on the existing blueprint."""
from __future__ import annotations

import hmac
from functools import wraps
from flask import current_app, request, session

from app.api.responses import failure, success
from app.devices.lifecycle import (LifecycleError, Transaction, active_sessions, atomic, audit_event,
    decide_device, effective_limit, end_session, lock_user, notice, policy, reconcile, initialize_user_limit)
from app.devices.service import safe_device
from app.middleware.access import current_user, login_required
from app.repositories.store import utcnow


DEVICE_TYPES = {"Laptop", "Desktop PC", "Mobile phone", "Tablet", "Other", "Custom label"}


def command_payload():
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict) or any(key.startswith("$") or "." in key for key in payload):
        raise LifecycleError("A single security command object is required", 422)
    return payload


def csrf_required(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        token = session.get("csrf_token")
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
        if not token or not hmac.compare_digest(str(token).encode("utf-8"), str(supplied).encode("utf-8")):
            return failure("Reload Moneda before submitting this security action", status=403, error="csrf_required")
        return handler(*args, **kwargs)
    return wrapped


def require_manager(target_id):
    actor = current_user() or {}
    if str(actor.get("_id")) != target_id and actor.get("role_id") != "superadmin":
        raise LifecycleError("Only Superadmins can manage another user's devices", 403)
    return actor


def register_routes(bp):
    @bp.errorhandler(LifecycleError)
    def lifecycle_error(exc):
        return failure(str(exc), status=exc.status, error="device_lifecycle_conflict")

    @bp.get("/device-management")
    @login_required
    def device_management():
        actor = current_user()
        target_id = str(request.args.get("user_id") or actor["_id"])
        require_manager(target_id)
        store = current_app.extensions["store"]
        tx = Transaction(store)
        target = tx.find("users", {"_id": target_id})
        if not target:
            raise LifecycleError("User not found", 404)
        if "device_limit" not in target:
            target = atomic(store, lambda tx: initialize_user_limit(tx, tx.find("users", {"_id": target_id})))
        rows = tx.rows("devices", {"user_id": target_id})
        sessions = active_sessions(tx, target_id)
        active_ids = {row["device_id"] for row in sessions}
        items = []
        can_view_gps = actor.get("role_id") in {"admin", "superadmin"}
        for device in rows:
            value = safe_device(device, current_session=device["_id"] == session.get("device_id"), include_public_ip=True)
            if not can_view_gps:
                value.pop("location_report", None)
                for entry in value.get("history", []):
                    entry.pop("location_report", None)
            value["active"] = device["_id"] in active_ids
            value["sessions"] = [{key: row.get(key) for key in ("_id", "created_at", "activated_at", "last_activity_at", "expires_at")}
                for row in sessions if row["device_id"] == device["_id"]]
            value["session_history"] = [{key: row.get(key) for key in ("_id", "state", "created_at", "activated_at", "expires_at", "ended_at", "end_reason", "ended_by", "replacement_session_id", "replacement_device_id")}
                for row in tx.rows("auth_sessions", {"user_id": target_id, "device_id": device["_id"]})]
            value["login_events"] = []
            for event in tx.rows("login_events", {"user_id": target_id, "device_id": device["_id"]}):
                from app.auth.login_location import retained_location
                value["login_events"].append({key: event.get(key) for key in ("_id", "login_timestamp", "created_at", "ip_address", "public_ip", "browser_name", "os_name", "approval_result")})
                if can_view_gps:
                    value["login_events"][-1]["location_report"] = retained_location(event["_id"], target_id, device["_id"])
            items.append(value)
        settings = policy(tx)
        users = tx.rows("users", {}) if actor.get("role_id") == "superadmin" else [target]
        return success({"items": items, "can_view_gps": can_view_gps, "active_count": len(active_ids), "limit": effective_limit(target),
            "policy": settings,
            "user": {key: target.get(key) for key in ("_id", "name", "email", "role_id", "device_limit")},
            "users": [{key: user.get(key) for key in ("_id", "name", "email", "role_id")} for user in users],
            "csrf_token": session.get("csrf_token"), "current_session_id": session.get("auth_session_id")})

    @bp.post("/device-management/<user_id>/<device_id>/decision")
    @login_required
    @csrf_required
    def device_decision(user_id, device_id):
        payload = command_payload()
        actor = current_user()
        updated = decide_device(user_id, device_id, str(actor["_id"]), str(payload.get("action") or ""), str(payload.get("reason") or "").strip()[:500], payload.get("approval_id"))
        return success(safe_device(updated, include_public_ip=True), "Device decision recorded")

    @bp.post("/device-management/<user_id>/sessions/revoke")
    @login_required
    @csrf_required
    def session_revoke(user_id):
        actor = require_manager(user_id)
        payload = command_payload()
        if payload.get("all") is True and payload.get("confirmed") is not True:
            raise LifecycleError("Confirm signing out all sessions", 422)
        selected = payload.get("session_id")
        if not selected and payload.get("all") is not True:
            raise LifecycleError("Choose a session", 422)
        def execute(tx):
            lock_user(tx, user_id)
            if actor["_id"] != user_id:
                fresh_actor = tx.find("users", {"_id": actor["_id"], "role_id": "superadmin", "active": True})
                if not fresh_actor:
                    raise LifecycleError("Superadmin authorization changed", 403)
                tx.update("users", {"_id": actor["_id"]}, {"device_admin_action_at": utcnow()})
            rows = tx.rows("auth_sessions", {"user_id": user_id})
            if selected and not any(row["_id"] == selected for row in rows):
                raise LifecycleError("Session not found", 404)
            for row in rows:
                if payload.get("all") is True or row["_id"] == selected:
                    end_session(tx, row, "logout" if actor["_id"] == user_id else "administrator_revoked", actor["_id"])
        atomic(current_app.extensions["store"], execute)
        return success(message="Sessions signed out")

    @bp.patch("/device-management/<user_id>/<device_id>/label")
    @login_required
    @csrf_required
    def device_label(user_id, device_id):
        actor = require_manager(user_id)
        payload = command_payload()
        name = payload.get("device_display_name", "")
        kind = payload.get("declared_device_type", "Other")
        if not isinstance(name, str) or len(name) > 80 or not isinstance(kind, str) or kind not in DEVICE_TYPES:
            raise LifecycleError("Choose a device type and a name of at most 80 characters", 422)
        def execute(tx):
            lock_user(tx, user_id)
            if actor["_id"] != user_id:
                if not tx.find("users", {"_id": actor["_id"], "active": True, "role_id": "superadmin"}):
                    raise LifecycleError("Superadmin authorization changed", 403)
                tx.update("users", {"_id": actor["_id"]}, {"device_admin_action_at": utcnow()})
            device = tx.find("devices", {"user_id": user_id, "device_ref": device_id})
            if not device:
                raise LifecycleError("Device not found", 404)
            tx.update("devices", {"_id": device["_id"]}, {"device_display_name": name.strip(), "declared_device_type": kind})
            audit_event(tx, "DEVICE_LABEL_CHANGED", user_id, actor["_id"], device_id=device["_id"])
        atomic(current_app.extensions["store"], execute)
        return success(message="Device label updated")

    @bp.post("/device-management/policy")
    @login_required
    @csrf_required
    def device_policy():
        actor = current_user()
        if actor.get("role_id") != "superadmin":
            raise LifecycleError("Only Superadmins can change device limits", 403)
        payload = command_payload()
        target_id = str(payload.get("user_id") or "")
        if not target_id:
            raise LifecycleError("Choose a user; role-based default changes are no longer supported", 422)
        if target_id == actor["_id"]:
            raise LifecycleError("You cannot change your own device limit", 403)
        value = payload.get("device_limit", payload.get("limit"))
        if type(value) is not int or not 1 <= value <= 5:
            raise LifecycleError("Device limits must be integers from 1 to 5", 422)
        def execute(tx):
            fresh_actor = lock_user(tx, actor["_id"])
            if fresh_actor.get("role_id") != "superadmin":
                raise LifecycleError("Superadmin authorization changed", 403)
            user = lock_user(tx, target_id, require_active=False)
            previous = effective_limit(user)
            active = active_sessions(tx, target_id)
            if len(active) > value and payload.get("confirmed") is not True:
                raise LifecycleError("Confirm this decrease: excess older active sessions will be signed out", 422)
            tx.update("users", {"_id": target_id}, {"device_limit": value})
            user["device_limit"] = value
            affected = reconcile(tx, user, actor_id=actor["_id"])
            audit_event(tx, "DEVICE_LIMIT_CHANGED", target_id, actor["_id"], old_limit=previous, new_limit=value, affected_session_ids=affected)
            notice(tx, target_id, f"limit:{utcnow().isoformat()}", "Your device limit changed", message=f"Your concurrent device limit is now {value}." + (f" {len(affected)} older session(s) were signed out." if affected else ""))
            return {"user_id": target_id, "device_limit": value, "previous_limit": previous, "affected_session_ids": affected}
        result = atomic(current_app.extensions["store"], execute)
        return success(result, "Individual device limit updated")
