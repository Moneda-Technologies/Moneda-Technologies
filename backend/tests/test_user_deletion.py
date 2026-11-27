import copy
import pytest
from app.admin.user_deletion import delete_user, DeletionRejected
from app.repositories.store import MemoryStore


def populated():
    store = MemoryStore()
    store.insert_one("users", {"_id": "actor", "role_id": "superadmin", "active": True})
    store.insert_one("users", {"_id": "target", "role_id": "user", "email": "target@example.test"})
    for collection in ("devices", "login_approvals", "security_email_outbox", "notifications", "incentive_configurations"):
        store.insert_one(collection, {"user_id": "target"})
    store.insert_one("orders", {"_id": "order", "created_by_user_id": "target"})
    return store


def test_permanent_delete_preserves_business_and_removes_credentials():
    store = populated()
    for collection in ("customers", "quotations", "order_confirmations", "payments", "incentive_allocations", "audit_logs", "user_bank_details"):
        store.insert_one(collection, {"_id": "history", "user_id": "target", "created_by_user_id": "target"})
    order = store.find_one("orders", {"_id": "order"})
    delete_user(store, "target", "actor")
    assert store.find_one("users", {"_id": "target"}) is None
    for collection in ("devices", "login_approvals", "security_email_outbox", "notifications", "incentive_configurations"):
        assert store.count(collection, {"user_id": "target"}) == 0
    assert store.find_one("orders", {"_id": "order"}) == order
    for collection in ("customers", "quotations", "order_confirmations", "payments", "incentive_allocations", "audit_logs", "user_bank_details"):
        assert store.find_one(collection, {"_id": "history"})["user_id"] == "target"


def test_rollback_on_failure(monkeypatch):
    store = populated()
    before = copy.deepcopy(store._data)
    monkeypatch.setattr(store, "delete_one", lambda *args: (_ for _ in ()).throw(RuntimeError("failure")))
    with pytest.raises(RuntimeError):
        delete_user(store, "target", "actor")
    assert store._data == before


def test_self_and_last_superadmin_protected():
    store = populated()
    with pytest.raises(DeletionRejected):
        delete_user(store, "actor", "actor")
    with pytest.raises(DeletionRejected):
        delete_user(store, "actor", "target")


def test_endpoint_deletion_revokes_session_and_login(app, authenticated):
    from werkzeug.security import generate_password_hash
    store = app.extensions["store"]
    store.insert_one("users", {"_id": "erase", "username": "erase", "role_id": "admin", "active": True,
                               "password_hash": generate_password_hash("Secure123")})
    victim = app.test_client()
    assert victim.post("/api/v1/auth/login", json={"identifier": "erase", "password": "Secure123"}).status_code == 200
    assert victim.delete("/api/v1/admin/users/user-demo-admin", json={"confirmation": "DELETE"}).status_code == 403
    assert authenticated.delete("/api/v1/admin/users/erase", json={"confirmation": "DELETE"}).status_code == 200
    assert victim.get("/api/v1/me").status_code == 401
    assert victim.post("/api/v1/auth/login", json={"identifier": "erase", "password": "Secure123"}).status_code == 401
