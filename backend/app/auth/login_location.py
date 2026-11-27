"""Validated, consented browser reports for the existing login flow.

Browser coordinates and fingerprints are reported signals, not attestation of
physical presence or hardware identity. Precise reports have bounded retention.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import math
import re
from urllib.parse import urlsplit

from flask import current_app, g, request

from app.repositories.store import utcnow, ensure_utc
from app.auth.diagnostics import auth_stage, log_transport_diagnostic


class LoginLocationError(ValueError):
    pass


def _local_development_request() -> bool:
    if (current_app.config.get("ENVIRONMENT") not in {"development", "dev"}
            or not current_app.config.get("LOCAL_HTTP_LOGIN_ENABLED")):
        return False
    loopback_hosts = {"localhost", "127.0.0.1", "::1"}
    try:
        peer = ipaddress.ip_address(request.remote_addr or "")
        peer_is_local = peer.is_loopback or peer.is_private
        frontend_is_local = urlsplit(str(current_app.config.get("FRONTEND_ORIGIN", ""))).hostname in loopback_hosts
        host_is_local = urlsplit(request.base_url).hostname in loopback_hosts
        origin = request.headers.get("Origin")
        origin_is_local = not origin or urlsplit(origin).hostname in loopback_hosts
        return peer_is_local and frontend_is_local and host_is_local and origin_is_local
    except ValueError:
        return False


def _timestamp(value, field):
    try:
        if not isinstance(value, str) or len(value) > 50:
            raise ValueError()
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        raise LoginLocationError(f"A valid {field} timestamp is required.") from None


def log_location_receipt(raw) -> None:
    coordinates_valid = isinstance(raw, dict) and all(
        isinstance(raw.get(key), (int, float)) and not isinstance(raw.get(key), bool)
        and math.isfinite(raw[key]) and low <= raw[key] <= high
        for key, low, high in (("latitude", -90, 90), ("longitude", -180, 180),
            ("accuracy_meters", 0, float(current_app.config["LOGIN_GPS_MAX_ACCURACY_METERS"]))))
    auth_stage("location_received", consent_received=isinstance(raw, dict) and raw.get("location_consent") is True,
               coordinates_valid=coordinates_valid, fingerprint_received=isinstance(raw, dict) and bool(raw.get("fingerprint")))


def validate_login_location(user_id: str) -> dict:
    raw = request.get_json(silent=True) or {}
    log_location_receipt(raw)
    if not isinstance(raw, dict) or raw.get("location_consent") is not True:
        raise LoginLocationError("Location consent is required for employee portal access.")
    now = utcnow()
    if not current_app.testing and not current_app.config.get("DEMO_MODE"):
        local = _local_development_request()
        secure_cookie = bool(current_app.config.get("SESSION_COOKIE_SECURE"))
        reason = None
        if not request.is_secure:
            reason = "request_scheme_not_https"
        elif not secure_cookie:
            reason = "session_cookie_not_secure"
        log_transport_diagnostic(request_secure=request.is_secure, cookie_secure=secure_cookie,
                                 proxy_trusted=bool(request.environ.get("moneda.proxy_peer_trusted")),
                                 session_cookie_present=bool(request.cookies.get(current_app.config.get("SESSION_COOKIE_NAME", "session"))),
                                 scheme=request.scheme, failure_reason=reason)
        auth_stage("transport_validation", local_development=local, secure_request=request.is_secure,
                   secure_cookie=secure_cookie, proxy_trusted=bool(request.environ.get("moneda.proxy_peer_trusted")),
                   session_cookie_present=bool(request.cookies.get(current_app.config.get("SESSION_COOKIE_NAME", "session"))),
                   validation_failed=bool(reason and not local))
        if not local and reason:
            raise LoginLocationError("HTTPS and secure session cookies are required for location login.")
    for field, minimum, maximum in (("latitude", -90, 90), ("longitude", -180, 180),
                                    ("accuracy_meters", 0, float(current_app.config["LOGIN_GPS_MAX_ACCURACY_METERS"]))):
        value = raw.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= maximum:
            raise LoginLocationError(f"A valid {field.replace('_', ' ')} is required. Enable accurate location and retry.")
    location_time = _timestamp(raw.get("location_timestamp"), "GPS")
    consent_time = _timestamp(raw.get("consent_timestamp"), "consent")
    if not -30 <= (now - location_time).total_seconds() <= current_app.config["LOGIN_GPS_MAX_AGE_SECONDS"]:
        raise LoginLocationError("A fresh GPS reading is required. Retry sign in.")
    if not -30 <= (now - consent_time).total_seconds() <= 900:
        raise LoginLocationError("Confirm location consent again and retry sign in.")
    version = current_app.config["LOGIN_LOCATION_POLICY_VERSION"]
    if raw.get("consent_policy_version") != version:
        raise LoginLocationError("Review the current location notice and confirm consent.")
    if not isinstance(raw.get("fingerprint"), str) or not re.fullmatch(r"[a-f0-9]{32}", raw["fingerprint"]):
        raise LoginLocationError("Browser identification is required. Reload and retry sign in.")
    info = raw.get("device_info")
    if not isinstance(info, dict) or not isinstance(info.get("user_agent"), str) or len(info["user_agent"]) > 1000:
        raise LoginLocationError("Valid browser information is required.")
    store = current_app.extensions["store"]
    if store.find_one("login_events", {"user_id": user_id, "location_timestamp": location_time}):
        raise LoginLocationError("This GPS report has already been used. Obtain a fresh reading.")
    result = {"latitude": float(raw["latitude"]), "longitude": float(raw["longitude"]),
              "accuracy_meters": float(raw["accuracy_meters"]), "location_timestamp": location_time,
              "location_source": "browser_gps", "reported_location": True,
              "location_consent": True, "consent_timestamp": consent_time,
              "consent_recorded_at": now, "consent_policy_version": version,
              "fingerprint": raw["fingerprint"], "fingerprint_source": "fingerprintjs_oss",
              "fingerprint_is_hardware_id": False}
    # Do not persist the fingerprint entropy components or arbitrary client
    # browser metadata. Existing server-side UA parsing remains authoritative.
    try:
        address = reverse_geocode(result["latitude"], result["longitude"])
    except Exception:
        address = {"location_address": None, "reverse_geocoding_provider": "unavailable", "reverse_geocoded_at": None}
    g.login_location = {**result, **address}
    auth_stage("location_validation", consent_received=True, coordinates_valid=True, location_valid=True)
    return g.login_location


def reverse_geocode(latitude: float, longitude: float) -> dict:
    empty = {"location_address": None, "gps_city": None, "gps_state": None,
             "gps_country": None, "reverse_geocoding_provider": "unconfigured",
             "reverse_geocoded_at": None}
    url = str(current_app.config.get("GPS_REVERSE_GEOCODER_URL") or "").strip()
    if not url:
        return empty
    parsed = urlsplit(url)
    # The public instance forbids personal/confidential data. Use a private
    # Nominatim deployment or an explicitly contracted compatible provider.
    if (parsed.hostname or "").rstrip(".").lower() == "nominatim.openstreetmap.org" or parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        return {**empty, "reverse_geocoding_provider": "configuration_rejected"}
    now = utcnow()
    store = current_app.extensions["store"]
    key = hashlib.sha256(f"{url}|{latitude:.5f}|{longitude:.5f}".encode()).hexdigest()
    cached = store.find_one("location_geocode_cache", {"_id": key, "expires_at": {"$gt": now}})
    if cached:
        return cached["result"]
    # Shared Mongo compare-and-set rate limit across workers. Skip enrichment
    # while busy rather than delaying a valid login or exceeding provider QPS.
    store.upsert_one("location_geocode_limits", {"_id": "reverse"}, {"next_at": now})
    if not store.update_one("location_geocode_limits", {"_id": "reverse", "next_at": {"$lte": now}},
                            {"next_at": now + timedelta(seconds=1)}):
        return {**empty, "reverse_geocoding_provider": "rate_limited"}
    result = {**empty, "reverse_geocoding_provider": "nominatim_compatible"}
    try:
        import requests
        response = requests.get(url, params={"format": "jsonv2", "lat": latitude, "lon": longitude,
                                             "addressdetails": 1, "accept-language": "en"},
                                headers={"User-Agent": "MonedaEmployeePortal/1.0 (private reverse geocoding)"},
                                timeout=2, allow_redirects=False)
        if response.status_code == 429:
            store.update_one("location_geocode_limits", {"_id": "reverse"}, {"next_at": now + timedelta(seconds=60)})
        if response.ok and response.status_code == 200:
            payload = response.json()
            address = payload.get("address") or {}
            def text(value):
                return str(value)[:1000] if value else None
            result.update(location_address=text(payload.get("display_name")),
                          gps_city=text(address.get("city") or address.get("town") or address.get("village")),
                          gps_state=text(address.get("state") or address.get("region")),
                          gps_country=text(address.get("country")), reverse_geocoded_at=now)
    except Exception:
        # Never log a coordinate-bearing URL or provider exception body.
        result["reverse_geocoding_provider"] = "unavailable"
    seconds = 86400 if result["reverse_geocoded_at"] else 60
    store.update_one("location_geocode_cache", {"_id": key},
                     {"result": result, "expires_at": now + timedelta(seconds=seconds)}, upsert=True)
    return result


def record_login_event(user: dict, device: dict, client: dict, now) -> dict:
    from app.middleware.client_ip import get_client_ip, log_ip_capture
    report = getattr(g, "login_location", None)
    if not report:
        raise LoginLocationError("Fresh consented GPS is required for login.")
    public_ip = get_client_ip()
    try:
        event = current_app.extensions["store"].insert_one("login_events", {
            **report, **client, "user_id": str(user["_id"]), "device_id": device["_id"],
            "ip_address": public_ip, "device_type": device.get("device_type"),
            "user_agent": request.user_agent.string[:1000], "login_timestamp": now,
            "status": device.get("device_status"),
            "expires_at": now + timedelta(days=current_app.config["LOGIN_LOCATION_RETENTION_DAYS"]),
        })
    except Exception:
        log_ip_capture(stored=False, stage="login_event")
        raise
    log_ip_capture(stored=bool(public_ip and event.get("ip_address") == public_ip), stage="login_event")
    current_app.extensions["store"].update_one("devices", {"_id": device["_id"]},
        {"latest_login_event_id": event["_id"], "fingerprint": report["fingerprint"]})
    device.update(latest_login_event_id=event["_id"], fingerprint=report["fingerprint"], _login_event=event)
    return event


def retained_location(event_id: str | None, user_id: str, device_id: str) -> dict | None:
    if not event_id:
        return None
    event = current_app.extensions["store"].find_one("login_events", {
        "_id": event_id, "user_id": str(user_id), "device_id": device_id,
        "expires_at": {"$gt": utcnow()},
    })
    if not event:
        return None
    return {key: event.get(key) for key in (
        "latitude", "longitude", "accuracy_meters", "location_address", "location_timestamp",
        "location_source", "reported_location", "gps_city", "gps_state", "gps_country",
        "reverse_geocoding_provider", "reverse_geocoded_at", "fingerprint", "ip_address",
        "browser_name", "browser_version", "os_name", "os_version", "device_type", "status",
        "login_timestamp", "location_consent", "consent_timestamp", "consent_policy_version", "approval_result", "approval_decided_at",
    )}
