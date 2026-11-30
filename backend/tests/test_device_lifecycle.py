"""Device-slot security regressions: real HTTP sessions plus transactional races."""
import copy
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from app.devices.lifecycle import (LifecycleError, Transaction, active_sessions, atomic,
    create_session, decide_device, effective_limit, policy)
from app.devices.migration import migrate_device_sessions
from app.repositories.store import utcnow
from auth_helpers import fresh_location_report


@pytest.fixture()
def case(app, monkeypatch):
    app.config.update(DEVICE_ACCESS_MODE="approved_devices_only", GPS_REVERSE_GEOCODER_URL="")
    monkeypatch.setattr("app.devices.service.resolve_location", lambda ip: {"label": "Synthetic region", "location_source": "test"})
    store = app.extensions["store"]
    password = generate_password_hash("Synthetic123")
    for uid, role in [("reviewer", "superadmin"), ("reviewer2", "superadmin"), ("employee", "user"), ("admin-first", "admin")]:
        store.insert_one("users", {"_id": uid, "username": uid, "email": f"{uid}@monedatechnologies.com",
            "name": uid, "role_id": role, "active": True, "password_hash": password})
    reviewer = app.test_client()
    assert sign_in(reviewer, "reviewer").json["data"]["application_access"] is True
    return app, store, reviewer


def sign_in(client, uid="employee", **extra):
    return client.post("/api/v1/auth/login", json={"identifier": uid, "password": "Synthetic123", **fresh_location_report(), **extra},
        environ_overrides={"REMOTE_ADDR": "8.8.8.8"})


def device_for(client, store):
    with client.session_transaction() as cookie:
        return store.find_one("devices", {"_id": cookie["device_id"]})


def csrf(client):
    with client.session_transaction() as cookie:
        return {"X-CSRF-Token": cookie["csrf_token"]}


def decide(reviewer, device, action="approve", **payload):
    return reviewer.post(f"/api/v1/device-management/{device['user_id']}/{device['device_ref']}/decision",
        json={"action": action, **payload}, headers=csrf(reviewer))


def active(store, uid="employee"):
    return active_sessions(Transaction(store), uid)


def test_pending_does_not_displace_and_approval_replaces_real_cookie(case):
    app, store, reviewer = case
    first, second = app.test_client(), app.test_client()
    sign_in(first); a = device_for(first, store)
    assert decide(reviewer, a).status_code == 200
    assert first.get("/api/v1/me").json["data"]["application_access"]
    sign_in(second); b = device_for(second, store)
    assert first.get("/api/v1/me").json["data"]["application_access"]
    assert second.get("/api/v1/customers").status_code == 403
    assert len(active(store)) == 1
    assert decide(reviewer, b).status_code == 200
    assert first.get("/api/v1/me").status_code == 401
    assert second.get("/api/v1/me").json["data"]["application_access"]
    assert len(active(store)) == 1
    ended = store.find_one("auth_sessions", {"device_id": a["_id"], "state": "revoked"})
    assert ended["replacement_device_id"] == b["_id"]
    assert store.find_one("devices", {"_id": a["_id"]})["device_status"] == "approved"


def test_denial_preserves_old_session_and_explicit_state(case):
    app, store, reviewer = case
    first, second = app.test_client(), app.test_client()
    sign_in(first); assert decide(reviewer, device_for(first, store)).status_code == 200
    sign_in(second); device = device_for(second, store)
    assert decide(reviewer, device, "deny", reason="Not authorized").status_code == 200
    assert first.get("/api/v1/me").status_code == 200
    sign_in(second)
    assert second.get("/api/v1/me").json["data"]["application_access"] is False
    assert store.count("devices", {"user_id": "employee"}) == 2
    assert len(active(store)) == 1


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 5])
def test_configured_limit_and_newest_device_wins(case, limit):
    app, store, reviewer = case
    response = reviewer.post("/api/v1/device-management/policy", json={"user_id": "employee", "limit": limit, "confirmed": True}, headers=csrf(reviewer))
    assert response.status_code == 200
    clients = []
    for _ in range(limit + 1):
        client = app.test_client(); clients.append(client); sign_in(client)
        assert decide(reviewer, device_for(client, store)).status_code == 200
    assert len(active(store)) == limit
    assert clients[0].get("/api/v1/me").status_code == 401
    assert clients[-1].get("/api/v1/me").json["data"]["application_access"] is True


