from __future__ import annotations

import hashlib
import re
import secrets
from uuid import uuid4
from datetime import datetime, timezone
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app, g, request, session
from pymongo.errors import DuplicateKeyError

from app.api.responses import failure
from app.repositories.store import ensure_utc, utcnow
from app.services.audit import audit
from app.devices.geolocation import resolve as resolve_location
from app.middleware.client_ip import get_client_ip, normalize_public_ip, log_ip_capture
from app.auth.login_location import record_login_event, retained_location


PENDING = "pending"
APPROVED = "approved"
REVOKED = "revoked"
DENIED = "denied"
APPROVAL_PENDING = "pending"
APPROVAL_APPROVED = "approved"
APPROVAL_DECLINED = "declined"
APPROVAL_EXPIRED = "expired"


class DeviceCredentialConflict(ValueError):
    pass


def _credential_device(user_id: str, token_hash: str) -> dict[str, Any] | None:
    rows, _ = current_app.extensions["store"].list(
        "devices", {"user_id": user_id, "token_hash": token_hash}, limit=2,
    )
    if len(rows) > 1:
        raise DeviceCredentialConflict("Conflicting device records require administrator review. No device access was granted.")
    return rows[0] if rows else None


def _history_entry(action: str, device: dict[str, Any], *, previous_status: str | None,
                   new_status: str | None, actor_user_id: str | None = None,
                   reason: str | None = None, timestamp=None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "action": action,
        "previous_status": previous_status,
        "new_status": new_status,
        "actor_user_id": actor_user_id,
        "timestamp": timestamp or utcnow(),
        "ip_address": get_client_ip() if action == "DEVICE_LOGIN_ATTEMPT" else device.get("ip_address"),
        "login_event_id": device.get("latest_login_event_id"),
        "session_id": session.get("auth_session_id"),
    }
    if reason:
        entry["reason"] = reason
    if action == "DEVICE_LOGIN_ATTEMPT":
        # Snapshot only this event's observed metadata. Never backfill old
        # history from a device's subsequently updated browser or IP.
        entry.update({key: device.get(key) for key in (
            "browser_name", "browser_version", "os_name", "os_version",
            "declared_device_type", "device_display_name",
        )})
    return entry


def _append_history(device: dict[str, Any], entry: dict[str, Any]) -> list[dict[str, Any]]:
    return [*list(device.get("device_history") or []), entry]


def device_approval_exempt(user: dict[str, Any]) -> bool:
    """Use the authenticated server-side role, never request role values."""
    return str(user.get("role_id") or "") == "superadmin"


def policy_for(user: dict[str, Any]) -> str:
    # Compatibility metadata for existing clients. Activation and the Admin
    # first-device exception are authoritative in lifecycle.create_session.
    # This value alone never grants application access.
    if device_approval_exempt(user):
        return "any_authorized_device"
    default = current_app.config.get("DEVICE_ACCESS_MODE", "approved_devices_only")
    configured = str(user.get("device_access_mode") or default)
    return configured if configured in {"any_authorized_device", "approved_devices_only"} else "approved_devices_only"


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _device_name() -> str:
    ua = request.user_agent
    browser = ua.browser or "Browser"
    platform = ua.platform or "device"
    return f"{browser.title()} on {platform.title()}"


def _device_type() -> str:
    ua = request.user_agent.string.lower()
    if "tablet" in ua or "ipad" in ua:
        return "Tablet"
    if any(value in ua for value in ("mobile", "iphone", "android")):
        return "Mobile"
    return "Desktop"


def _client_details() -> dict[str, str]:
    """Extract coarse client details from the request user-agent.

    This intentionally records browser/OS family and versions only; it does
    not fingerprint hardware or persist a device model.
    """
    ua = request.user_agent.string or ""
    browser = "Unknown browser"
    browser_version = ""
    browser_patterns = (
        ("Edge", r"(?:Edg|Edge)/([\d.]+)"),
        ("Opera", r"(?:OPR|Opera)/([\d.]+)"),
        ("Chrome", r"(?:Chrome|CriOS)/([\d.]+)"),
        ("Firefox", r"(?:Firefox|FxiOS)/([\d.]+)"),
        ("Safari", r"Version/([\d.]+).*(?:Safari|Mobile)"),
    )
    for candidate, pattern in browser_patterns:
        match = re.search(pattern, ua, re.I)
        if match:
            browser, browser_version = candidate, match.group(1)
            break
    if browser == "Unknown browser" and request.user_agent.browser:
        browser = str(request.user_agent.browser).title()
        browser_version = str(request.user_agent.version or "")
    platform = "Other"
    platform_patterns = (
        ("iOS", r"(?:iPhone|iPad|iPod)"),
        ("Android", r"Android"),
        ("Windows", r"Windows NT"),
        ("macOS", r"Macintosh|Mac OS X"),
        ("Linux", r"Linux"),
    )
    for candidate, pattern in platform_patterns:
        if re.search(pattern, ua, re.I):
            platform = candidate
            break
    os_version = ""
    if platform.lower() == "windows":
        match = re.search(r"Windows NT ([\d.]+)", ua, re.I)
        os_version = match.group(1) if match else ""
    elif platform.lower() in {"macos", "mac"}:
        match = re.search(r"Mac OS X[ /]([\d_\.]+)", ua, re.I)
        os_version = match.group(1).replace("_", ".") if match else ""
    elif platform.lower() == "android":
        match = re.search(r"Android ([\d.]+)", ua, re.I)
        os_version = match.group(1) if match else ""
    elif platform.lower() in {"ios", "iphone", "ipad"}:
        match = re.search(r"(?:OS|CPU (?:iPhone )?OS) ([\d_]+)", ua, re.I)
        os_version = match.group(1).replace("_", ".") if match else ""
    return {
        "browser_name": browser, "browser_version": str(browser_version or ""),
        "os_name": platform, "os_version": os_version,
    }


