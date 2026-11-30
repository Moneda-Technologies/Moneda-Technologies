from __future__ import annotations

import hashlib
from functools import wraps
from html import escape

from flask import Blueprint, current_app, request

from app.api.responses import failure, success
from app.devices.service import APPROVAL_EXPIRED, APPROVAL_PENDING, APPROVED, PENDING, safe_device
from app.middleware.access import current_user
from app.repositories.store import ensure_utc, utcnow


bp = Blueprint("devices", __name__, url_prefix="/api")
from app.devices.management import command_payload, csrf_required, register_routes
register_routes(bp)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _lookup(token: str) -> dict | None:
    """Resolve a bearer token to its isolated approval and device records."""
    if not token or len(token) > 256:
        return None
    store = current_app.extensions["store"]
    approval = store.find_one("login_approvals", {"token_hash": _hash(token)})
    if approval:
        device = store.find_one("devices", {"_id": approval.get("device_id"), "user_id": approval.get("user_id")}) or {}
        if not device:
            return None
        expires = ensure_utc(approval.get("expires_at"))
        # Link visits (including mail scanners) are read-only. Expiration is
        # not an administrative rejection and must never deny the device.
        if not expires or expires <= utcnow():
            approval = {**approval, "status": APPROVAL_EXPIRED}
        return {"approval": approval, "device": device}
    device = store.find_one("devices", {"approval_token_hash": _hash(token)})
    if device:
        expires = ensure_utc(device.get("approval_token_expires_at"))
        if not expires or expires <= utcnow():
            return None
    return {"approval": None, "device": device} if device else None


def _html(title: str, body: str, status: int = 200):
    markup = ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
              "<title>Moneda Technologies</title><style>body{font-family:Arial,sans-serif;background:#f3f4f2;display:grid;place-items:center;min-height:100vh;margin:0}"
              "main{background:#fff;padding:36px;max-width:560px;border-radius:16px;box-shadow:0 16px 48px #0001}h1{font-size:24px}"
              "button{padding:12px 20px;border:0;border-radius:8px;background:#16865b;color:#fff;font-weight:700;cursor:pointer;margin-right:8px}"
              "button[name=action][value=deny]{background:#b42318}small{color:#666}</style></head><body><main>"
              "<div style='letter-spacing:.14em;font-weight:700;color:#666'>MONEDA TECHNOLOGIES</div>" + body + "</main></body></html>")
    return markup, status, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}


