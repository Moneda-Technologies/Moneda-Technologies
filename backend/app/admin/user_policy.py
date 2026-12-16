"""Backend authority for administrative account mutations, independent of UI state."""
from __future__ import annotations

from typing import Any
import copy

from app.repositories.store import MemoryStore, utcnow


class UserPolicyError(ValueError):
    def __init__(self, message: str, *, status: int = 403, code: str = "superadmin_required"):
        super().__init__(message)
        self.status = status
        self.code = code


def require_superadmin(actor: dict[str, Any] | None) -> None:
    if not actor or actor.get("active") is not True:
        raise UserPolicyError("Authentication required", status=401, code="authentication_required")
    if actor.get("role_id") != "superadmin":
        raise UserPolicyError("Only a Superadmin can perform this account operation")


def protect_superadmin_target(actor: dict[str, Any], target: dict[str, Any]) -> None:
    if target.get("role_id") == "superadmin":
        require_superadmin(actor)


def validate_user_update_payload(payload: Any) -> dict[str, Any]:
    # This is a single-account command, never a Mongo update or bulk endpoint.
    if not isinstance(payload, dict):
        raise UserPolicyError("A single user object is required", status=422, code="invalid_user_update")
    forbidden = {
        "permissions", "role", "roles", "is_superadmin", "is_admin",
        "users", "user_ids", "updates", "operations", "bulk",
    }
    if any(key in forbidden or key.startswith("$") or "." in key for key in payload):
        raise UserPolicyError("Unsupported account authority or bulk update fields", status=422,
                              code="invalid_user_update")
    if "role_id" in payload and (
        not isinstance(payload["role_id"], str)
        or not payload["role_id"]
        or payload["role_id"] != payload["role_id"].strip()
    ):
        raise UserPolicyError("A valid role ID is required", status=422, code="invalid_role")
    return payload


def authorize_user_update(actor: dict[str, Any], target: dict[str, Any], changes: dict[str, Any]) -> None:
    if not actor or actor.get("active") is not True:
        raise UserPolicyError("Authentication required", status=401, code="authentication_required")
    privileged = actor.get("role_id") == "superadmin"
    if not privileged and "users.update" not in actor.get("permissions", []):
        raise UserPolicyError("You do not have permission to update users", code="user_update_forbidden")
    protect_superadmin_target(actor, target)
    if changes.get("role_id") == "superadmin":
        require_superadmin(actor)
    if {"role_id", "manager_id", "second_manager_id"} & changes.keys() and actor.get("role_id") not in {"admin", "superadmin"}:
        raise UserPolicyError("Only administrators can manage the user hierarchy", code="hierarchy_management_forbidden")
    if target.get("_id") == actor.get("_id"):
        if "role_id" in changes and changes["role_id"] != target.get("role_id"):
            raise UserPolicyError("You cannot change your own role", code="self_role_change_forbidden")
        if changes.get("active") is False:
            raise UserPolicyError("You cannot deactivate your own account", code="self_deactivation_forbidden")


def role_change_event(actor, target_id, old_role, new_role):
    now = utcnow()
    return {
        "user_id": actor["_id"], "role": actor["role_id"],
        "action": "user.role_changed", "entity": "user", "entity_type": "user", "entity_id": target_id,
        "timestamp": now, "created_at": now, "updated_at": now,
        "metadata": {"actor_user_id": actor["_id"], "target_user_id": target_id,
                     "old_role": old_role, "new_role": new_role},
    }