def _create_login_approval(user: dict[str, Any], device: dict[str, Any], *, now=None) -> tuple[dict[str, Any], str]:
    """Create an isolated, one-time approval transaction for this login."""
    now = now or utcnow()
    token = secrets.token_urlsafe(32)
    expires = now + timedelta(minutes=20)
    attempt_id = f"LGA-{secrets.token_hex(8).upper()}"
    attempt = current_app.extensions["store"].insert_one("login_approvals", {
        "_id": attempt_id,
        "user_id": str(user.get("_id")),
        "device_id": device.get("_id"),
        "token_hash": _token_hash(token),
        "status": APPROVAL_PENDING,
        "created_at": now,
        "expires_at": expires,
        "ip_address": device.get("ip_address"),
        "location": device.get("location"),
        "login_event_id": device.get("latest_login_event_id"),
        "session_id": session.get("auth_session_id"),
    })
    current_app.extensions["store"].update_one("devices", {"_id": device["_id"]}, {
        "approval_request_id": attempt_id,
        "approval_attempt_id": attempt_id,
        "approval_token_hash": _token_hash(token),
        "approval_token_expires_at": expires,
        "approval_state": APPROVAL_PENDING,
    })
    attempt["token"] = token
    return attempt, token


def _device_from_request(user: dict[str, Any]) -> dict[str, Any] | None:
    token = request.cookies.get(current_app.config.get("DEVICE_COOKIE_NAME", "moneda_device"))
    if not token or len(token) > 256:
        return None
    return _credential_device(str(user.get("_id")), _token_hash(token))


def _cookie_token() -> str:
    if getattr(g, "device_cookie_value", None):
        return g.device_cookie_value
    cookie_name = current_app.config.get("DEVICE_COOKIE_NAME", "moneda_device")
    token = request.cookies.get(cookie_name)
    if token and len(token) <= 256:
        return token
    token = secrets.token_urlsafe(32)
    g.device_cookie_value = token
    return token


