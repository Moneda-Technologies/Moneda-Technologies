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
