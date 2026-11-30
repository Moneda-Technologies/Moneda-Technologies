"""Regression for email-link GET denial and device-state/identity boundaries."""
import copy
from datetime import timedelta
import re

import pytest
from werkzeug.security import generate_password_hash

from app.repositories.store import utcnow
from auth_helpers import fresh_location_report, seed_authenticated_session, security_headers


@pytest.fixture()
def device_case(app, monkeypatch):
    app.config.update(DEVICE_ACCESS_MODE="approved_devices_only", GPS_REVERSE_GEOCODER_URL="")
    monkeypatch.setattr("app.devices.service.resolve_location", lambda _ip: {
        "city": None, "state": None, "country": None, "country_code": None,
        "location_source": "unavailable", "location_resolved_at": None,
    })
    store = app.extensions["store"]
    store.insert_one("users", {"_id": "denial-user", "username": "denial-user", "name": "Synthetic Device User",
        "email": "denial-user@monedatechnologies.com", "role_id": "user", "active": True,
        "password_hash": generate_password_hash("Synthetic123"), "device_access_mode": "approved_devices_only"})
    return app, store, app.test_client()


def login(client, *, fingerprint="a" * 32, agent="Mozilla/5.0 (Windows NT 10.0) Chrome/131.0"):
    return client.post("/api/v1/auth/login", json={
        "identifier": "denial-user", "password": "Synthetic123", **fresh_location_report(),
        "fingerprint": fingerprint,
    }, headers={"User-Agent": agent}, environ_overrides={"REMOTE_ADDR": "8.8.8.8"})


def approval_token(app):
    messages = [m for m in app.extensions["email_provider"].messages if m["subject"] == "New Moneda device approval required"]
    return re.search(r"/device-approval/([^?'\"]+)", messages[-1]["html"]).group(1)


@pytest.mark.parametrize("path", ["/api/device-approval/", "/api/v1/device-approval/",
                                  "/api/auth/login-approval/", "/api/v1/auth/login-approval/"])
@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize("action", ["approve", "deny"])
def test_email_link_scanning_cannot_decide_access(device_case, path, method, action):
    app, store, client = device_case
    assert login(client).status_code == 200
    token = approval_token(app)
    before = copy.deepcopy(store._data)
    message_count = len(app.extensions["email_provider"].messages)
    response = getattr(app.test_client(), method)(f"{path}{token}?action={action}")
    assert response.status_code == 200
    assert store._data == before
    assert len(app.extensions["email_provider"].messages) == message_count
    if method == "get":
        assert b"Superadmin sign-in required" in response.data
        assert b"records no decision" in response.data


def test_production_sequence_decline_visit_then_accept_visit_can_still_be_confirmed(device_case):
    app, store, client = device_case
    login(client)
    url = f"/api/v1/device-approval/{approval_token(app)}"
    reviewer = seed_authenticated_session(app, app.test_client(), "user-demo-admin")
    assert reviewer.get(url + "?action=deny").status_code == 200
    assert reviewer.get(url + "?action=approve").status_code == 200
    assert store.find_one("devices", {"user_id": "denial-user"})["device_status"] == "pending"
    assert reviewer.post(url, data={"action": "approve"}, headers=security_headers(reviewer)).status_code == 200
    assert client.get("/api/v1/me").json["data"]["application_access"] is True
    assert reviewer.post(url, data={"action": "deny"}, headers=security_headers(reviewer)).status_code == 409


def test_explicit_post_decline_remains_effective_and_reports_reason(device_case):
    app, store, client = device_case
    login(client)
    url = f"/api/v1/device-approval/{approval_token(app)}"
    reviewer = seed_authenticated_session(app, app.test_client(), "user-demo-admin")
    assert reviewer.post(url, data={"action": "deny", "reason": "Synthetic review rejection"}, headers=security_headers(reviewer)).status_code == 200
    assert client.get("/api/v1/me/device-access").json["data"]["device_status"] == "denied"
    assert login(client).status_code == 200
    status = client.get("/api/v1/me/device-access").json["data"]
    assert status["device_status"] == "denied" and status["application_access"] is False
    assert status["denial_reason"] == "Synthetic review rejection"
    assert client.get("/api/v1/customers").status_code == 403
    assert reviewer.post(url, data={"action": "approve"}, headers=security_headers(reviewer)).status_code == 409
    assert store.count("audit_logs", {"action": "DEVICE_DENIED"}) == 1


