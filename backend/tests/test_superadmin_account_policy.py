"""Direct API/service attacks against the protected Superadmin account boundary."""
import copy
from datetime import datetime

import pytest

from app.admin.user_deletion import DeletionRejected, delete_user
from app.admin.user_policy import UserPolicyError, save_user_update


@pytest.fixture()
def accounts(app):
    store = app.extensions["store"]
    for user_id, role_id in (("policy-admin", "admin"), ("policy-super", "superadmin"),
                             ("policy-target", "user"), ("policy-protected", "superadmin")):
        store.insert_one("users", {
            "_id": user_id, "role_id": role_id, "active": True,
            "name": user_id, "email": f"{user_id}@monedatechnologies.com",
            "customer_ids": [], "company_ids": [], "customer_company_ids": [],
        })
    store.insert_one("customers", {"_id": "policy-customer", "name": "Policy Customer",
                                   "active": True, "assigned_user_ids": []})
    store.insert_one("devices", {"_id": "policy-device", "user_id": "policy-protected",
                                 "device_status": "approved"})
    return store


def as_user(app, user_id, *, session_role=None):
    from auth_helpers import seed_authenticated_session
    client = app.test_client()
    seed_authenticated_session(app, client, user_id)
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["role_id"] = session_role or "user"
    return client


def snapshot(store):
    return copy.deepcopy(store._data)


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("target,payload", [
    ("policy-target", {"role_id": "superadmin"}),
    ("policy-target", {"role_id": "superadmin", "customer_ids": ["policy-customer"]}),
    ("policy-protected", {"role_id": "user"}),
    ("policy-protected", {"name": "Unauthorized rename"}),
    ("policy-protected", {"active": False}),
    ("policy-protected", {"role_id": "superadmin", "phone": "1234567890"}),
])
def test_admin_cannot_mutate_superadmin_authority(app, accounts, prefix, target, payload):
    # Even a stale/forged session role cannot substitute for the database role.
    client = as_user(app, "policy-admin", session_role="superadmin")
    before = snapshot(accounts)
    response = client.patch(f"{prefix}/admin/users/{target}", json=payload)
    assert response.status_code == 403
    assert response.json["error"] == "superadmin_required"
    assert accounts._data == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("payload", [
    [{"_id": "policy-target", "role_id": "superadmin"}],
    {"users": [{"_id": "policy-target", "role_id": "superadmin"}]},
    {"updates": [{"user_id": "policy-target", "role_id": "superadmin"}]},
    {"user_ids": ["policy-target"], "role_id": "superadmin"},
    {"$set": {"role_id": "superadmin"}},
    {"role_id": {"$ne": "user"}},
    {"role_id": ["superadmin"]},
    {"role_id": None},
    {"role_id": " superadmin "},
    {"role_id": "SUPERADMIN"},
    {"role.permissions": ["roles.manage"]},
    {"role": {"_id": "superadmin"}},
    {"permissions": ["roles.manage", "users.update"]},
    {"is_superadmin": True},
])
def test_crafted_or_bulk_updates_are_rejected_without_writes(app, accounts, prefix, payload):
    client = as_user(app, "policy-admin")
    before = snapshot(accounts)
    response = client.patch(f"{prefix}/admin/users/policy-target", json=payload)
    assert response.status_code == 422
    assert accounts._data == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("method,path,payload", [
    ("post", "/admin/users", {"role_id": "superadmin"}),
    ("post", "/admin/users/bulk", {"users": [{"role_id": "superadmin"}]}),
    ("patch", "/admin/users/bulk", {"role_id": "superadmin"}),
    ("put", "/admin/users/policy-target", {"role_id": "superadmin"}),
    ("patch", "/admin/roles/superadmin", {"permissions": []}),
    ("delete", "/admin/roles/superadmin", {}),
    ("post", "/admin/roles", {"key": "superadmin", "permissions": []}),
    ("post", "/admin/users/policy-protected/password", {"password": "Example123"}),
    ("delete", "/admin/users/policy-protected", {"confirmation": "DELETE"}),
    ("post", "/admin/users/policy-protected/devices/revoke-all", {}),
    ("post", "/admin/users/policy-protected/profile/photo", {}),
    ("post", "/admin/workdrive/resync-all", {}),
])
def test_admin_cannot_use_alternate_or_bulk_mutation_paths(app, accounts, prefix, method, path, payload):
    client = as_user(app, "policy-admin")
    before = snapshot(accounts)
    response = getattr(client, method)(prefix + path, json=payload)
    assert response.status_code in {403, 404, 405}
    assert accounts._data == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("path,method", [
    ("/admin/users/policy-target", "patch"),
    ("/admin/users", "post"),
    ("/admin/roles/superadmin", "patch"),
    ("/admin/users/policy-protected/devices/revoke-all", "post"),
])
def test_anonymous_mutations_are_rejected(app, accounts, prefix, path, method):
    before = snapshot(accounts)
    response = getattr(app.test_client(), method)(prefix + path, json={"role_id": "superadmin"})
    assert response.status_code == 401
    assert accounts._data == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_superadmin_can_promote_and_demote_with_attributed_audit(app, accounts, prefix):
    client = as_user(app, "policy-super")
    with client.session_transaction() as session:
        before_session = dict(session)
    roles_before = copy.deepcopy(accounts.list("roles", limit=1000)[0])
    for old_role, new_role in (("user", "superadmin"), ("superadmin", "admin")):
        response = client.patch(f"{prefix}/admin/users/policy-target", json={"role_id": new_role})
        assert response.status_code == 200
        assert accounts.find_one("users", {"_id": "policy-target"})["role_id"] == new_role
        event = accounts.find_one("audit_logs", {"action": "user.role_changed", "metadata.new_role": new_role})
        assert event["metadata"] == {"actor_user_id": "policy-super", "target_user_id": "policy-target",
                                      "old_role": old_role, "new_role": new_role}
        assert event["role"] == "superadmin"  # database authority, not stale session role
        assert isinstance(event["timestamp"], datetime)
        assert event["created_at"] == event["timestamp"]
        assert event["entity_type"] == "user"
    assert accounts.list("roles", limit=1000)[0] == roles_before
    with client.session_transaction() as session:
        assert dict(session) == before_session