def ensure_login_device(user: dict[str, Any]) -> dict[str, Any]:
    """Bind the authenticated session to a server-side browser credential.

    Only a SHA-256 hash is persisted. The browser receives the opaque token in
    an HttpOnly cookie; no MAC address or frontend storage is involved.
    """
    store = current_app.extensions["store"]
    token = _cookie_token()
    token_hash = _token_hash(token)
    user_id = str(user["_id"])
    existing = _credential_device(user_id, token_hash)
    now = utcnow()
    client = _client_details()
    public_ip = get_client_ip()
    try:
        location = resolve_location(public_ip)
    except Exception:
        # Location enrichment cannot prevent login or discard the verified IP.
        location = {"city": None, "state": None, "country": None, "country_code": None,
                    "location_source": "unavailable", "location_resolved_at": None}
    ip_changes = {"current_login_ip": public_ip}
    if public_ip:
        ip_changes.update(ip_address=public_ip, public_ip=public_ip, last_ip=public_ip, last_activity_ip=public_ip)
    event_fields = {"ip_address": public_ip, "public_ip": public_ip, "last_ip": public_ip,
                    "current_login_ip": public_ip,
                    "last_login_at": now, **client, **location, "location": location}
    # Explicit decisions survive reauthentication, including privileged roles.
    # Do not rotate a blocked credential into a new automatically approved one.
    if existing and existing.get("device_status") in {REVOKED, DENIED}:
        existing_history = _append_history(existing, _history_entry(
            "DEVICE_CREDENTIAL_REJECTED", {**existing, "ip_address": public_ip, "latest_login_event_id": None}, previous_status=existing.get("device_status"),
            new_status=existing.get("device_status"), timestamp=now,
        ))
        store.update_one("devices", {"_id": existing["_id"]}, {
            "last_seen_at": now, "last_activity_at": now, "last_login_at": now,
            "last_login_result": str(existing.get("device_status")), **ip_changes,
            **client, **location, "location": location,
            "device_history": existing_history,
        })
        existing = store.find_one("devices", {"_id": existing["_id"]}) or existing
    if existing:
        if existing.get("device_status") != REVOKED:
            existing = store.update_one("devices", {"_id": existing["_id"]}, {
                "last_seen_at": now, "last_activity_at": now, **ip_changes,
                "user_agent": request.user_agent.string[:300],
                "browser": client["browser_name"], "operating_system": client["os_name"],
                **client, **location, "location": location, "last_login_at": now,
                "last_login_result": str(existing.get("device_status") or PENDING),
            }) or existing
        device = {**existing, **event_fields, "last_seen_at": now}
        record_login_event(user, device, client, now)
        device["device_history"] = _append_history(device, _history_entry(
            "DEVICE_LOGIN_ATTEMPT", device, previous_status=device.get("device_status"),
            new_status=device.get("device_status"), timestamp=now,
        ))
        store.update_one("devices", {"_id": existing["_id"]}, {
            "last_seen_at": now, "device_history": device["device_history"],
        })
    else:
        status = PENDING
        candidate = {
            "_id": str(uuid4()),
            "user_id": user_id, "token_hash": token_hash, "device_ref": f"DVC-{secrets.token_hex(4).upper()}",
            "device_name": f"{client['browser_name']} on {client['os_name']}",
            "device_status": status, "registered_at": now, "last_seen_at": now,
            "approval_state": APPROVAL_APPROVED if status == APPROVED else APPROVAL_PENDING,
            "ip_address": public_ip, "last_ip": public_ip, "public_ip": public_ip, "current_login_ip": public_ip,
            "last_activity_ip": public_ip,
            "user_agent": request.user_agent.string[:300],
            "browser": client["browser_name"], "operating_system": client["os_name"],
            "device_type": _device_type(), "last_activity_at": now,
            **client, "last_login_at": now, "last_login_result": status,
            "approval_required": status == PENDING,
            **location, "location": location,
            "approved_at": now if status == APPROVED else None,
            "device_history": [],
        }
        declared = (request.get_json(silent=True) or {}).get("device_info") or {}
        if isinstance(declared, dict):
            kind = declared.get("declared_device_type") or "Other"
            name = declared.get("device_display_name") or ""
            from app.devices.management import DEVICE_TYPES
            if not isinstance(kind, str) or kind not in DEVICE_TYPES or not isinstance(name, str) or len(name) > 80:
                from app.devices.lifecycle import LifecycleError
                raise LifecycleError("Choose a valid device type and a name of at most 80 characters", 422)
            candidate.update(declared_device_type=kind, device_display_name=name.strip())
        try:
            device = store.upsert_one("devices", {"user_id": user_id, "token_hash": token_hash}, candidate)
        except DuplicateKeyError:
            if not _credential_device(user_id, token_hash):
                raise
            return ensure_login_device(user)
        if device["_id"] != candidate["_id"]:
            # Another login registered this exact credential first. Reuse its
            # actual policy state; never overwrite its approval or history.
            return ensure_login_device(user)
        record_login_event(user, device, client, now)
        device["device_history"] = [_history_entry("DEVICE_LOGIN_ATTEMPT", device, previous_status=None, new_status=status, timestamp=now)]
        store.update_one("devices", {"_id": device["_id"]}, {"device_history": device["device_history"]})
        audit("device_registered", "device", str(device["_id"]), {"user_id": user_id, "device_status": status})
        if status == PENDING:
            audit("device_approval_requested", "device", str(device["_id"]), {"user_id": user_id})
            device["device_history"].append(_history_entry("DEVICE_APPROVAL_REQUESTED", device, previous_status=status, new_status=PENDING))
            store.update_one("devices", {"_id": device["_id"]}, {"device_history": device["device_history"]})
    saved_device = store.find_one("devices", {"_id": device["_id"]}) or {}
    log_ip_capture(stored=bool(public_ip and saved_device.get("ip_address") == public_ip), stage="device")
    return {**device, **saved_device}


def establish_device_session(user: dict[str, Any]) -> dict[str, Any]:
    device = ensure_login_device(user)
    from app.devices.lifecycle import create_session
    device = {**device, **create_session(user, device)}
    if device.get("device_status") == PENDING:
        attempt, _ = _create_login_approval(user, device)
        device["login_approval"] = attempt
        _notify_superadmins(user, device, attempt=attempt)
    status = str(device.get("device_status") or PENDING)
    session["device_id"] = device["_id"]
    session["device_status"] = status
    attempt = device.get("login_approval") or {}
    if attempt.get("_id"):
        session["login_approval_id"] = attempt["_id"]
    session["device_access_mode"] = policy_for(user)
    if str(user.get("role_id") or "") == "superadmin" and status == APPROVED:
        audit("superadmin_device_gate_exempted", "user", str(user.get("_id")), {"device_id": str(device.get("_id"))})
    # Keep the full event internally for notifications; auth responses expose
    # only _session_result(), never device credentials or approval tokens.
    return {**device, "device_status": status, "application_access": status == APPROVED, "login_approval_id": attempt.get("_id")}