@pytest.mark.parametrize("method", ["get", "post"])
def test_expired_request_does_not_become_rejected(device_case, method):
    app, store, client = device_case
    login(client)
    token = approval_token(app)
    row = store.find_one("login_approvals", {"user_id": "denial-user"})
    store.update_one("login_approvals", {"_id": row["_id"]}, {"expires_at": utcnow() - timedelta(seconds=1)})
    reviewer = seed_authenticated_session(app, app.test_client(), "user-demo-admin")
    before = copy.deepcopy(store._data)
    response = (app.test_client().get(f"/api/v1/device-approval/{token}?action=deny") if method == "get"
                else reviewer.post(f"/api/v1/device-approval/{token}", json={"action": "deny"}, headers=security_headers(reviewer)))
    assert response.status_code == 410
    assert store._data == before
    assert client.get("/api/v1/me/device-access").json["data"]["device_status"] == "pending"


def test_approval_for_another_account_cannot_consume_or_modify_device(device_case):
    app, store, client = device_case
    login(client)
    token = approval_token(app)
    row = store.find_one("login_approvals", {"user_id": "denial-user"})
    store.update_one("login_approvals", {"_id": row["_id"]}, {"user_id": "foreign-account"})
    reviewer = seed_authenticated_session(app, app.test_client(), "user-demo-admin")
    before = copy.deepcopy(store._data)
    assert reviewer.post(f"/api/v1/device-approval/{token}", json={"action": "approve"}, headers=security_headers(reviewer)).status_code == 410
    assert store._data == before


@pytest.mark.parametrize("role", ["admin", "superadmin", "manager_sales_admin", "user"])
@pytest.mark.parametrize("blocked", ["denied", "revoked"])
def test_explicit_decision_survives_password_relogin_and_role_exemption(device_case, role, blocked):
    app, store, client = device_case
    store.update_one("users", {"_id": "denial-user"}, {"role_id": role})
    assert login(client).status_code == 200
    device = store.find_one("devices", {"user_id": "denial-user"})
    store.update_one("devices", {"_id": device["_id"]}, {"device_status": blocked, "denial_reason": "Synthetic deny", "revoke_reason": "Synthetic revoke"})
    approvals = store.count("login_approvals", {})
    response = login(client)
    assert response.status_code == 200 and response.json["data"]["application_access"] is False
    assert store.count("devices", {"user_id": "denial-user"}) == 1
    assert store.count("login_approvals", {}) == approvals
    assert store.find_one("devices", {"_id": device["_id"]})["device_status"] == blocked
    assert client.get("/api/v1/me/device-access").json["data"]["device_status"] == blocked
    assert client.get("/api/v1/customers").status_code == 403
    events = store.list("login_events", {"user_id": "denial-user"}, limit=10)[0]
    assert len(events) == 2 and all(e["location_consent"] and e["ip_address"] == "8.8.8.8" for e in events)
    assert any(h["action"] == "DEVICE_CREDENTIAL_REJECTED" for h in store.find_one("devices", {"_id": device["_id"]})["device_history"])


@pytest.mark.parametrize("role,expected", [("admin", True), ("superadmin", True), ("user", False), ("manager_sales_admin", False)])
def test_new_device_role_policy_preserves_auditing(device_case, role, expected):
    app, store, client = device_case
    store.update_one("users", {"_id": "denial-user"}, {"role_id": role})
    response = login(client)
    assert response.json["data"]["application_access"] is expected
    assert store.count("login_approvals", {"user_id": "denial-user"}) == (0 if expected else 1)
    event = store.find_one("login_events", {"user_id": "denial-user"})
    assert event["location_consent"] is True and event["ip_address"] == "8.8.8.8"


def test_metadata_and_fingerprint_change_keep_same_approved_credential(device_case):
    app, store, client = device_case
    login(client)
    device = store.find_one("devices", {"user_id": "denial-user"})
    store.update_one("devices", {"_id": device["_id"]}, {"device_status": "approved"})
    assert login(client, fingerprint="b" * 32, agent="Mozilla/5.0 (Windows NT 10.0) Chrome/132.0").json["data"]["application_access"] is True
    assert store.count("devices", {"user_id": "denial-user"}) == 1
    updated = store.find_one("devices", {"_id": device["_id"]})
    assert updated["fingerprint"] == "b" * 32 and updated["browser_version"] == "132.0"


