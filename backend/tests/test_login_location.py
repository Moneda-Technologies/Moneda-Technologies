from datetime import timedelta
import json
import re

import pytest
from werkzeug.security import generate_password_hash

from auth_helpers import fresh_location_report
from app.repositories.store import utcnow
from app.auth.login_location import reverse_geocode


@pytest.fixture()
def gps_user(app):
    app.config["DEVICE_ACCESS_MODE"] = "approved_devices_only"
    app.config["GPS_REVERSE_GEOCODER_URL"] = ""
    store = app.extensions["store"]
    store.insert_one("users", {"_id": "gps-user", "username": "gps-user", "name": "GPS User",
        "email": "gps-user@monedatechnologies.com", "role_id": "user", "active": True,
        "password_hash": generate_password_hash("Secure123")})
    client = app.test_client()
    client.auto_login_location = False
    return client, store


def login(client, **report):
    return client.post("/api/v1/auth/login", json={"identifier": "gps-user", "password": "Secure123", **report})


@pytest.mark.parametrize("changes", [
    {"location_consent": False}, {"location_consent": "true"}, {"latitude": None},
    {"longitude": 181}, {"latitude": -91}, {"latitude": "12"}, {"latitude": True},
    {"accuracy_meters": -1}, {"accuracy_meters": 1001}, {"accuracy_meters": None},
    {"location_timestamp": "bad"}, {"location_timestamp": "2000-01-01T00:00:00Z"},
    {"consent_timestamp": "bad"}, {"consent_policy_version": "old"},
    {"fingerprint": ""}, {"fingerprint": "physical-hardware-id"}, {"device_info": "bad"},
])
def test_malformed_gps_and_consent_rejected_before_registration(gps_user, changes):
    client, store = gps_user
    response = login(client, **{**fresh_location_report(), **changes})
    assert response.status_code == 422
    assert store.count("devices", {"user_id": "gps-user"}) == 0
    assert store.count("login_events", {"user_id": "gps-user"}) == 0
    assert store.count("login_approvals", {"user_id": "gps-user"}) == 0
    assert store.count("audit_logs", {"action": "DEVICE_LOGIN_ATTEMPT"}) == 0
    with client.session_transaction() as session:
        assert not session.get("user_id")


def test_direct_api_without_consent_cannot_login(gps_user):
    client, _ = gps_user
    assert login(client).status_code == 422


def test_invalid_credentials_do_not_store_gps_or_register_devices(gps_user):
    client, store = gps_user
    response = client.post("/api/v1/auth/login", json={"identifier": "gps-user", "password": "wrong", **fresh_location_report()})
    assert response.status_code == 401
    assert store.count("login_events", {}) == store.count("devices", {}) == 0


def test_repeat_approved_device_gets_fresh_distinct_history_and_fingerprint_signal(gps_user, app):
    client, store = gps_user
    first = fresh_location_report()
    assert login(client, **first).json["data"]["application_access"] is False
    device = store.find_one("devices", {"user_id": "gps-user"})
    approval = store.find_one("login_approvals", {"device_id": device["_id"]})
    assert approval["login_event_id"] == device["latest_login_event_id"]
    email = app.extensions["email_provider"].messages[-1]["html"]
    assert "GPS location (reported by browser)" in email and "12.0, 77.0" in email
    assert "query=12.0%2C77.0" in email
    store.update_one("devices", {"_id": device["_id"]}, {"device_status": "approved"})
    second = {**fresh_location_report(), "latitude": 13.0, "fingerprint": "b" * 32}
    assert login(client, **second).json["data"]["application_access"] is True
    assert store.count("devices", {"user_id": "gps-user"}) == 1
    assert store.count("login_approvals", {"user_id": "gps-user"}) == 1
    reports = store.list("login_events", {"user_id": "gps-user"}, direction=1, limit=100)[0]
    assert [r["latitude"] for r in reports] == [12, 13]
    assert [r["fingerprint"] for r in reports] == ["a" * 32, "b" * 32]
    assert all(r["location_source"] == "browser_gps" and r["reported_location"] for r in reports)
    assert all(r["location_consent"] and r["expires_at"] > r["login_timestamp"] for r in reports)
    assert "13.0, 77.0" in app.extensions["email_provider"].messages[-1]["html"]
    # An existing approved device cannot reuse its previous GPS report.
    assert login(client, **second).status_code == 422
    assert login(client).status_code == 422
    assert "latitude" not in json.dumps(client.get("/api/v1/me").json)


def test_revoked_device_does_not_gain_access_with_valid_gps(gps_user):
    client, store = gps_user
    assert login(client, **fresh_location_report()).status_code == 200
    device = store.find_one("devices", {"user_id": "gps-user"})
    store.update_one("devices", {"_id": device["_id"]}, {"device_status": "revoked"})
    response = login(client, **fresh_location_report())
    assert response.status_code == 200
    assert response.json["data"]["application_access"] is False


@pytest.mark.parametrize("role", ["admin", "superadmin"])
def test_privileged_roles_still_require_gps_but_not_device_approval(gps_user, role):
    client, store = gps_user
    store.update_one("users", {"_id": "gps-user"}, {"role_id": role})
    assert login(client).status_code == 422
    assert login(client, **fresh_location_report()).json["data"]["application_access"] is True
    assert store.count("login_approvals", {"user_id": "gps-user"}) == 0