def test_superadmin_account_creation_is_explicit_and_audited(app, accounts):
    client = as_user(app, "policy-super")
    response = client.post("/api/v1/admin/users", json={
        "name": "Policy Created", "username": "policy.created",
        "email": "policy.created@monedatechnologies.com", "password": "Example123",
        "confirm_password": "Example123", "role_id": "superadmin",
    })
    assert response.status_code == 201
    target = accounts.find_one("users", {"username": "policy.created"})
    assert target["role_id"] == "superadmin"
    event = accounts.find_one("audit_logs", {"action": "user.role_changed", "entity_id": target["_id"]})
    assert event["metadata"] == {"actor_user_id": "policy-super", "target_user_id": target["_id"],
                                  "old_role": None, "new_role": "superadmin"}


def test_admin_normal_role_and_account_edits_remain_available(app, accounts):
    client = as_user(app, "policy-admin")
    response = client.patch("/api/v1/admin/users/policy-target", json={"name": "Allowed edit", "role_id": "admin"})
    assert response.status_code == 200
    assert accounts.find_one("users", {"_id": "policy-target"})["name"] == "Allowed edit"
    assert accounts.find_one("users", {"_id": "policy-target"})["role_id"] == "admin"


def test_self_service_profile_cannot_change_role_or_permissions(app, accounts):
    client = as_user(app, "policy-admin")
    roles = copy.deepcopy(accounts.list("roles", limit=1000)[0])
    response = client.patch("/api/v1/me", json={"role_id": "superadmin", "permissions": ["roles.manage"]})
    assert response.status_code == 200  # existing profile allowlist ignores these fields
    user = accounts.find_one("users", {"_id": "policy-admin"})
    assert user["role_id"] == "admin"
    assert "permissions" not in user
    assert accounts.list("roles", limit=1000)[0] == roles


@pytest.mark.parametrize("changes,target", [
    ({"role_id": "superadmin"}, "policy-target"),
    ({"name": "Forbidden"}, "policy-protected"),
    ({"permissions": ["roles.manage"]}, "policy-target"),
    ({"_id": "policy-protected"}, "policy-target"),
])
def test_direct_service_calls_cannot_bypass_policy(accounts, changes, target):
    before = snapshot(accounts)
    with pytest.raises(UserPolicyError):
        save_user_update(accounts, actor_id="policy-admin",
                         target=accounts.find_one("users", {"_id": target}), changes=changes)
    assert accounts._data == before


def test_service_reloads_target_and_actor_instead_of_trusting_caller(accounts):
    stale = accounts.find_one("users", {"_id": "policy-target"})
    accounts.update_one("users", {"_id": stale["_id"]}, {"role_id": "superadmin"})
    before = snapshot(accounts)
    with pytest.raises(UserPolicyError):
        save_user_update(accounts, actor_id="policy-admin", target=stale, changes={"name": "Forbidden"})
    assert accounts._data == before
    accounts.update_one("users", {"_id": "policy-super"}, {"active": False})
    before = snapshot(accounts)
    with pytest.raises(UserPolicyError):
        save_user_update(accounts, actor_id="policy-super", target=stale, changes={"role_id": "admin"})
    assert accounts._data == before


def test_direct_deletion_requires_database_superadmin_actor(accounts):
    before = snapshot(accounts)
    with pytest.raises(DeletionRejected):
        delete_user(accounts, "policy-protected", "policy-admin")
    assert accounts._data == before


