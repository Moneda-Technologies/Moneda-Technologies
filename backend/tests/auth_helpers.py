from __future__ import annotations
from datetime import datetime, timezone


def fresh_location_report():
    now = datetime.now(timezone.utc).isoformat()
    return {"location_consent": True, "consent_timestamp": now, "consent_policy_version": "2026-11-27",
            "latitude": 12.0, "longitude": 77.0, "accuracy_meters": 15,
            "location_timestamp": now, "fingerprint": "a" * 32,
            "device_info": {"user_agent": "synthetic-test-browser"}}

def complete_password_otp_login(app, client, identifier: str, password: str):
    """Sign in through the production password authentication path.

    Password login is intentionally independent from email OTP. The second
    tuple value is retained for existing device tests that only assert a
    successful response object.
    """
    login = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert login.status_code == 200
    assert login.json["data"]["next_step"] in {"company-selection", "customer-selection", "device-approval-pending"}
    return login, login


def security_headers(client):
    with client.session_transaction() as cookie:
        return {"X-CSRF-Token": cookie.get("csrf_token", "")}


def seed_authenticated_session(app, client, user_id):
    """Explicit fixture for authorization tests that do not exercise login.

    Model a valid approved device AND ledger session. Production never accepts
    a cookie containing only a user ID, and tests must not rely on that shortcut.
    """
    import secrets
    from flask import session
    from app.devices.lifecycle import create_session
    from app.repositories.store import utcnow
    store = app.extensions["store"]
    user = store.find_one("users", {"_id": user_id})
    device = store.insert_one("devices", {"user_id": user_id, "token_hash": secrets.token_hex(32),
        "device_ref": f"TEST-{secrets.token_hex(6)}", "device_status": "approved", "registered_at": utcnow(), "last_seen_at": utcnow()})
    with app.test_request_context():
        session.update(user_id=user_id, role_id=user.get("role_id"), device_id=device["_id"])
        create_session(user, device)
        values = dict(session)
    with client.session_transaction() as cookie:
        cookie.update(values)
    return client


def approve_pending_device(app, device):
    reviewer = app.test_client()
    seed_authenticated_session(app, reviewer, "user-demo-admin")
    response = reviewer.post(f"/api/v1/admin/users/{device['user_id']}/devices/{device.get('device_ref') or device['_id']}/approve",
        json={}, headers=security_headers(reviewer))
    assert response.status_code == 200, response.json
    return reviewer