def current_device(user: dict[str, Any] | None = None) -> dict[str, Any] | None:
    user_id = str((user or {}).get("_id") or session.get("user_id") or "")
    device_id = session.get("device_id")
    if not user_id or not device_id:
        return None
    return current_app.extensions["store"].find_one("devices", {"_id": device_id, "user_id": user_id})


def touch_current_device_activity() -> None:
    """Refresh authenticated device presence without producing audit noise."""
    user_id = str(session.get("user_id") or "")
    device_id = session.get("device_id")
    if not user_id or not device_id:
        return
    store = current_app.extensions["store"]
    device = store.find_one("devices", {"_id": device_id, "user_id": user_id})
    if not device or str(device.get("device_status") or "") != APPROVED:
        return
    from app.devices.lifecycle import validated_session
    user = store.find_one("users", {"_id": user_id, "active": True})
    live = validated_session(user) if user else None
    if not live or live.get("state") != "active":
        return
    now = utcnow()
    last_seen = ensure_utc(device.get("last_seen_at") or device.get("last_activity_at"))
    interval = int(current_app.config.get("DEVICE_ACTIVITY_WRITE_INTERVAL_SECONDS", 60))
    if last_seen and (now - last_seen).total_seconds() < interval:
        return
    store.update_one("auth_sessions", {"_id": session.get("auth_session_id"), "user_id": user_id, "device_id": device_id, "state": "active"}, {"last_activity_at": now})
    store.update_one("devices", {"_id": device_id, "user_id": user_id, "device_status": APPROVED}, {
        "last_seen_at": now, "last_activity_at": now,
        **({"last_activity_ip": get_client_ip()} if get_client_ip() else {}),
    })


def device_access_status(user: dict[str, Any] | None = None) -> dict[str, Any]:
    user = user or {}
    device = current_device(user)
    explicit_block = (device or {}).get("device_status") in {DENIED, REVOKED}
    missing_binding = bool(session.get("device_id") and not device)
    from app.devices.lifecycle import validated_session
    live_session = validated_session(user) if user.get("_id") else None
    # A stale session status cannot authenticate a missing/foreign device.
    status = str((device or {}).get("device_status") or PENDING)
    return {
        "device_status": status, "application_access": status == APPROVED and bool(live_session and live_session.get("state") == "active"),
        "approval_request_id": (device or {}).get("approval_request_id"),
        "approval_state": (device or {}).get("approval_state"),
        "login_approval_id": session.get("login_approval_id"),
        "device_name": (device or {}).get("device_name"),
        "registered_at": (device or {}).get("registered_at"),
        "reinstated_at": (device or {}).get("reinstated_at"),
        "reinstatement_reason": (device or {}).get("reinstatement_reason"),
        "denial_reason": str((device or {}).get("denial_reason") or "")[:500] or None,
        "revoke_reason": str((device or {}).get("revoke_reason") or "")[:500] or None,
        "access_reason": "device_not_found" if missing_binding else None,
        "location": (device or {}).get("location"),
        "ip_address": device_ip(device or {}),
    }


def enforce_device_access(user: dict[str, Any] | None = None):
    user = user or {}
    status = device_access_status(user)
    if status["application_access"]:
        return None
    audit("device_session_blocked", "device", status.get("device_id") or None, {"user_id": user.get("_id"), "device_status": status["device_status"]})
    message = "Device approval pending" if status["device_status"] == PENDING else "This device has been denied" if status["device_status"] == DENIED else "This device has been revoked"
    error = "device_access_pending" if status["device_status"] == PENDING else "device_denied" if status["device_status"] == DENIED else "device_revoked"
    return failure(message, status=403, error=error, device_status=status["device_status"], application_access=False)