def test_superadmin_default_two_and_admin_only_first_autoapproved(case):
    app, store, _ = case
    clients = [app.test_client() for _ in range(3)]
    for client in clients:
        assert sign_in(client, "reviewer2").json["data"]["application_access"] is True
    assert len(active(store, "reviewer2")) == 2
    assert clients[0].get("/api/v1/me").status_code == 401
    first, second = app.test_client(), app.test_client()
    assert sign_in(first, "admin-first").json["data"]["application_access"] is True
    assert sign_in(second, "admin-first").json["data"]["application_access"] is False
    assert first.get("/api/v1/me").status_code == 200


def test_admin_logged_out_first_device_does_not_autoapprove_second(case):
    app, store, _ = case
    first, second = app.test_client(), app.test_client()
    sign_in(first, "admin-first")
    assert first.post("/api/v1/auth/logout").status_code == 200
    assert sign_in(second, "admin-first").json["data"]["application_access"] is False
    assert active(store, "admin-first") == []


def test_logout_invalidates_replayed_signed_cookie_and_frees_slot(case):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client); decide(reviewer, device_for(client, store))
    stolen = client.get_cookie(app.config["SESSION_COOKIE_NAME"]).value
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert active(store) == []
    replay = app.test_client(); replay.set_cookie(app.config["SESSION_COOKIE_NAME"], stolen)
    assert replay.get("/api/v1/me").status_code == 401


def test_expired_password_changed_and_legacy_sessions_fail_closed(case):
    app, store, _ = case
    client = app.test_client(); sign_in(client, "reviewer2")
    row = active(store, "reviewer2")[0]
    store.update_one("auth_sessions", {"_id": row["_id"]}, {"expires_at": utcnow() - timedelta(seconds=1)})
    assert client.get("/api/v1/me").status_code == 401
    sign_in(client, "reviewer2")
    store.update_one("users", {"_id": "reviewer2"}, {"password_hash": "changed"})
    assert client.get("/api/v1/me").status_code == 401
    with client.session_transaction() as cookie:
        cookie["user_id"] = "reviewer"
        cookie["role_id"] = "superadmin"
    assert client.get("/api/v1/me").status_code == 401


@pytest.mark.parametrize("limit", [0, 6, True, "5", 1.5, None])
def test_invalid_limits_do_not_modify_database(case, limit):
    _, store, reviewer = case
    before = copy.deepcopy(store._data)
    response = reviewer.post("/api/v1/device-management/policy", json={"user_id": "employee", "limit": limit, "confirmed": True}, headers=csrf(reviewer))
    assert response.status_code == 422
    assert store._data == before


def test_self_limit_admin_authority_csrf_and_foreign_label_are_blocked(case):
    app, store, reviewer = case
    assert reviewer.post("/api/v1/device-management/policy", json={"user_id": "reviewer", "limit": 5, "confirmed": True}, headers=csrf(reviewer)).status_code == 403
    assert reviewer.post("/api/v1/device-management/policy", json={}).status_code == 403
    employee = app.test_client(); sign_in(employee); device = device_for(employee, store)
    assert decide(reviewer, device).status_code == 200
    assert decide(employee, device).status_code == 403
    assert employee.get("/api/v1/device-management?user_id=reviewer").status_code == 403
    assert employee.patch(f"/api/v1/device-management/reviewer/{device['device_ref']}/label", json={"device_display_name": "Hijack"}, headers=csrf(employee)).status_code == 403
    before = copy.deepcopy(store._data)
    assert reviewer.post(f"/api/v1/device-management/employee/{device['device_ref']}/decision", json={"action": "deny"}, headers={**csrf(reviewer), "Origin": "https://evil.invalid"}).status_code == 403
    assert store._data == before


