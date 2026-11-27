import json
import logging
import re
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from app.auth.service import find_user_by_identifier, verify_password
from app.repositories.store import utcnow
from auth_helpers import fresh_location_report


class MongoLikeUsers:
    """Mongo regexes are case-sensitive unless $options includes i.

    The existing memory store always matches regexes case-insensitively, so
    it cannot catch this specific MongoDB authentication regression.
    """
    def __init__(self, row):
        self.row = row

    def find_one(self, collection, query):
        assert collection == "users"
        for key, expected in query.items():
            value = self.row.get(key)
            if isinstance(expected, dict):
                if not re.search(expected["$regex"], str(value or ""), re.I if "i" in expected.get("$options", "") else 0):
                    return None
            elif value != expected:
                return None
        return self.row.copy()


@pytest.mark.parametrize("identifier", ["mixeduser", "MIXEDUSER", "Username MixedUser", " MixedUser ", "person@example.com", "PERSON@EXAMPLE.COM"])
def test_mongo_identifier_case_normalization(identifier):
    store = MongoLikeUsers({"_id": "user-1", "username": "MixedUser", "email": "Person@Example.com"})
    assert find_user_by_identifier(store, identifier)["_id"] == "user-1"


@pytest.mark.parametrize("method", ["scrypt", "pbkdf2:sha256:1000"])
def test_supported_hashes_verify_without_rewriting(app, method):
    stored = generate_password_hash("Synthetic-Password-123", method=method)
    store = MongoLikeUsers({"_id": "user-1", "username": "MixedUser", "active": True, "password_hash": stored})
    assert verify_password(store, "mixeduser", "Synthetic-Password-123")
    assert verify_password(store, "mixeduser", "incorrect") is None
    assert store.row["password_hash"] == stored


@pytest.mark.parametrize("active,stored", [(False, "scrypt:bad"), ("false", "scrypt:bad"), (True, "invalid-hash"), (True, "scrypt:bad$salt$hash")])
def test_inactive_and_malformed_hashes_fail_closed(app, active, stored):
    store = MongoLikeUsers({"_id": "user-1", "username": "MixedUser", "active": active, "password_hash": stored})
    assert verify_password(store, "mixeduser", "never-log-this-password") is None


def create_user(app, role="admin", active=True):
    app.extensions["store"].insert_one("users", {"_id": "diag-user", "username": "MixedUser", "username_normalized": "mixeduser",
        "email": "diagnostics@monedatechnologies.com", "role_id": role, "active": active,
        "password_hash": generate_password_hash("Synthetic-Password-123")})


def test_safe_stage_logs_and_persistent_session(app, caplog):
    caplog.set_level(logging.INFO, logger="app.auth")
    create_user(app)
    client = app.test_client()
    assert client.get("/api/v1/me").status_code == 401
    response = client.post("/api/v1/auth/login", json={"identifier": "MIXEDUSER", "password": "Synthetic-Password-123"})
    assert response.status_code == 200 and response.json["data"]["application_access"] is True
    me = client.get("/api/v1/me")
    assert me.status_code == 200 and me.json["data"]["user"]["_id"] == "diag-user"
    stages = [json.loads(record.message.split("auth_diagnostic ", 1)[1]) for record in caplog.records if "auth_diagnostic " in record.message]
    assert any(s["stage"] == "password_user_lookup" and s["lookup_succeeded"] and s["account_active"] for s in stages)
    assert any(s["stage"] == "password_verification" and s["password_verified"] for s in stages)
    assert any(s["stage"] == "location_validation" and s["location_valid"] for s in stages)
    assert any(s["stage"] == "device_policy" and s["device_approval_required"] is False for s in stages)
    assert any(s["stage"] == "session_creation" and s["session_established"] for s in stages)
    diagnostic_text = json.dumps(stages)
    assert "Synthetic-Password-123" not in diagnostic_text
    assert "diagnostics@" not in diagnostic_text and "latitude" not in diagnostic_text and "cookie" not in diagnostic_text


@pytest.mark.parametrize("kind", ["unknown", "inactive", "wrong_password"])
def test_credential_failure_has_generic_public_401_and_no_gps_session(app, caplog, kind):
    caplog.set_level(logging.INFO, logger="app.auth")
    create_user(app, active=kind != "inactive")
    client = app.test_client()
    response = client.post("/api/v1/auth/login", json={"identifier": "does-not-exist" if kind == "unknown" else "MixedUser",
        "password": "wrong" if kind == "wrong_password" else "Synthetic-Password-123"})
    assert response.status_code == 401
    assert response.json["message"] == "Invalid username or password"
    assert client.get("/api/v1/me").status_code == 401
    assert app.extensions["store"].count("login_events", {}) == 0


@pytest.mark.parametrize("code_status", ["valid", "invalid", "expired"])
def test_otp_request_is_not_authentication_and_verification_is_required(app, code_status):
    create_user(app, role="superadmin")
    client = app.test_client()
    email = "diagnostics@monedatechnologies.com"
    response = client.post("/api/v1/auth/request-otp", json={"email": email, "purpose": "login"})
    assert response.status_code == 200
    assert client.get("/api/v1/me").status_code == 401
    code = re.search(r"<strong>(\d{6})</strong>", app.extensions["email_provider"].messages[-1]["html"]).group(1)
    if code_status == "expired":
        store = app.extensions["store"]
        row = store.find_one("otp_challenges", {"email": email, "purpose": "login"})
        store.update_one("otp_challenges", {"_id": row["_id"]}, {"expires_at": utcnow() - timedelta(seconds=1)})
    if code_status == "invalid":
        code = "000000" if code != "000000" else "111111"
    response = client.post("/api/v1/auth/verify-otp", json={"email": email.upper(), "purpose": "login", "code": code})
    assert response.status_code == (200 if code_status == "valid" else 400)
    assert client.get("/api/v1/me").status_code == (200 if code_status == "valid" else 401)


def test_loopback_development_http_accepts_valid_gps_without_production_bypass(app):
    from app.auth.login_location import validate_login_location, LoginLocationError
    app.config.update(TESTING=False, DEMO_MODE=False, ENVIRONMENT="development", SESSION_COOKIE_SECURE=False,
                      LOCAL_HTTP_LOGIN_ENABLED=True,
                      FRONTEND_ORIGIN="http://localhost:3005")
    with app.test_request_context("/", base_url="http://localhost:5005", environ_base={"REMOTE_ADDR": "127.0.0.1"}, json=fresh_location_report()):
        assert validate_login_location("test-user")["location_consent"] is True
    app.config["ENVIRONMENT"] = "production"
    with app.test_request_context("/", base_url="http://localhost:5005", environ_base={"REMOTE_ADDR": "127.0.0.1"}, json=fresh_location_report()):
        with pytest.raises(LoginLocationError, match="HTTPS"):
            validate_login_location("test-user")


def test_security_policy_allows_same_origin_gps_and_keeps_camera_microphone_disabled(app):
    response = app.test_client().get("/api/v1/config")
    assert response.status_code == 200
    assert response.headers["Permissions-Policy"] == "camera=(), microphone=(), geolocation=(self)"