def safe_device(row: dict[str, Any], *, current_session: bool = False, include_public_ip: bool = False) -> dict[str, Any]:
    public_ref = row.get("device_ref") or f"device-{hashlib.sha256(str(row.get('_id', '')).encode()).hexdigest()[:16]}"
    history = []
    for item in row.get("device_history") or []:
        entry = {key: item.get(key) for key in ("action", "previous_status", "new_status", "reason", "timestamp", "actor_user_id", "session_id", "replacement_session_id", "replacement_device_id", "browser_name", "browser_version", "os_name", "os_version", "declared_device_type", "device_display_name")}
        if include_public_ip:
            entry["ip_address"] = normalize_public_ip(item.get("ip_address"))
            entry["location_report"] = retained_location(item.get("login_event_id"), row.get("user_id"), row.get("_id"))
        history.append(entry)
    location = row.get("location")
    if isinstance(location, dict):
        location = {key: location.get(key) for key in ("label", "city", "state", "country", "country_code")}
    else:
        location = {"label": "Approx. location unavailable", "city": None, "state": None, "country": None, "country_code": None}
    browser_name = row.get("browser_name") or row.get("browser") or "Browser"
    os_name = row.get("os_name") or row.get("operating_system") or "Unknown OS"
    registered_at = row.get("registered_at") or row.get("created_at")
    last_activity_at = row.get("last_seen_at") or row.get("last_activity_at")
    status = row.get("device_status") or row.get("status")
    activity_at = ensure_utc(last_activity_at)
    age_seconds = (utcnow() - activity_at).total_seconds() if activity_at else None
    presence_status = "offline"
    if str(status or "").lower() == APPROVED and age_seconds is not None:
        if age_seconds <= int(current_app.config.get("DEVICE_ONLINE_WINDOW_SECONDS", 300)):
            presence_status = "online"
        elif age_seconds <= int(current_app.config.get("DEVICE_RECENT_WINDOW_SECONDS", 1800)):
            presence_status = "recently_active"
    if not location.get("label"):
        location["label"] = ", ".join(str(location.get(key)) for key in ("city", "state", "country") if location.get(key)) or "Location unavailable"
    location["approximate"] = True
    result = {"device_id": public_ref, "history_ref": public_ref, "created_at": registered_at, "last_activity_at": last_activity_at, "status": status, **{key: row.get(key) for key in (
        "device_name", "device_status", "registered_at", "approved_at", "approved_by_name",
        "declared_device_type", "device_display_name",
        "denied_at", "denied_by_name", "denial_reason", "last_seen_at", "last_login_at", "last_login_result",
        "browser", "operating_system", "device_type", "revoked_at", "revoked_by_name", "revoke_reason",
        "reinstated_at", "reinstated_by_name", "reinstatement_reason", "previous_status", "new_status",
        "approval_state", "approval_token_expires_at",
        "approval_request_id",
    )}, "browser_name": browser_name, "browser_version": row.get("browser_version") or "",
        "os_name": os_name, "os_version": row.get("os_version") or "", "approval_required": row.get("approval_required", row.get("device_status") == PENDING),
        "location": location, "city": location.get("city"), "state": location.get("state"),
        "country": location.get("country"), "country_code": location.get("country_code"),
        "current_session": current_session, "presence_status": presence_status, "history": history, "location_source": row.get("location_source"),
        "location_resolved_at": row.get("location_resolved_at")}
    if include_public_ip:
        result["ip_address"] = device_ip(row)
        result["public_ip"] = result["ip_address"]
        result["fingerprint"] = row.get("fingerprint")
        result["location_report"] = retained_location(row.get("latest_login_event_id"), row.get("user_id"), row.get("_id"))
    return result


def device_ip(device: dict[str, Any]) -> str | None:
    # Explicit None means this event could not establish an IP. Never replace
    # that with an address left over from a previous login.
    if "current_login_ip" in device:
        return normalize_public_ip(device["current_login_ip"])
    return next((ip for field in ("ip_address", "public_ip", "last_ip")
                 if (ip := normalize_public_ip(device.get(field)))), None)


def _admin_recipients() -> list[str]:
    rows, _ = current_app.extensions["store"].list("users", {"role_id": "superadmin", "active": True}, limit=500)
    return list(dict.fromkeys(str(row.get("email") or "").strip().lower() for row in rows if row.get("email")))


def _insert_notifications(user_ids: list[str], *, notification_type: str, title: str,
                           message: str, device: dict[str, Any]) -> None:
    store = current_app.extensions["store"]
    public_ref = str(device.get("device_ref") or "")
    for user_id in dict.fromkeys(str(value) for value in user_ids if value):
        key = f"{notification_type}:{device.get('latest_login_event_id')}:{device.get('device_status')}"
        if store.find_one("notifications", {"user_id": user_id, "device_event_key": key}):
            continue
        store.insert_one("notifications", {
            "device_event_key": key,
            "target_user_id": device.get("user_id"), "href": "/login-devices",
            "user_id": user_id, "type": notification_type, "title": title,
            "message": message, "device_id": public_ref or None, "read": False,
            "ip_address": device_ip(device),
            "event_at": device.get("last_login_at"),
            "login_event_id": device.get("latest_login_event_id"),
        })


def _location_label(device: dict[str, Any] | None = None) -> str:
    # Location is approximate and resolved server-side from a validated public
    # IP. Never claim a location that has not been returned by the provider.
    location = (device or {}).get("location")
    if isinstance(location, dict):
        label = ", ".join(str(location.get(key)) for key in ("city", "state", "country") if location.get(key))
        if label:
            return label
    return "Location unavailable"


def _localized_timestamp(user: dict[str, Any]) -> str:
    tz_name = str(user.get("timezone") or current_app.config.get("APP_TIMEZONE") or "UTC")
    try:
        zone = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        zone = timezone.utc
    return datetime.now(timezone.utc).astimezone(zone).strftime("%Y-%m-%d %H:%M:%S %Z")


def _send_security_email(*, recipients: list[str], subject: str, html: str, request_id: str) -> None:
    if not recipients:
        return
    try:
        current_app.extensions["email_service"].send(
            purpose="general", to=recipients, subject=subject, html=html, request_id=request_id,
        )
    except Exception:
        current_app.logger.exception("device security notification failed diagnostic_id=%s", request_id)


