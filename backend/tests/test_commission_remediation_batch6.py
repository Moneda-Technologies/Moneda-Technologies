"""Legacy OC display compatibility; commands retain strict financial validation."""
from copy import deepcopy
from datetime import datetime, timezone
import pytest
from bson.datetime_ms import DatetimeMS
from app.finance.service import payment_read_summary, payment_rollup, sync_order_payment_state
from app.finance.publication import PublicationError
from app.repositories.store import MemoryStore

CASES = [
    ({}, None),
    ({"order_amount": 0}, 0),
    ({"order_amount": 125}, 125),
    ({"master_totals": {"grand_total": "125.00"}}, 125),
    ({"order_amount": "broken"}, None),
    ({"order_amount": -1}, None),
    ({"master_totals": {"grand_total": "125"}, "total_eur": "126"}, None),
]

@pytest.mark.parametrize("fields,expected", CASES)
@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("collection", ["orders", "order_confirmations"])
def test_list_detail_compatibility_preserves_records(app, authenticated, fields, expected, prefix, collection, monkeypatch):
    store = app.extensions["store"]
    row = store.insert_one(collection, {"_id": "batch6-oc", "record_type": "ORDER_CONFIRMATION",
        "customer_id": "company-moneda-demo", "status": "Pending", "currency": "EUR",
        "snapshot": {"original": "preserve"}, "created_at": datetime(2020, 1, 1), **fields})
    before = deepcopy(store._data)
    original = store.update_one
    def guarded(name, *args, **kwargs):
        assert name not in {"orders", "order_confirmations", "payments", "incentives", "incentive_allocations", "commission_ledger"}
        return original(name, *args, **kwargs)
    monkeypatch.setattr(store, "update_one", guarded)
    listing = authenticated.get(prefix + "/order-confirmations?limit=100")
    assert listing.status_code == 200, listing.json
    item = next(r for r in listing.json["data"]["items"] if r["_id"] == row["_id"])
    detail = authenticated.get(prefix + "/orders/" + row["_id"])
    assert detail.status_code == 200, detail.json
    for dto in (item, detail.json["data"]):
        assert dto["snapshot"] == row["snapshot"]
        if expected is None:
            assert dto["remaining_balance"] is None
            assert dto["customer_credit"] is None
            assert dto["payment_status"] == "REVIEW_REQUIRED"
            assert dto["payment_review"]["code"] == "INVOICE_CURRENCY_REVIEW_REQUIRED"
        else:
            assert dto["remaining_balance"] == expected
            assert dto["payment_review"] is None
    for name in {"orders", "order_confirmations", "payments", "incentives", "incentive_allocations", "commission_ledger"}:
        assert store._data.get(name) == before.get(name)

@pytest.mark.parametrize("fields,expected", CASES)
def test_strict_sync_rejects_unknown_without_writes(fields, expected):
    store = MemoryStore()
    row = store.insert_one("orders", {"_id": "strict", "currency": "EUR", **fields})
    before = deepcopy(store._data)
    if expected is None:
        with pytest.raises(PublicationError):
            sync_order_payment_state(store, row["_id"])
        assert store._data == before
    else:
        assert payment_rollup(row, [], strict_currency=True)["invoice_amount"] == expected

@pytest.mark.parametrize("stamp", [datetime(2020,1,1), datetime(2020,1,1,tzinfo=timezone.utc), DatetimeMS(1577836800000), {"$date": "2020-01-01T00:00:00Z"}])
def test_unknown_display_keeps_bson_dates(stamp):
    row = {"created_at": stamp, "due_date": stamp}
    before = deepcopy(row)
    result = payment_read_summary(row, [])
    assert result["remaining_balance"] is None
    assert row == before

def test_review_reasons_distinguish_missing_malformed_conflicting():
    reasons = [payment_read_summary(fields, [])["payment_review"]["reason"] for fields, _ in (CASES[0], CASES[4], CASES[6])]
    assert len(set(reasons)) == 3

def test_invalid_receipt_does_not_turn_into_zero():
    result = payment_read_summary({"order_amount": 100}, [{"status": "CONFIRMED", "amount": "invalid"}])
    assert result["confirmed_received"] is None
    assert result["payment_review"]["code"] == "RECEIPT_CURRENCY_OR_AMOUNT_INVALID"

@pytest.mark.parametrize("role", ["user", "manager_sales_admin", "admin"])
def test_customer_scope_applies_before_unknown_projection(app, role):
    from auth_helpers import seed_authenticated_session
    store = app.extensions["store"]
    user = store.insert_one("users", {"_id": "batch6-reader", "role_id": role, "active": True})
    for cid, assigned in (("batch6-visible", [user["_id"]]), ("batch6-hidden", [])):
        store.insert_one("customers", {"_id": cid, "name": cid, "active": True, "assigned_user_ids": assigned})
        store.insert_one("order_confirmations", {"_id": cid, "record_type": "ORDER_CONFIRMATION", "customer_id": cid, "status": "Pending"})
    client = app.test_client()
    seed_authenticated_session(app, client, user["_id"])
    response = client.get("/api/v1/order-confirmations?limit=100")
    assert response.status_code == 200
    ids = {r["_id"] for r in response.json["data"]["items"]}
    assert "batch6-visible" in ids
    assert ("batch6-hidden" in ids) is (role == "admin")
    assert client.get("/api/v1/orders/batch6-visible").status_code == 200
    assert client.get("/api/v1/orders/batch6-hidden").status_code == 403

@pytest.mark.parametrize("path", ["/api/v1/order-confirmations", "/api/v1/orders/unknown"])
def test_unauthenticated_read_remains_denied(client, path):
    assert client.get(path).status_code == 401

@pytest.mark.parametrize("stamp", [datetime(2020,1,1), datetime(2020,1,1,tzinfo=timezone.utc)])
def test_bson_datetime_api_serialization(app, authenticated, stamp):
    store = app.extensions["store"]
    store.insert_one("order_confirmations", {"_id": "batch6-date", "record_type": "ORDER_CONFIRMATION",
        "customer_id": "company-moneda-demo", "status": "Pending", "created_at": stamp, "due_date": stamp})
    for path in ("/api/v1/order-confirmations?limit=100", "/api/v1/orders/batch6-date"):
        response = authenticated.get(path)
        assert response.status_code == 200
        dto = response.json["data"]
        if "items" in dto:
            dto = next(r for r in dto["items"] if r["_id"] == "batch6-date")
        assert dto["created_at"] == stamp.isoformat()
        assert dto["due_date"] == stamp.isoformat()

@pytest.mark.parametrize("fields", [{}, {"total_eur": "bad"}, {"master_totals": {"grand_total": "100"}, "total_eur": "101"}])
def test_receipt_confirmation_rejects_invalid_invoice_atomically(fields):
    from test_commission_lifecycle import seed, receipt
    from app.finance.publication import confirm_receipt
    store = MemoryStore()
    actor, source = seed(store)
    store.update_one("orders", {"_id": source["_id"]}, fields,
        unset_fields=[key for key in ("order_amount", "totals", "eur_totals", "master_totals", "total_eur") if key not in fields])
    payment = receipt(store)
    before = deepcopy(store._data)
    with pytest.raises(PublicationError) as error:
        confirm_receipt(store, payment["_id"], actor)
    assert error.value.code == "INVOICE_CURRENCY_REVIEW_REQUIRED"
    assert store._data == before