def csrf_required_for_post(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        if request.method == "POST":
            if not current_user():
                return failure("Sign in as a Superadmin to decide this request", status=401)
            from app.devices.service import enforce_device_access
            blocked = enforce_device_access(current_user())
            if blocked is not None:
                return blocked
            return csrf_required(handler)(*args, **kwargs)
        return handler(*args, **kwargs)
    return wrapped


def _decision(token: str, action: str, reason: str, actor: dict | None):
    from app.devices.lifecycle import decide_device, LifecycleError
    if not actor:
        return failure("Sign in as a Superadmin to decide this request", status=401)
    if action not in {"approve", "deny", "decline", "reject"}:
        return failure("Choose Approve or Deny for this pending request", status=422)
    resolved = _lookup(token)
    if not resolved:
        return failure("This login approval link is invalid", status=410)
    approval, device = resolved.get("approval") or {}, resolved["device"]
    if not approval:
        raise LifecycleError("Request a fresh approval from the login page", 410)
    if approval.get("status") == APPROVAL_EXPIRED:
        raise LifecycleError("This pending request has expired", 410)
    if approval.get("status") != APPROVAL_PENDING or device.get("device_status") != PENDING:
        raise LifecycleError("This approval has already been decided")
    updated = decide_device(str(device["user_id"]), str(device["_id"]), str(actor["_id"]),
                            "deny" if action in {"decline", "reject"} else action, reason, approval.get("_id"))
    user = current_app.extensions["store"].find_one("users", {"_id": device["user_id"]}) or {}
    return updated, user, updated["device_status"]

@bp.route("/device-approval/<token>", methods=["GET", "POST"])
@bp.route("/auth/login-approval/<token>", methods=["GET", "POST"])
@csrf_required_for_post
def device_approval(token: str):
    resolved = _lookup(token)
    payload = command_payload() if request.method == "POST" and request.is_json else {}
    action = str(request.args.get("action") or "").lower() if request.method == "GET" else str(payload.get("action") or request.form.get("action") or "").lower()
    # A link identifies the request; authenticated Superadmin authority and
    # a CSRF token are required independently before any decision.
    actor = current_user()
    if action and request.method == "POST":
        if actor and (str(actor.get("role_id")) != "superadmin" or not actor.get("active", False)):
            return failure("Only active Superadmins can decide login requests", status=403, error="superadmin_required")
        result = _decision(token, action, str(payload.get("reason") or request.form.get("reason") or "").strip(), actor)
        if not isinstance(result, tuple) or len(result) != 3 or isinstance(result[1], int):
            return result
        updated, user, target = result
        message = "Login accepted" if target == APPROVED else "Login declined"
        if request.is_json:
            return success({"device": safe_device(updated), "decision": target}, message)
        return _html(message, f"<h1>{escape(message)}</h1><p><strong>User:</strong> {escape(str(user.get('name') or 'User'))}<br><strong>Device:</strong> {escape(str(updated.get('device_name') or 'Trusted device'))}<br><strong>Status:</strong> {escape(target.title())}</p>")
    if not resolved:
        return _html("Approval unavailable", "<h1>This login approval link is invalid or unavailable</h1><p>It may have expired or already been handled.</p>", 410)
    approval, device = resolved.get("approval") or {}, resolved.get("device") or {}
    if approval.get("status") == APPROVAL_EXPIRED:
        return _html("Approval expired", "<h1>This login approval link has expired</h1><p>Ask the user to sign in again to create a new request.</p>", 410)
    if (approval and approval.get("status") != APPROVAL_PENDING) or device.get("device_status") != PENDING:
        return _html("Decision already completed", "<h1>This device request is no longer pending</h1><p>Review the current device status in Moneda. This link cannot change an existing decision.</p>", 409)
    user = current_app.extensions["store"].find_one("users", {"_id": device.get("user_id")}) or {}
    detail = f"<p><strong>User:</strong> {escape(str(user.get('name') or 'User'))}<br><strong>Email:</strong> {escape(str(user.get('email') or ''))}<br><strong>Device:</strong> {escape(str(device.get('device_name') or 'Trusted device'))}<br><strong>Status:</strong> Pending approval</p>"
    chosen = "approve" if action == "approve" else "deny" if action in {"deny", "decline", "reject"} else None
    controls = (f"<input type='hidden' name='action' value='{chosen}'><button type='submit'>{'Confirm acceptance' if chosen == 'approve' else 'Confirm decline'}</button>"
                if chosen else "<button name='action' value='approve'>Accept Login</button><button name='action' value='deny'>Decline Login</button>")
    from flask import session
    from app.devices.service import device_access_status
    if not actor or actor.get("role_id") != "superadmin" or not device_access_status(actor).get("application_access"):
        return _html("Review login access", "<h1>Superadmin sign-in required</h1><p>Sign in to Moneda, then reopen this link or open Pending Approvals. Opening this page records no decision.</p><a href='/login'>Open Moneda</a>")
    form = f"<h1>Review login access</h1>{detail}<p>No decision has been recorded. Confirm your decision below.</p><form method='post'><input type='hidden' name='csrf_token' value='{escape(str(session.get('csrf_token') or ''))}'><label>Reason (optional)<br><textarea name='reason' rows='3' maxlength='500' style='width:100%;margin:10px 0'></textarea></label><br>{controls}</form><p><small>Opening an email link does not accept or decline access.</small></p>"
    return _html("Review login access", form)