def _gps_email_details(device: dict[str, Any]) -> str:
    from html import escape
    event = device.get("_login_event")
    if not isinstance(event, dict):
        return ""
    latitude, longitude = event["latitude"], event["longitude"]
    return (f"<p><strong>GPS location (reported by browser):</strong> {latitude}, {longitude}<br>"
            f"<strong>GPS accuracy:</strong> {event['accuracy_meters']} metres<br>"
            f"<strong>Readable address:</strong> {escape(str(event.get('location_address') or 'Unavailable'))}<br>"
            f"<a href='https://www.google.com/maps/search/?api=1&amp;query={latitude}%2C{longitude}'>View on Map</a></p>")


def notify_login_attempt(user: dict[str, Any], device: dict[str, Any], status: str) -> None:
    """Record and notify one real authentication attempt (never polling)."""
    status_labels = {
        APPROVED: "Approved device", PENDING: "New device / approval required",
        DENIED: "Denied device", REVOKED: "Revoked device",
    }
    now = utcnow()
    device_id = str(device.get("_id") or "")
    audit("DEVICE_LOGIN_ATTEMPT", "device", device_id, {
        "user_id": user.get("_id"), "device_status": status,
        "location": _location_label(device), "ip_address": device_ip(device), "public_ip": device_ip(device), "authenticated": True,
        "login_event_id": device.get("latest_login_event_id"),
    })
    recipients = _admin_recipients()
    admin_rows, _ = current_app.extensions["store"].list("users", {"role_id": "superadmin", "active": True}, limit=500)
    _insert_notifications([str(row.get("_id")) for row in admin_rows], notification_type="device_login_attempt", title="User login detected", message=f"{user.get('name') or 'User'} · {device.get('browser') or 'Browser'} · {device.get('operating_system') or 'Unknown OS'} · {device.get('device_type') or 'Desktop'} · {status_labels.get(status, status)}", device=device)
    if not recipients:
        return
    # A pending device already has a canonical approval email with the full
    # device context and Accept/Decline controls. Sending the generic login
    # alert as well creates two emails for the same login attempt. Keep the
    # audit and in-app notification above, but reserve email for the approval
    # workflow. Approved/denied/revoked logins retain the normal alert.
    approval_required = status == PENDING and bool(
        device.get("login_approval") or device.get("login_approval_id") or
        device.get("approval_attempt_id") or device.get("approval_request_id")
    )
    if approval_required:
        current_app.logger.info(
            "device login notification email skipped reason=approval_email_canonical device_id=%s",
            device_id,
        )
        return
    from html import escape
    browser = escape(" ".join(str(device.get(key) or "") for key in ("browser_name", "browser_version")).strip() or str(device.get("browser") or "Browser"))
    operating_system = escape(" ".join(str(device.get(key) or "") for key in ("os_name", "os_version")).strip() or str(device.get("operating_system") or "Unknown"))
    device_type = escape(str(device.get("device_type") or "Desktop"))
    request_id = f"DVCLOGIN-{secrets.token_hex(5).upper()}"
    body = ("<div style='font-family:Arial,sans-serif'><h2>User login detected</h2>"
            f"<p><strong>User:</strong> {escape(str(user.get('name') or 'User'))}<br>"
            f"<strong>Email:</strong> {escape(str(user.get('email') or ''))}<br>"
            f"<strong>Browser:</strong> {browser}<br><strong>Device:</strong> {device_type}<br><strong>Operating System:</strong> {operating_system}<br>"
             f"<strong>Location:</strong> {escape(_location_label(device))}<br>"
             f"<strong>Public IP:</strong> {escape(str(device_ip(device) or 'Unavailable'))}<br>"
            f"<strong>Time:</strong> {escape(str(ensure_utc(device.get('last_login_at')) or now))} UTC<br>"
            f"<strong>Status:</strong> {escape(status_labels.get(status, status))}</p>{_gps_email_details(device)}</div>")
    if current_app.config.get("LOGIN_SECURITY_EMAIL_ASYNC"):
        from app.communication.security_outbox import queue_login_email
        try:
            queue_login_email(recipients=recipients, subject="User login detected", html=body, request_id=request_id, device=device)
        except Exception:
            current_app.logger.warning("login_security_email queue_unavailable=true fallback=inline")
            _send_security_email(recipients=recipients, subject="User login detected", html=body, request_id=request_id)
    else:
        _send_security_email(recipients=recipients, subject="User login detected", html=body, request_id=request_id)


