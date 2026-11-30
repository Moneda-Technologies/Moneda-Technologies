"""Explicit, idempotent metadata migration; never run automatically at startup."""
import hashlib
from app.devices.lifecycle import atomic, audit_event, policy, initialize_user_limit


def initialize_device_limits(store):
    """Safe to repeat at startup; update only users with no individual value."""
    def execute(tx):
        changed = 0
        for user in tx.rows("users", {"device_limit": {"$exists": False}}):
            initialize_user_limit(tx, user)
            changed += 1
        if changed:
            audit_event(tx, "INDIVIDUAL_DEVICE_LIMITS_INITIALIZED", "system", initialized_users=changed)
        return changed
    return atomic(store, execute)


def migrate_device_sessions(store):
    initialize_device_limits(store)
    def execute(tx):
        if tx.find("app_settings", {"_id": "device_session_migration_v1"}):
            return {"already_applied": True, "devices_preserved": len(tx.rows("devices", {}))}
        if not tx.find("app_settings", {"_id": "device_policy"}):
            tx.insert("app_settings", {"_id": "device_policy", **policy(tx)})
        rows = tx.rows("devices", {})
        for device in rows:
            changes = {"session_schema_version": 1}
            if not device.get("device_ref"):
                changes["device_ref"] = "DVC-" + hashlib.sha256(str(device["_id"]).encode()).hexdigest()[:16].upper()
            if "declared_device_type" not in device:
                changes["declared_device_type"] = "Other"
            if "device_display_name" not in device:
                changes["device_display_name"] = ""
            tx.update("devices", {"_id": device["_id"]}, changes)
        # No synthetic sessions, IPs, approvals or timestamps are invented.
        # Legacy signed cookies lack a ledger ID and must sign in once.
        tx.insert("app_settings", {"_id": "device_session_migration_v1", "version": 1})
        audit_event(tx, "DEVICE_SESSION_SCHEMA_MIGRATED", "system", preserved_device_count=len(rows))
        return {"already_applied": False, "devices_preserved": len(rows)}
    return atomic(store, execute)