def test_email_links_read_only_and_authenticated_csrf_post(case):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client)
    message = [m for m in app.extensions["email_provider"].messages if m["subject"] == "New Moneda device approval required"][-1]
    token = re.search(r"/device-approval/([^?'\"]+)", message["html"]).group(1)
    path = f"/api/v1/device-approval/{token}"
    before = copy.deepcopy(store._data)
    for alias in ["/api/device-approval/", "/api/v1/device-approval/", "/api/auth/login-approval/", "/api/v1/auth/login-approval/"]:
        for method in ["get", "head"]:
            assert getattr(app.test_client(), method)(f"{alias}{token}?action=deny").status_code == 200
    assert store._data == before
    assert app.test_client().post(path, json={"action": "approve"}).status_code == 401
    assert reviewer.post(path, json={"action": "approve"}).status_code == 403
    assert reviewer.post(path, json={"action": "approve"}, headers=csrf(reviewer)).status_code == 200
    assert reviewer.post(path, json={"action": "deny"}, headers=csrf(reviewer)).status_code == 409


def test_duplicate_decisions_and_concurrent_approvals(case):
    app, store, _ = case
    clients = [app.test_client(), app.test_client()]
    devices = []
    for client in clients:
        sign_in(client); devices.append(device_for(client, store))
    def approve(device):
        with app.app_context():
            try:
                decide_device("employee", device["_id"], "reviewer", "approve")
                return True
            except LifecycleError:
                return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(approve, devices)) == [True, True]
    assert len(active(store)) == 1
    assert store.count("devices", {"user_id": "employee"}) == 2
    assert approve(devices[0]) is False


def test_simultaneous_superadmin_logins_serialize_slots(case):
    app, store, _ = case
    def login_one(_):
        client = app.test_client()
        return sign_in(client, "reviewer2").status_code
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(login_one, range(4))) == [200] * 4
    assert len(active(store, "reviewer2")) == 2


def test_duplicate_credentials_and_fingerprint_collisions(case):
    app, store, reviewer = case
    a, b = app.test_client(), app.test_client()
    report = fresh_location_report()
    sign_in(a, fingerprint=report["fingerprint"]); decide(reviewer, device_for(a, store))
    sign_in(b, fingerprint=report["fingerprint"])
    assert b.get("/api/v1/me").json["data"]["application_access"] is False
    device = device_for(a, store)
    store.insert_one("devices", {**device, "_id": "duplicate"})
    before = store.count("devices", {})
    assert sign_in(a).status_code == 409
    assert store.count("devices", {}) == before


def test_names_preserve_identity_and_history_migration(case):
    app, store, reviewer = case
    client = app.test_client()
    report = fresh_location_report()
    sign_in(client, device_info={**report["device_info"], "declared_device_type": "Laptop", "device_display_name": "Office Laptop"})
    device = device_for(client, store)
    assert device["declared_device_type"] == "Laptop"
    assert decide(reviewer, device).status_code == 200
    assert client.patch(f"/api/v1/device-management/employee/{device['device_ref']}/label", json={"device_display_name": "Personal Laptop", "declared_device_type": "Laptop"}, headers=csrf(client)).status_code == 200
    saved = device_for(client, store)
    assert saved["token_hash"] == device["token_hash"]
    assert saved["registered_at"] == device["registered_at"]
    assert saved["device_status"] == "approved"
    before = copy.deepcopy(store.list("devices", {}, limit=1000)[0])
    migrate_device_sessions(store)
    second = migrate_device_sessions(store)
    assert second["already_applied"]
    for old in before:
        after = store.find_one("devices", {"_id": old["_id"]})
        assert after["device_status"] == old["device_status"]
        assert after["registered_at"] == old["registered_at"]
        assert after["device_history"] == old["device_history"]


def test_approval_failure_rolls_back_every_write(case, monkeypatch):
    app, store, _ = case
    client = app.test_client(); sign_in(client); device = device_for(client, store)
    before = copy.deepcopy(store._data)
    original = store.insert_one
    def fail(collection, value):
        if collection == "audit_logs":
            raise RuntimeError("Synthetic persistence failure")
        return original(collection, value)
    monkeypatch.setattr(store, "insert_one", fail)
    with app.app_context(), pytest.raises(RuntimeError):
        decide_device("employee", device["_id"], "reviewer", "approve")
    assert store._data == before


