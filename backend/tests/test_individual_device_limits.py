"""Per-account limits remain authoritative across roles and concurrent activation."""
import copy
from concurrent.futures import ThreadPoolExecutor
import pytest

from app.devices.lifecycle import create_session, effective_limit
from app.devices.migration import initialize_device_limits
from app.repositories.store import utcnow
from test_device_lifecycle import case, sign_in, device_for, decide, active, csrf


def set_limit(reviewer, uid, value, confirmed=False):
    return reviewer.post("/api/v1/device-management/policy", json={"user_id": uid, "device_limit": value, "confirmed": confirmed}, headers=csrf(reviewer))


def trusted_device(store, uid, index):
    return store.insert_one("devices", {"user_id": uid, "device_ref": f"TEST-{uid}-{index}",
        "token_hash": f"synthetic-{uid}-{index}", "device_status": "approved", "registered_at": utcnow()})


@pytest.mark.parametrize("role", ["superadmin", "admin", "user", "manager", "manager_sales_admin"])
@pytest.mark.parametrize("limit", [1, 2, 3, 4, 5])
def test_every_role_uses_individually_assigned_limit(case, role, limit):
    app, store, reviewer = case
    uid = "employee"
    store.update_one("users", {"_id": uid}, {"role_id": role})
    assert set_limit(reviewer, uid, limit).status_code == 200
    user = store.find_one("users", {"_id": uid})
    assert user["device_limit"] == effective_limit(user) == limit
    devices = []
    for i in range(limit + 1):
        device = trusted_device(store, uid, i); devices.append(device)
        with app.test_request_context(): create_session(user, device)
    assert len(active(store, uid)) == limit
    assert devices[-1]["_id"] in {row["device_id"] for row in active(store, uid)}
    assert store.count("devices", {"user_id": uid}) == limit + 1


def test_same_role_different_limits_and_role_changes_preserve_values(case):
    app, store, reviewer = case
    from app.admin.user_policy import save_user_update
    store.update_one("users", {"_id": "admin-first"}, {"role_id": "user"})
    assert set_limit(reviewer, "employee", 3).status_code == 200
    assert set_limit(reviewer, "admin-first", 1).status_code == 200
    assert effective_limit(store.find_one("users", {"_id": "employee"})) == 3
    assert effective_limit(store.find_one("users", {"_id": "admin-first"})) == 1
    for role in ("superadmin", "admin", "manager_sales_admin", "manager", "user"):
        if not store.find_one("roles", {"_id": role}):
            store.insert_one("roles", {"_id": role, "display_name": role, "permissions": ["customers.view"]})
        target = store.find_one("users", {"_id": "employee"})
        save_user_update(store, actor_id="reviewer", target=target, changes={"role_id": role})
        assert store.find_one("users", {"_id": "employee"})["device_limit"] == 3


def test_decrease_confirmation_audit_and_history_then_increase(case):
    app, store, reviewer = case
    assert set_limit(reviewer, "reviewer2", 3).status_code == 200
    clients = [app.test_client() for _ in range(3)]
    for client in clients: assert sign_in(client, "reviewer2").json["data"]["application_access"]
    before = copy.deepcopy(store._data)
    assert set_limit(reviewer, "reviewer2", 1).status_code == 422
    assert store._data == before
    response = set_limit(reviewer, "reviewer2", 1, confirmed=True)
    assert response.status_code == 200
    affected = response.json["data"]["affected_session_ids"]
    assert len(affected) == 2
    assert len(active(store, "reviewer2")) == 1
    assert clients[-1].get("/api/v1/me").status_code == 200
    assert clients[0].get("/api/v1/me").status_code == 401
    event = store.find_one("audit_logs", {"action": "DEVICE_LIMIT_CHANGED", "metadata.new_limit": 1})
    assert event["metadata"]["old_limit"] == 3
    assert event["metadata"]["actor_user_id"] == "reviewer"
    assert event["metadata"]["affected_session_ids"] == affected
    assert event["timestamp"]
    assert store.count("devices", {"user_id": "reviewer2"}) == 3
    assert store.count("notifications", {"user_id": "reviewer2", "type": "device_session"}) >= 2
    assert set_limit(reviewer, "reviewer2", 3).status_code == 200
    for _ in range(2): assert sign_in(app.test_client(), "reviewer2").json["data"]["application_access"]
    assert len(active(store, "reviewer2")) == 3


def test_migration_and_repeated_startup_preserve_customization(case):
    _, store, _ = case
    store.update_one("users", {"_id": "employee"}, {"concurrent_device_limit": 4})
    store.update_one("users", {"_id": "admin-first"}, {"device_limit": 3, "concurrent_device_limit": 5})
    initialize_device_limits(store)
    assert store.find_one("users", {"_id": "employee"})["device_limit"] == 4
    assert store.find_one("users", {"_id": "admin-first"})["device_limit"] == 3
    assert store.find_one("users", {"_id": "reviewer2"})["device_limit"] == 2
    before = copy.deepcopy(store._data)
    assert initialize_device_limits(store) == 0
    assert store._data == before


def test_login_and_approval_ignore_frontend_limits(case):
    app, store, reviewer = case
    first, second = app.test_client(), app.test_client()
    sign_in(first, device_limit=5, concurrent_device_limit=5)
    a = device_for(first, store); assert decide(reviewer, a).status_code == 200
    sign_in(second, device_limit=5); b = device_for(second, store)
    assert reviewer.post(f"/api/v1/device-management/employee/{b['device_ref']}/decision", json={"action": "approve", "device_limit": 5}, headers=csrf(reviewer)).status_code == 200
    assert len(active(store)) == 1
    assert store.find_one("users", {"_id": "employee"})["device_limit"] == 1
    assert first.get("/api/v1/me").status_code == 401


def test_unauthorized_limit_changes_and_inactive_account_configuration(case):
    app, store, reviewer = case
    admin = app.test_client(); sign_in(admin, "admin-first")
    before = copy.deepcopy(store._data)
    assert set_limit(admin, "employee", 5).status_code == 403
    assert set_limit(reviewer, "reviewer", 5).status_code == 403
    assert app.test_client().post("/api/v1/device-management/policy", json={"user_id": "employee", "device_limit": 5}).status_code == 401
    assert store._data == before
    store.update_one("users", {"_id": "employee"}, {"active": False})
    assert set_limit(reviewer, "employee", 4).status_code == 200
    assert store.find_one("users", {"_id": "employee"})["device_limit"] == 4


def test_concurrent_activation_uses_stored_limit_after_role_change(case):
    app, store, reviewer = case
    assert set_limit(reviewer, "reviewer2", 3).status_code == 200
    store.update_one("users", {"_id": "reviewer2"}, {"role_id": "user"})
    user = store.find_one("users", {"_id": "reviewer2"})
    devices = [trusted_device(store, user["_id"], i) for i in range(6)]
    def activate(device):
        with app.test_request_context(): create_session(user, device)
    with ThreadPoolExecutor(max_workers=4) as pool: list(pool.map(activate, devices))
    assert len(active(store, user["_id"])) == 3
