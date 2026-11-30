from __future__ import annotations

import argparse
import os

from app import create_app
from app.services.seed import seed


def main() -> None:
    parser = argparse.ArgumentParser(description="Moneda Technologies administration")
    parser.add_argument("command", choices=["seed", "create-superadmin", "migrate-device-sessions", "migrate-device-limits"])
    parser.add_argument("--apply", action="store_true", help="Apply the explicit device session metadata migration")
    args = parser.parse_args()
    if args.command in {"migrate-device-sessions", "migrate-device-limits"}:
        # Deliberately avoid the app factory and MongoStore startup migrations:
        # this command must not seed or rewrite unrelated business collections.
        from app.config import Config
        from app.devices.migration import migrate_device_sessions, initialize_device_limits
        from pymongo import MongoClient
        from types import SimpleNamespace
        if not Config.MONGODB_URI:
            raise SystemExit("Configure the intended MongoDB target before running this command.")
        with MongoClient(Config.MONGODB_URI, serverSelectionTimeoutMS=5000) as client:
            store = SimpleNamespace(client=client, db=client[Config.MONGODB_DATABASE])
            if not args.apply:
                print({"dry_run": True, "database": Config.MONGODB_DATABASE,
                       "users_without_device_limit": store.db.users.count_documents({"device_limit": {"$exists": False}}),
                       "devices_to_preserve": store.db.devices.count_documents({}),
                       "requires_fresh_legacy_login": True})
                return
            print({"initialized_users": initialize_device_limits(store)} if args.command == "migrate-device-limits" else migrate_device_sessions(store))
        return
    # Management commands decide explicitly when bootstrap data is written.
    app = create_app({"AUTO_SEED": False})
    with app.app_context():
        store = app.extensions["store"]
        if args.command == "seed":
            seed(store, app.config["DATA_DIRECTORY"], demo_mode=app.config["DEMO_MODE"])
            print("Seed data and indexes are ready.")
            return
        email = os.getenv("INITIAL_SUPERADMIN_EMAIL", "").strip().lower()
        name = os.getenv("INITIAL_SUPERADMIN_NAME", "").strip()
        if not email or "@" not in email or len(name) < 2:
            raise SystemExit("Set INITIAL_SUPERADMIN_EMAIL and INITIAL_SUPERADMIN_NAME first.")
        existing = store.find_one("users", {"email": email})
        if existing:
            store.update_one("users", {"_id": existing["_id"]}, {"role_id": "superadmin", "active": True})
            print("Existing account promoted to superadmin.")
        else:
            store.insert_one("users", {
                "email": email, "name": name, "phone": os.getenv("INITIAL_SUPERADMIN_PHONE", ""),
                "role_id": "superadmin", "device_limit": 2, "company_ids": [], "active": True, "currency_preference": "USD",
            })
            print("Superadmin created. Use email OTP to sign in.")


if __name__ == "__main__":
    main()
