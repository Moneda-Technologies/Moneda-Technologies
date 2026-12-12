"""Legacy finance dates: BSON instants are UTC, calendar dates use API UTC days.

PyMongo's default naive datetime represents UTC, not the server's local zone.
Never infer a date from now or accept an unlabelled numeric epoch.
"""
from datetime import date, datetime, time, timedelta, timezone

from bson.datetime_ms import DatetimeMS
from app.repositories.store import ensure_utc


def finance_date(value):
    """Return an aware UTC datetime, or None for missing/unsupported evidence."""
    try:
        if isinstance(value, dict):
            if set(value) != {"$date"}:
                return None
            value = value["$date"]
            if isinstance(value, dict):
                if set(value) != {"$numberLong"} or not isinstance(value["$numberLong"], str):
                    return None
                value = int(value["$numberLong"])
            if isinstance(value, int) and not isinstance(value, bool):
                return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=value)
            if not isinstance(value, str):
                return None
        if isinstance(value, DatetimeMS):
            return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=int(value))
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, datetime):
            return ensure_utc(value)
        if isinstance(value, date):
            return datetime.combine(value, time(), tzinfo=timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None
    return None