def test_matching_fingerprint_without_credential_does_not_reuse_old_approval(device_case):
    app, store, client = device_case
    login(client)
    old = store.find_one("devices", {"user_id": "denial-user"})
    store.update_one("devices", {"_id": old["_id"]}, {"device_status": "approved"})
    new_browser = app.test_client()
    assert login(new_browser).json["data"]["application_access"] is False
    assert store.count("devices", {"user_id": "denial-user", "fingerprint": "a" * 32}) == 2
    assert store.find_one("devices", {"_id": old["_id"]})["device_status"] == "approved"


def test_duplicate_credential_records_fail_closed_without_repairing_history(device_case):
    app, store, client = device_case
    login(client)
    row = store.find_one("devices", {"user_id": "denial-user"})
    duplicate = {**row, "_id": "synthetic-duplicate", "device_status": "approved"}
    store.insert_one("devices", duplicate)
    before = copy.deepcopy(store._data)
    response = login(client)
    assert response.status_code == 409 and response.json["error"] == "device_records_conflict"
    assert store._data == before
    with client.session_transaction() as state:
        assert not state.get("user_id")


def test_first_registration_race_reuses_winner_without_overwriting_its_state(device_case, monkeypatch):
    app, store, client = device_case
    original = store.upsert_one
    raced = False
    def upsert(collection, query, document):
        nonlocal raced
        if collection == "devices" and not raced:
            raced = True
            store.insert_one("devices", {**document, "_id": "synthetic-race-winner",
                                        "device_history": [{"action": "EXISTING_REGISTRATION"}]})
        return original(collection, query, document)
    monkeypatch.setattr(store, "upsert_one", upsert)
    response = login(client)
    assert response.json["data"]["application_access"] is False
    assert store.count("devices", {"user_id": "denial-user"}) == 1
    assert store.count("login_events", {"user_id": "denial-user"}) == 1
    assert store.find_one("devices", {"_id": "synthetic-race-winner"})["device_history"][0]["action"] == "EXISTING_REGISTRATION"


@pytest.mark.parametrize("role", ["admin", "superadmin", "user"])
def test_foreign_device_id_and_stale_approved_session_never_grant_access(device_case, role):
    app, store, client = device_case
    store.update_one("users", {"_id": "denial-user"}, {"role_id": role})
    login(client)
    foreign = store.insert_one("devices", {"user_id": "another-user", "device_status": "approved"})
    with client.session_transaction() as state:
        state["device_id"] = foreign["_id"]
        state["device_status"] = "approved"
    assert client.get("/api/v1/me/device-access").status_code == 401
    assert client.get("/api/v1/customers").status_code == 401


@pytest.mark.parametrize("state", ["new", "approved", "denied", "revoked"])
def test_email_otp_uses_same_superadmin_device_policy(device_case, state):
    app, store, client = device_case
    store.update_one("users", {"_id": "denial-user"}, {"role_id": "superadmin"})
    if state != "new":
        login(client)
        row = store.find_one("devices", {"user_id": "denial-user"})
        store.update_one("devices", {"_id": row["_id"]}, {"device_status": state})
    requested = client.post("/api/v1/auth/request-otp", json={"email": "denial-user@monedatechnologies.com", "purpose": "login"})
    assert requested.status_code == 200
    message = next(m for m in reversed(app.extensions["email_provider"].messages) if "verification code" in m["html"].lower())
    code = re.search(r"<strong>(\d{6})</strong>", message["html"]).group(1)
    response = client.post("/api/v1/auth/verify-otp", json={
        "email": "denial-user@monedatechnologies.com", "purpose": "login", "code": code, **fresh_location_report(),
    })
    assert response.status_code == 200
    assert response.json["data"]["application_access"] is (state in {"new", "approved"})
    assert store.count("devices", {"user_id": "denial-user"}) == 1


@pytest.mark.parametrize("role", ["admin", "manager_sales_admin", "user"])
def test_device_fix_does_not_expand_existing_superadmin_only_email_otp_policy(device_case, role):
    app, store, client = device_case
    store.update_one("users", {"_id": "denial-user"}, {"role_id": role})
    response = client.post("/api/v1/auth/request-otp", json={"email": "denial-user@monedatechnologies.com", "purpose": "login"})
    assert response.status_code == 403
    assert store.count("devices", {"user_id": "denial-user"}) == 0