def test_role_change_and_audit_roll_back_together(accounts, monkeypatch):
    target = accounts.find_one("users", {"_id": "policy-target"})
    before = snapshot(accounts)
    original = accounts.insert_one
    def fail_audit(collection, row):
        if collection == "audit_logs":
            raise RuntimeError("synthetic audit failure")
        return original(collection, row)
    monkeypatch.setattr(accounts, "insert_one", fail_audit)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        save_user_update(accounts, actor_id="policy-super", target=target, changes={"role_id": "superadmin"})
    assert accounts._data == before


def test_self_role_changes_remain_protected(accounts):
    actor = accounts.find_one("users", {"_id": "policy-super"})
    before = snapshot(accounts)
    with pytest.raises(UserPolicyError, match="own role"):
        save_user_update(accounts, actor_id=actor["_id"], target=actor, changes={"role_id": "admin"})
    assert accounts._data == before


def test_concurrent_cross_demotions_keep_one_authorized_superadmin(accounts):
    from concurrent.futures import ThreadPoolExecutor
    for row in accounts.list("users", {"role_id": "superadmin"}, limit=1000)[0]:
        if row["_id"] not in {"policy-super", "policy-protected"}:
            accounts.update_one("users", {"_id": row["_id"]}, {"active": False})
    first = accounts.find_one("users", {"_id": "policy-super"})
    second = accounts.find_one("users", {"_id": "policy-protected"})
    def demote(actor, target):
        try:
            save_user_update(accounts, actor_id=actor["_id"], target=target, changes={"role_id": "admin"})
            return "allowed"
        except UserPolicyError:
            return "denied"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda pair: demote(*pair), [(first, second), (second, first)]))
    assert sorted(results) == ["allowed", "denied"]
    assert accounts.count("users", {"role_id": "superadmin", "active": True}) == 1


def test_direct_service_rechecks_database_permissions(accounts):
    accounts.update_one("roles", {"_id": "admin"}, {"permissions": []})
    before = snapshot(accounts)
    with pytest.raises(UserPolicyError, match="permission"):
        save_user_update(accounts, actor_id="policy-admin",
                         target=accounts.find_one("users", {"_id": "policy-target"}),
                         changes={"name": "Forbidden"})
    assert accounts._data == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_public_signup_cannot_request_superadmin_role(app, accounts, prefix):
    from app.repositories.store import utcnow
    from datetime import timedelta
    client = app.test_client()
    pending = accounts.insert_one("pending_signups", {
        "name": "Policy Signup", "username": "policy.signup", "username_normalized": "policy.signup",
        "email": "policy.signup@monedatechnologies.com", "email_verified": True,
        "expires_at": utcnow() + timedelta(minutes=10),
    })
    with client.session_transaction() as session:
        session["pending_signup_id"] = pending["_id"]
    response = client.post(prefix + "/auth/signup/complete", json={
        "pending_signup_id": pending["_id"], "password": "Example123", "confirm_password": "Example123",
        "role_id": "superadmin", "permissions": ["roles.manage"],
    })
    assert response.status_code == 201
    user = accounts.find_one("users", {"username": "policy.signup"})
    assert user["role_id"] == "user"
    assert "permissions" not in user


@pytest.mark.parametrize("audit_fails", [False, True])
def test_mongo_update_path_uses_one_transaction_without_fallback(accounts, audit_fails):
    """Protocol check only; actual Mongo isolation requires a replica-set run."""
    target = accounts.find_one("users", {"_id": "policy-target"})
    before = snapshot(accounts)
    calls = []
    class Session:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def with_transaction(self, callback):
            saved = snapshot(accounts)
            try:
                return callback(self)
            except Exception:
                accounts._data = saved
                raise
    session = Session()
    class Collection:
        def __init__(self, name):
            self.name = name
        def check(self, supplied):
            assert supplied is session
            calls.append(self.name)
        def find_one(self, query, *, session):
            self.check(session)
            return accounts.find_one(self.name, query)
        def count_documents(self, query, *, session):
            self.check(session)
            return accounts.count(self.name, query)
        def find_one_and_update(self, query, update, *, return_document, session):
            self.check(session)
            assert return_document is True
            return accounts.update_one(self.name, query, update["$set"])
        def insert_one(self, row, *, session):
            self.check(session)
            if audit_fails:
                raise RuntimeError("synthetic Mongo audit failure")
            return accounts.insert_one(self.name, row)
    class MongoFacade:
        def __init__(self):
            self.client = self
            self.db = self
        def start_session(self):
            return session
        def __getitem__(self, name):
            return Collection(name)
    if audit_fails:
        with pytest.raises(RuntimeError, match="Mongo audit failure"):
            save_user_update(MongoFacade(), actor_id="policy-super", target=target,
                             changes={"role_id": "superadmin"})
        assert accounts._data == before
    else:
        row = save_user_update(MongoFacade(), actor_id="policy-super", target=target,
                               changes={"role_id": "superadmin"})
        assert row["role_id"] == "superadmin"
        assert accounts.count("audit_logs", {"action": "user.role_changed"}) == 1
    assert "audit_logs" in calls