def test_precise_history_authorization_and_expiry(gps_user, app):
    client, store = gps_user
    assert login(client, **fresh_location_report()).status_code == 200
    assert client.get("/api/v1/admin/users/gps-user/devices").status_code == 403
    admin = app.test_client()
    assert admin.post("/api/v1/auth/demo", json={}).status_code == 200
    response = admin.get("/api/v1/admin/users/gps-user/devices")
    row = response.json["data"]["items"][0]
    assert row["location_report"]["latitude"] == 12
    assert row["history"][0]["location_report"]["longitude"] == 77
    device = store.find_one("devices", {"user_id": "gps-user"})
    assert "latitude" not in device and "latitude" not in json.dumps(device["device_history"], default=str)
    store.update_one("login_events", {"_id": device["latest_login_event_id"]}, {"expires_at": utcnow() - timedelta(seconds=1)})
    row = admin.get("/api/v1/admin/users/gps-user/devices").json["data"]["items"][0]
    assert row["location_report"] is None
    assert row["history"] and row["history"][0]["location_report"] is None


def test_geocoding_failure_preserves_login(gps_user, monkeypatch):
    from app.auth import login_location
    client, store = gps_user
    def unavailable(*args):
        raise RuntimeError("provider offline")
    monkeypatch.setattr(login_location, "reverse_geocode", unavailable)
    assert login(client, **fresh_location_report()).status_code == 200
    assert store.find_one("login_events", {"user_id": "gps-user"})["latitude"] == 12


@pytest.mark.parametrize("status", [200, 429, 503])
def test_private_reverse_geocoder_parameters_cache_and_rate_limit(app, monkeypatch, status):
    import requests
    from types import SimpleNamespace
    calls = []
    def get(url, **kwargs):
        calls.append(kwargs)
        assert url == "https://private-geocoder.example/reverse"
        assert kwargs["params"] == {"format": "jsonv2", "lat": 12, "lon": 77, "addressdetails": 1, "accept-language": "en"}
        assert kwargs["allow_redirects"] is False
        return SimpleNamespace(ok=status == 200, status_code=status,
            json=lambda: {"display_name": "Synthetic address", "address": {"city": "Test", "state": "Test", "country": "Test"}})
    monkeypatch.setattr(requests, "get", get)
    app.config["GPS_REVERSE_GEOCODER_URL"] = "https://private-geocoder.example/reverse"
    with app.app_context():
        result = reverse_geocode(12, 77)
        assert reverse_geocode(12, 77) == result
        assert len(calls) == 1
        assert reverse_geocode(14, 78)["reverse_geocoding_provider"] == "rate_limited"
        assert bool(result["location_address"]) is (status == 200)


def test_public_nominatim_is_not_used_for_employee_gps(app, monkeypatch):
    import requests
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: pytest.fail("Precise employee GPS must not go to public Nominatim"))
    app.config["GPS_REVERSE_GEOCODER_URL"] = "https://nominatim.openstreetmap.org/reverse"
    with app.app_context():
        assert reverse_geocode(12, 77)["reverse_geocoding_provider"] == "configuration_rejected"


@pytest.mark.parametrize("with_gps", [False, True])
def test_otp_session_creation_requires_gps(gps_user, app, with_gps):
    client, store = gps_user
    store.update_one("users", {"_id": "gps-user"}, {"role_id": "superadmin"})
    email = "gps-user@monedatechnologies.com"
    assert client.post("/api/v1/auth/request-otp", json={"email": email, "purpose": "login"}).status_code == 200
    code = re.search(r"<strong>(\d{6})</strong>", app.extensions["email_provider"].messages[-1]["html"]).group(1)
    response = client.post("/api/v1/auth/verify-otp", json={"email": email, "purpose": "login", "code": code,
        **(fresh_location_report() if with_gps else {})})
    assert response.status_code == (200 if with_gps else 422)
    assert store.count("login_events", {"user_id": "gps-user"}) == int(with_gps)


def test_emergency_and_demo_do_not_bypass_gps(gps_user, app):
    client, store = gps_user
    store.update_one("users", {"_id": "gps-user"}, {"role_id": "superadmin"})
    app.config.update(SUPERADMIN_EMERGENCY_ACCESS_ENABLED=True, SUPERADMIN_EMERGENCY_KEY="synthetic-key")
    response = client.post("/api/v1/auth/superadmin/emergency", json={"identifier": "gps-user", "password": "Secure123", "emergency_key": "synthetic-key"})
    assert response.status_code == 422
    assert client.post("/api/v1/auth/demo", json={}).status_code == 422
    assert store.count("login_events", {}) == 0


def test_https_required_even_with_forged_raw_scheme_header(app):
    from app.auth.login_location import validate_login_location, LoginLocationError
    app.config.update(TESTING=False, DEMO_MODE=False, SESSION_COOKIE_SECURE=True, ENVIRONMENT="production")
    with app.test_request_context("/", base_url="http://localhost", json=fresh_location_report(), headers={"X-Forwarded-Proto": "https"}):
        with pytest.raises(LoginLocationError, match="HTTPS"):
            validate_login_location("test-user")


@pytest.mark.parametrize("peer,proto,expected", [("127.0.0.1", "https", True),
    ("8.8.4.4", "https", False), ("127.0.0.1", "javascript", False)])
def test_proxy_scheme_normalization_uses_verified_peer(peer, proto, expected):
    from flask import Flask, request
    from app.middleware.client_ip import TrustedProxyFix
    app = Flask(__name__)
    app.config.update(TRUSTED_PROXY_IPS="127.0.0.1", TRUSTED_PROXY_HOPS=1, TRUSTED_PROXY_PROTO_HOPS=1)
    app.wsgi_app = TrustedProxyFix(app.wsgi_app, app.config)
    app.add_url_rule("/", view_func=lambda: {"secure": request.is_secure})
    response = app.test_client().get("/", headers={"X-Forwarded-For": "8.8.8.8", "X-Forwarded-Proto": proto},
        environ_overrides={"REMOTE_ADDR": peer})
    assert response.json["secure"] is expected
