"""Read-only login metadata audit. Never print credential material or URI."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Config
from pymongo import MongoClient


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("identifier")
    args = parser.parse_args()
    if not Config.MONGODB_URI:
        print(json.dumps({"configured": False}))
        return
    try:
        with MongoClient(Config.MONGODB_URI, serverSelectionTimeoutMS=5000) as client:
            db = client[Config.MONGODB_DATABASE]
            value = args.identifier.strip()
            regex = {"$regex": f"^{re.escape(value)}$", "$options": "i"}
            rows = list(db.users.find({"$or": [{"_id": value}, {"username": regex},
                {"username_normalized": value.lower()}, {"email": regex}]},
                {"active": 1, "role_id": 1, "password_hash": 1, "username": 1, "email": 1,
                 "username_normalized": 1}).limit(3))
            result = {"connected": True, "database": Config.MONGODB_DATABASE,
                      "collection": "users", "match_count": len(rows)}
            if len(rows) == 1:
                row = rows[0]
                stored = row.get("password_hash")
                method = stored.split("$", 1)[0].split(":", 1)[0] if isinstance(stored, str) and "$" in stored else "unrecognized"
                result.update(active=row.get("active") is True, role_id=row.get("role_id"),
                    hash_present=isinstance(stored, str) and bool(stored), hash_scheme=method if method in {"scrypt", "pbkdf2"} else "unrecognized",
                    current_exact_email_match=row.get("email") == value.lower(),
                    current_case_sensitive_username_match=row.get("username") == value,
                    normalized_username_match=row.get("username_normalized") == value.lower())
                result["login_otp_eligible"] = row.get("active") is True and row.get("role_id") == "superadmin"
            print(json.dumps(result))
    except Exception as exc:
        print(json.dumps({"connected": False, "error_class": type(exc).__name__}))


if __name__ == "__main__":
    main()