def notify_reinstatement(user: dict[str, Any], device: dict[str, Any], *, actor_name: str, reason: str) -> None:
    from html import escape
    admins = _admin_recipients()
    user_email = str(user.get("email") or "").strip().lower()
    admin_rows, _ = current_app.extensions["store"].list("users", {"role_id": "superadmin", "active": True}, limit=500)
    _insert_notifications([*(str(row.get("_id")) for row in admin_rows), str(user.get("_id") or "")], notification_type="device_reinstated", title="Trusted device reinstated", message=f"{user.get('name') or 'User'} · Pending approval · {reason}", device=device)
    browser = escape(str(device.get("browser") or "Browser"))
    operating_system = escape(str(device.get("operating_system") or "Unknown"))
    device_type = escape(str(device.get("device_type") or "Desktop"))
    details = (f"<strong>User:</strong> {escape(str(user.get('name') or 'User'))}<br>"
               f"<strong>Device:</strong> {browser} · {operating_system} · {device_type}<br>"
               "<strong>Previous status:</strong> Denied<br><strong>New status:</strong> Pending approval<br>"
               f"<strong>Reinstated by:</strong> {escape(actor_name)}<br><strong>Reason:</strong> {escape(reason)}<br>"
               f"<strong>Time:</strong> {escape(_localized_timestamp(user))}")
    _send_security_email(recipients=admins, subject="Trusted device reinstated", html=f"<h2>Trusted device reinstated</h2><p>{details}</p>", request_id=f"DVCREINSTATE-{secrets.token_hex(5).upper()}")
    if user_email:
        body = ("<h2>Your Moneda device has been reinstated</h2><p>Your previously denied device has been reinstated by a Moneda administrator.</p>"
                f"<p><strong>Device:</strong> {browser} · {operating_system} · {device_type}<br>"
                "<strong>Current status:</strong> Pending administrator approval<br>"
                f"<strong>Reason recorded by administrator:</strong> {escape(reason)}</p>"
                "<p>You may now retry login. Administrator approval is still required before access is granted.</p>")
        _send_security_email(recipients=[user_email], subject="Your Moneda device has been reinstated", html=body, request_id=f"DVCUSER-{secrets.token_hex(5).upper()}")


def notify_device_decision(user: dict[str, Any], device: dict[str, Any], *, approved: bool, reason: str = "") -> None:
    """Notify the affected user and active Superadmins after a decision."""
    from html import escape
    status = "Approved" if approved else "Denied"
    subject = f"Moneda device access {status.lower()}"
    details = (f"<strong>User:</strong> {escape(str(user.get('name') or 'User'))}<br>"
               f"<strong>Device:</strong> {escape(str(device.get('device_name') or 'Trusted device'))}<br>"
               f"<strong>Status:</strong> {status}<br>"
               f"<strong>Reason:</strong> {escape(reason) if reason else 'No reason recorded'}<br>"
               f"<strong>Time:</strong> {escape(_localized_timestamp(user))}")
    recipients = _admin_recipients()
    admin_rows, _ = current_app.extensions["store"].list("users", {"role_id": "superadmin", "active": True}, limit=500)
    _insert_notifications([*(str(row.get("_id")) for row in admin_rows), str(user.get("_id") or "")], notification_type="device_decision", title=subject, message=f"{user.get('name') or 'User'} · {status}", device=device)
    _send_security_email(recipients=recipients, subject=subject, html=f"<h2>Trusted device decision</h2><p>{details}</p>", request_id=f"DVCDECISION-{secrets.token_hex(5).upper()}")
    email = str(user.get("email") or "").strip().lower()
    if email:
        _send_security_email(recipients=[email], subject=subject, html=f"<h2>Your Moneda device access was {status.lower()}</h2><p>{details}</p>", request_id=f"DVCUSERDECISION-{secrets.token_hex(5).upper()}")


def notify_device_revocation(user: dict[str, Any], device: dict[str, Any]) -> None:
    from html import escape
    details = (f"<strong>User:</strong> {escape(str(user.get('name') or 'User'))}<br>"
               f"<strong>Device:</strong> {escape(str(device.get('device_name') or 'Trusted device'))}<br>"
               "<strong>Status:</strong> Revoked<br>"
               f"<strong>Revoked by:</strong> {escape(str(device.get('revoked_by_name') or 'Moneda administrator'))}<br>"
               f"<strong>Reason:</strong> {escape(str(device.get('revoke_reason') or 'No reason recorded'))}<br>"
               f"<strong>Time:</strong> {escape(_localized_timestamp(user))}")
    subject = "Moneda trusted device revoked"
    admin_rows, _ = current_app.extensions["store"].list("users", {"role_id": "superadmin", "active": True}, limit=500)
    _insert_notifications([*(str(row.get("_id")) for row in admin_rows), str(user.get("_id") or "")], notification_type="device_revoked", title=subject, message=f"{user.get('name') or 'User'} · Revoked · {device.get('revoke_reason') or 'No reason recorded'}", device=device)
    _send_security_email(recipients=_admin_recipients(), subject=subject, html=f"<h2>Trusted device revoked</h2><p>{details}</p>", request_id=f"DVCREVOKE-{secrets.token_hex(5).upper()}")
    email = str(user.get("email") or "").strip().lower()
    if email:
        _send_security_email(recipients=[email], subject=subject, html=f"<h2>Your Moneda device was revoked</h2><p>{details}</p><p>Sign in again to request approval for this device.</p>", request_id=f"DVCUSERREVOKE-{secrets.token_hex(5).upper()}")