def save_user_update(store, *, actor_id: str, target: dict[str, Any], changes: dict[str, Any]):
    """Authorize fresh database identities and commit role changes with their audit.

    Writing the actor also conflicts with simultaneous demotion/deactivation of
    that actor. Mongo retries then reauthorize instead of using stale authority.
    """
    validate_user_update_payload(changes)
    allowed = {
        "name", "phone", "role_id", "manager_id", "second_manager_id", "company_ids", "customer_company_ids",
        "customer_ids", "active", "device_access_mode", "incentive_rates", "incentive_percentage",
    }
    if not set(changes).issubset(allowed):
        raise UserPolicyError("Unsupported user update fields", status=422, code="invalid_user_update")

    from app.devices.lifecycle import Transaction, lock_user, reconcile, initialize_user_limit

    def execute(find, count, update, insert, device_tx):
        actor = find("users", {"_id": actor_id, "active": True}) or {}
        role = find("roles", {"_id": actor.get("role_id")}) or {}
        actor = {**actor, "permissions": role.get("permissions", [])}
        fresh = find("users", {"_id": target["_id"]})
        if fresh is None:
            raise UserPolicyError("User not found", status=404, code="user_not_found")
        authorize_user_update(actor, fresh, changes)
        if fresh.get("role_id") != target.get("role_id"):
            raise UserPolicyError("User role changed; reload before editing", status=409, code="user_update_conflict")
        manager_fields = {"manager_id", "second_manager_id"}
        if manager_fields & changes.keys():
            from app.services.business_logic import is_manager
            managers = [changes.get(field, fresh.get(field)) for field in ("manager_id", "second_manager_id")]
            if any(fresh.get(field) != target.get(field) for field in manager_fields):
                raise UserPolicyError("Manager assignments changed; reload before editing", status=409, code="user_update_conflict")
            for manager_id in filter(None, managers):
                if not is_manager(find("users", {"_id": manager_id, "active": {"$ne": False}})):
                    raise UserPolicyError("Select an active Manager / Sales Admin", status=422, code="invalid_manager_assignment")
        if "role_id" in changes and not find("roles", {"_id": changes["role_id"]}):
            raise UserPolicyError("Role not found", status=422, code="invalid_role")
        if fresh.get("role_id") == "superadmin" and (
            changes.get("active") is False
            or ("role_id" in changes and changes["role_id"] != "superadmin")
        ):
            if count("users", {"role_id": "superadmin", "active": {"$ne": False}}) <= 1:
                raise UserPolicyError("At least one active Superadmin must remain", status=409, code="last_superadmin")
        update("users", {"_id": actor_id}, {"last_user_management_at": utcnow()})
        fresh = initialize_user_limit(device_tx, fresh)
        row = update("users", {"_id": fresh["_id"], "role_id": fresh.get("role_id")}, changes)
        if row is None:
            raise UserPolicyError("User role changed; reload before editing", status=409, code="user_update_conflict")
        if fresh.get("role_id") != row.get("role_id"):
            insert("audit_logs", role_change_event(actor, fresh["_id"], fresh.get("role_id"), row.get("role_id")))
        if fresh.get("role_id") != row.get("role_id") or fresh.get("active") != row.get("active"):
            if row.get("active") is True and count("auth_sessions", {"user_id": row["_id"]}):
                updated_user = lock_user(device_tx, row["_id"])
                reconcile(device_tx, updated_user, actor_id=actor_id)
        return row

    if isinstance(store, MemoryStore):
        with store._lock:
            snapshot = copy.deepcopy(store._data)
            try:
                return execute(store.find_one, store.count, store.update_one, store.insert_one, Transaction(store))
            except Exception:
                store._data = snapshot
                raise
    # Match permanent deletion's transaction requirement; never fall back to
    # non-transactional writes when transactions are unavailable.
    from pymongo import ReturnDocument
    with store.client.start_session() as session:
        def transaction(s):
            return execute(
                lambda c, q: store.db[c].find_one(q, session=s),
                lambda c, q: store.db[c].count_documents(q, session=s),
                lambda c, q, v: store.db[c].find_one_and_update(
                    q, {"$set": {**v, "updated_at": utcnow()}},
                    return_document=ReturnDocument.AFTER, session=s),
                lambda c, v: store.db[c].insert_one(v, session=s),
                Transaction(store, s),
            )
        return session.with_transaction(transaction)