def test_role_demotion_preserves_limit_and_revoked_credentials_never_autoapprove(case):
    app, store, reviewer = case
    clients = [app.test_client(), app.test_client()]
    for client in clients: sign_in(client, "reviewer2")
    store.update_one("users", {"_id": "reviewer2"}, {"role_id": "user"})
    clients[-1].get("/api/v1/me")
    assert len(active(store, "reviewer2")) == 2
    device = device_for(clients[-1], store)
    assert decide(reviewer, device, "revoke", reason="Security review").status_code == 200
    store.update_one("users", {"_id": "reviewer2"}, {"role_id": "superadmin"})
    assert sign_in(clients[-1], "reviewer2").json["data"]["application_access"] is False


def test_pending_notifications_link_without_deciding_and_history_ip_is_original(case):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client)
    device = device_for(client, store)
    notification = store.find_one("notifications", {"user_id": "reviewer", "type": "device_approval_required"})
    assert notification["device_id"] == device["device_ref"]
    assert notification["target_user_id"] == "employee"
    assert notification["href"] == "/login-devices"
    assert decide(reviewer, device).status_code == 200
    workspace = reviewer.get("/api/v1/device-management?user_id=employee").json["data"]
    assert workspace["active_count"] == workspace["limit"] == 1
    assert workspace["items"][0]["login_events"][0]["ip_address"] == "8.8.8.8"
    assert workspace["items"][0]["location_report"]
    assert "password_snapshot" not in str(workspace)
    own = client.get("/api/v1/device-management").json["data"]
    assert own["can_view_gps"] is False
    assert "latitude" not in str(own) and "longitude" not in str(own)


def test_same_pending_request_two_reviewers_first_decision_wins(case):
    app, store, _ = case
    client = app.test_client(); sign_in(client); device = device_for(client, store)
    def decision(actor):
        with app.app_context():
            try:
                decide_device("employee", device["_id"], actor, "approve")
                return 200
            except LifecycleError as exc:
                return exc.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(decision, ["reviewer", "reviewer2"])) == [200, 409]
    assert len(active(store)) == 1
    assert store.count("audit_logs", {"action": "DEVICE_APPROVED", "metadata.device_id": device["_id"]}) == 1


def test_same_credential_simultaneous_session_creation_keeps_single_active_session(case):
    app, store, _ = case
    client = app.test_client(); sign_in(client, "reviewer2"); device = device_for(client, store)
    user = store.find_one("users", {"_id": "reviewer2"})
    def establish(_):
        with app.test_request_context():
            create_session(user, device)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(establish, range(3)))
    assert len(active(store, "reviewer2")) == 1
    assert store.count("devices", {"user_id": "reviewer2"}) == 1


def test_role_default_updates_are_rejected_without_changing_limits(case):
    app, store, reviewer = case
    clients = [app.test_client(), app.test_client()]
    for client in clients: sign_in(client, "reviewer2")
    response = reviewer.post("/api/v1/device-management/policy", json={"ordinary_default": 3, "superadmin_default": 1, "confirmed": True}, headers=csrf(reviewer))
    assert response.status_code == 422
    assert len(active(store, "reviewer2")) == 2
    tx = Transaction(store)
    assert effective_limit(store.find_one("users", {"_id": "reviewer"}), policy(tx)) == 2
    assert store.count("audit_logs", {"action": "DEVICE_DEFAULT_POLICY_CHANGED"}) == 0


def test_role_change_api_preserves_individual_limit_and_active_sessions(case):
    app, store, _ = case
    from app.admin.user_policy import save_user_update
    for _ in range(2): sign_in(app.test_client(), "reviewer2")
    target = store.find_one("users", {"_id": "reviewer2"})
    save_user_update(store, actor_id="reviewer", target=target, changes={"role_id": "user"})
    assert len(active(store, "reviewer2")) == 2
    assert store.find_one("users", {"_id": "reviewer2"})["device_limit"] == 2