def _notify_superadmins(user: dict[str, Any], device: dict[str, Any], *, reinstated: bool = False,
                        attempt: dict[str, Any] | None = None) -> None:
    """Notify active Superadmins with one-time Accept/Decline links."""
    store = current_app.extensions["store"]
    attempt = attempt or device.get("login_approval") or {}
    token = str(attempt.get("token") or "")
    if not token:
        return
    request_id = str(attempt.get("_id") or device.get("approval_request_id") or f"DVC-{secrets.token_hex(4).upper()}")
    updated = device
    base = str(current_app.config.get("APP_BASE_URL") or "http://localhost:3005").rstrip("/")
    from urllib.parse import quote
    # Keep the established public route for existing mail clients; the same
    # handler is also available at /api/v1/auth/login-approval/<token>.
    action_url = f"{base}/api/v1/device-approval/{quote(token, safe='')}"
    admins, _ = store.list("users", {"role_id": "superadmin", "active": True}, limit=500)
    recipients = [str(row.get("email") or "").strip().lower() for row in admins if row.get("email")]
    # Approval links are one-time capabilities, so their notification must be
    # idempotent as well. Claim this attempt before sending; duplicate calls
    # (retries, double submits, or repeated handlers) will not send another
    # email for the same login approval. A failed send releases the claim so a
    # later retry can deliver it.
    attempt_id = str(attempt.get("_id") or "")
    if attempt_id:
        claimed = store.update_one(
            "login_approvals",
            {"_id": attempt_id, "status": APPROVAL_PENDING, "approval_email_sent_at": {"$exists": False}},
            {"approval_email_sent_at": utcnow()},
        )
        if not claimed:
            current_app.logger.info(
                "device approval notification skipped reason=already_sent request_id=%s", request_id,
            )
            return
    from app.devices.lifecycle import atomic, notice
    for admin in admins:
        atomic(store, lambda tx, admin=admin: notice(tx, str(admin["_id"]), f"pending:{attempt.get('_id')}",
            f"New device approval required — {user.get('name') or 'User'}", device=device,
            message=f"{device.get('browser_name') or 'Browser'} · {device.get('os_name') or 'Unknown OS'} · {device.get('declared_device_type') or 'Other'}",
            kind="device_approval_required"))
    if not recipients:
        return
    from html import escape
    browser = escape(str(updated.get("browser") or "Browser"))
    operating_system = escape(str(updated.get("operating_system") or "Unknown"))
    device_type = escape(str(updated.get("device_type") or "Desktop"))
    title = "Device reinstated — approval required" if reinstated else "New Moneda device approval required"
    intro = "This device was administratively reinstated and must be approved again." if reinstated else "A new device is attempting to access the Moneda Workspace."
    body = (f"<div style='font-family:Arial,sans-serif'><h2>{escape(title)}</h2>"
            f"<p>{escape(intro)}</p>"
            f"<p><strong>User:</strong> {escape(str(user.get('name') or 'User'))}<br>"
            f"<strong>Email:</strong> {escape(str(user.get('email') or ''))}<br>"
            f"<strong>Device:</strong> {browser} · {operating_system} · {device_type}<br>"
             f"<strong>Location:</strong> {escape(_location_label(updated))}<br>"
             f"<strong>Public IP:</strong> {escape(str(device_ip(updated) or 'Unavailable'))}<br>"
             f"<strong>Time:</strong> {escape(str(ensure_utc(updated.get('last_login_at')) or utcnow()))} UTC<br>"
             f"<strong>Original registration:</strong> {escape(str(updated.get('registered_at') or utcnow()))}<br>"
            + (f"<strong>Reinstated by:</strong> {escape(str(updated.get('reinstated_by_name') or 'Moneda administrator'))}<br><strong>Reinstatement reason:</strong> {escape(str(updated.get('reinstatement_reason') or ''))}<br>" if reinstated else "")
            + "<strong>Current status:</strong> Pending approval</p>"
            "<p>Each link opens a review page. You must submit the confirmation form to record a decision.</p>"
            f"{_gps_email_details(updated)}<p><a href='{action_url}?action=approve' style='display:inline-block;padding:12px 18px;background:#16865b;color:#fff;text-decoration:none;border-radius:6px;font-weight:700'>Accept Login</a> &nbsp; "
            f"<a href='{action_url}?action=deny' style='display:inline-block;padding:12px 18px;background:#b42318;color:#fff;text-decoration:none;border-radius:6px;font-weight:700'>Decline Login</a></p></div>")
    try:
        current_app.extensions["email_service"].send(
            purpose="general", to=recipients,
            subject=("Device reinstated - approval required" if reinstated else "New Moneda device approval required"),
            html=body, request_id=request_id,
        )
    except Exception:
        if attempt_id:
            store.unset_many("login_approvals", {"_id": attempt_id}, ["approval_email_sent_at"])
        current_app.logger.exception("device approval notification failed request_id=%s", request_id)
