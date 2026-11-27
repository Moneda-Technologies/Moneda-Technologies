from __future__ import annotations

import pytest
import re
from flask import jsonify, request
from werkzeug.security import generate_password_hash

from auth_helpers import fresh_location_report
from app.middleware.client_ip import TrustedProxyFix
from app.auth.login_location import LoginLocationError, validate_login_location


@pytest.fixture()
def gps_user(app):
    app.config.update(DEVICE_ACCESS_MODE="any_authorized_device", GPS_REVERSE_GEOCODER_URL="")
    store = app.extensions["store"]
    store.insert_one("users", {"_id": "gps-user", "username": "gps-user", "name": "GPS User",
        "email": "gps-user@monedatechnologies.com", "role_id": "user", "active": True,
        "password_hash": generate_password_hash("Secure123")})
    client = app.test_client()
    client.auto_login_location = False
    return client, store


def _production(app):
    app.config.update(TESTING=False, DEMO_MODE=False, ENVIRONMENT="production",
                      SESSION_COOKIE_SECURE=True, LOCAL_HTTP_LOGIN_ENABLED=False)


def test_direct_https_location_login_transport_passes(gps_user, app):
    _production(app)
    with app.test_request_context("/", base_url="https://localhost", json=fresh_location_report()):
        assert validate_login_location("gps-user")["location_consent"] is True


def test_http_location_login_remains_blocked(gps_user, app):
    _production(app)
    with app.test_request_context("/", base_url="http://localhost", json=fresh_location_report()):
        with pytest.raises(LoginLocationError, match="HTTPS and secure session cookies"):
            validate_login_location("gps-user")


def test_local_http_mode_requires_explicit_development_opt_in(gps_user, app):
    app.config.update(TESTING=False, DEMO_MODE=False, ENVIRONMENT="development",
                      SESSION_COOKIE_SECURE=False, LOCAL_HTTP_LOGIN_ENABLED=False,
                      FRONTEND_ORIGIN="http://localhost:3005")
    with app.test_request_context("/", base_url="http://localhost:5005",
                                  environ_base={"REMOTE_ADDR": "127.0.0.1"},
                                  json=fresh_location_report()):
        with pytest.raises(LoginLocationError, match="HTTPS and secure session cookies"):
            validate_login_location("gps-user")


def test_untrusted_forwarded_https_header_does_not_make_http_secure(gps_user, app):
    _production(app)
    with app.test_request_context("/", base_url="http://localhost",
                                 headers={"X-Forwarded-Proto": "https"},
                                 json=fresh_location_report()):
        assert request.is_secure is False
        with pytest.raises(LoginLocationError, match="HTTPS and secure session cookies"):
            validate_login_location("gps-user")


def test_trusted_reverse_proxy_https_location_login_passes(gps_user, app):
    _production(app)
    app.config.update(TRUSTED_PROXY_IPS="127.0.0.1", TRUSTED_PROXY_HOPS=1,
                      TRUSTED_PROXY_PROTO_HOPS=1)
    app.wsgi_app = TrustedProxyFix(app.wsgi_app, app.config)

    def validate():
        validate_login_location("gps-user")
        return jsonify(secure=request.is_secure)

    app.add_url_rule("/__test/trusted-https", view_func=validate, methods=["POST"])
    response = app.test_client().post(
        "/__test/trusted-https", base_url="http://localhost",
        headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "8.8.8.8"},
        environ_overrides={"REMOTE_ADDR": "127.0.0.1"}, json=fresh_location_report())
    assert response.status_code == 200
    assert response.json["secure"] is True


def test_secure_cookie_is_issued_and_session_returns_over_https(gps_user, app):
    client, _store = gps_user
    app.config["SESSION_COOKIE_SECURE"] = True
    response = client.post("/api/v1/auth/login", base_url="https://localhost",
                           json={"identifier": "gps-user", "password": "Secure123",
                                 **fresh_location_report()})
    assert response.status_code == 200
    cookie = "\n".join(response.headers.getlist("Set-Cookie"))
    assert "session=" in cookie
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert client.get("/api/v1/me", base_url="https://localhost").status_code == 200


def test_otp_login_issues_secure_cookie_and_session_returns_over_https(gps_user, app):
    client, store = gps_user
    store.update_one("users", {"_id": "gps-user"}, {"role_id": "superadmin"})
    app.config["SESSION_COOKIE_SECURE"] = True
    email = "gps-user@monedatechnologies.com"
    requested = client.post("/api/v1/auth/request-otp", base_url="https://localhost",
                            json={"email": email, "purpose": "login"})
    assert requested.status_code == 200
    message = app.extensions["email_provider"].messages[-1]["html"]
    code = re.search(r"<strong>(\d{6})</strong>", message).group(1)
    verified = client.post("/api/v1/auth/verify-otp", base_url="https://localhost",
                           json={"email": email, "purpose": "login", "code": code,
                                 **fresh_location_report()})
    assert verified.status_code == 200
    cookie = "\n".join(verified.headers.getlist("Set-Cookie"))
    assert "session=" in cookie and "Secure" in cookie and "HttpOnly" in cookie
    assert client.get("/api/v1/me", base_url="https://localhost").status_code == 200


def test_missing_session_cookie_does_not_authenticate(gps_user):
    client, _store = gps_user
    assert client.get("/api/v1/me").status_code == 401