@pytest.mark.parametrize("payload", [[{"action": "approve"}], {"$set": {"device_status": "approved"}}])
def test_crafted_security_payload_cannot_write(case, payload):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client); device = device_for(client, store)
    before = copy.deepcopy(store._data)
    response = reviewer.post(f"/api/v1/device-management/employee/{device['device_ref']}/decision", json=payload, headers=csrf(reviewer))
    assert response.status_code == 422
    assert store._data == before


def test_own_session_revoke_and_bulk_confirmation(case):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client); decide(reviewer, device_for(client, store))
    row = active(store)[0]
    assert client.post("/api/v1/device-management/employee/sessions/revoke", json={"all": True}, headers=csrf(client)).status_code == 422
    assert client.post("/api/v1/device-management/employee/sessions/revoke", json={"session_id": row["_id"]}, headers=csrf(client)).status_code == 200
    assert client.get("/api/v1/me").status_code == 401
    assert active(store) == []


def test_no_transaction_fallback_on_mongo_failure():
    class UnsupportedMongo:
        def start_session(self):
            raise RuntimeError("Transactions unavailable")
    class Store:
        client = UnsupportedMongo()
    executed = []
    with pytest.raises(RuntimeError, match="Transactions unavailable"):
        atomic(Store(), lambda tx: executed.append(tx))
    assert executed == []


def test_revocation_seen_by_independent_backend_app(case):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client); device = device_for(client, store)
    decide(reviewer, device)
    from app import create_app
    from app.config import TestConfig
    other_app = create_app(TestConfig)
    other_app.extensions["store"] = store
    other_client = other_app.test_client()
    other_client.set_cookie(app.config["SESSION_COOKIE_NAME"], client.get_cookie(app.config["SESSION_COOKIE_NAME"]).value)
    assert other_client.get("/api/v1/me").json["data"]["application_access"] is True
    assert decide(reviewer, device, "revoke", reason="Cross-worker revocation").status_code == 200
    assert other_client.get("/api/v1/customers").status_code == 401
    assert other_client.get("/api/v1/me").status_code == 401


@pytest.mark.parametrize("role,uid", [("admin", "admin-first"), ("superadmin", "reviewer2")])
def test_reinstatement_never_silently_autoapproves_privileged_device(case, role, uid):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client, uid); device = device_for(client, store)
    assert decide(reviewer, device, "revoke", reason="Review").status_code == 200
    assert decide(reviewer, device, "reinstate", reason="Retry with manual review").status_code == 200
    assert sign_in(client, uid).json["data"]["application_access"] is False
    assert decide(reviewer, device).status_code == 200
    assert client.get("/api/v1/me").json["data"]["application_access"] is True


def test_admin_first_device_marker_does_not_move_on_timestamp_collision(case):
    app, store, _ = case
    client = app.test_client(); sign_in(client, "admin-first")
    device = device_for(client, store)
    assert store.find_one("users", {"_id": "admin-first"})["admin_first_device_id"] == device["_id"]
    other = store.insert_one("devices", {"_id": "000-earlier-sorting-id", "user_id": "admin-first", "token_hash": "another-credential",
        "registered_at": device["registered_at"], "device_status": "pending"})
    with app.test_request_context():
        result = create_session(store.find_one("users", {"_id": "admin-first"}), other)
        assert result["device_status"] == "pending"
    assert len(active(store, "admin-first")) == 1


def test_approval_link_cannot_be_replayed_as_revocation(case):
    app, store, reviewer = case
    client = app.test_client(); sign_in(client)
    message = [m for m in app.extensions["email_provider"].messages if m["subject"] == "New Moneda device approval required"][-1]
    token = re.search(r"/device-approval/([^?'\"]+)", message["html"]).group(1)
    url = f"/api/v1/device-approval/{token}"
    assert reviewer.post(url, json={"action": "approve"}, headers=csrf(reviewer)).status_code == 200
    before = copy.deepcopy(store._data)
    assert reviewer.post(url, json={"action": "revoke"}, headers=csrf(reviewer)).status_code == 422
    assert store._data == before
