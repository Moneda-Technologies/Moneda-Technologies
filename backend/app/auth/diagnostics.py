"""Credential-free server-side authentication stage diagnostics."""
import json
import logging
import secrets

from flask import g, has_request_context


def auth_stage(stage: str, **flags) -> None:
    # Deliberately accept only booleans/None, never identifiers, payloads,
    # hashes, GPS coordinates, OTP values, cookies or provider exceptions.
    data = {"stage": stage}
    data.update({key: value for key, value in flags.items() if value is None or isinstance(value, bool)})
    if has_request_context():
        if not getattr(g, "auth_diagnostic_id", None):
            g.auth_diagnostic_id = secrets.token_hex(8)
        data["trace_id"] = g.auth_diagnostic_id
    logging.getLogger("app.auth").info("auth_diagnostic %s", json.dumps(data, sort_keys=True))


def log_transport_diagnostic(*, request_secure: bool, cookie_secure: bool,
                             proxy_trusted: bool, session_cookie_present: bool,
                             scheme: str, failure_reason: str | None = None) -> None:
    """Log safe transport/session metadata; never record any cookie value."""
    fields = {
        "stage": "transport_validation", "scheme": scheme if scheme in {"http", "https"} else "other",
        "request_secure": bool(request_secure), "session_cookie_secure": bool(cookie_secure),
        "session_cookie_httponly": True, "session_cookie_samesite": "Lax",
        "session_cookie_domain_configured": False, "session_cookie_path_root": True,
        "trusted_proxy": bool(proxy_trusted), "session_cookie_present": bool(session_cookie_present),
        "failure_reason": failure_reason,
    }
    try:
        from flask import current_app, request
        cookie_name = str(current_app.config.get("SESSION_COOKIE_NAME") or "session")
        proxy_trusted = bool(request.environ.get("moneda.proxy_peer_trusted", proxy_trusted))
        session_cookie_present = bool(request.cookies.get(cookie_name))
        scheme = request.scheme if request.scheme in {"http", "https"} else "other"
        fields.update({
            "scheme": scheme, "trusted_proxy": proxy_trusted,
            "session_cookie_present": session_cookie_present,
            "session_cookie_domain_configured": bool(current_app.config.get("SESSION_COOKIE_DOMAIN")),
            "session_cookie_httponly": bool(current_app.config.get("SESSION_COOKIE_HTTPONLY")),
            "session_cookie_samesite": str(current_app.config.get("SESSION_COOKIE_SAMESITE") or ""),
            "session_cookie_path_root": current_app.config.get("SESSION_COOKIE_PATH") == "/",
        })
    except RuntimeError:
        pass
    if not failure_reason:
        fields.pop("failure_reason")
    logging.getLogger("app.auth").info("auth_transport_diagnostic %s", json.dumps(fields, sort_keys=True))
