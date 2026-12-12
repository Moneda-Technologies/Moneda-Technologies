"""Batch 2 isolated legacy-date/read, zero-liability archive and customer correction tests."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from bson import BSON
from bson.datetime_ms import DatetimeMS

from app.finance.dates import finance_date
from app.finance.publication import PublicationError, publish_final
from app.finance.service import read_incentive_totals
from app.finance.settlements import balances, require_reversed, reverse, approve
from auth_helpers import seed_authenticated_session
from test_commission_lifecycle import prepare, receipt
from test_commission_remediation_batch1 import batch, financial_snapshot
from test_commission_settlements import ready, reversal, approval

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
DUE = datetime(2026, 10, 1, tzinfo=timezone.utc)
MS = 1790812800000
DATE_VALUES = [DUE, DUE.replace(tzinfo=None), date(2026, 10, 1), DUE.isoformat(),
    DUE.astimezone(timezone(timedelta(hours=5, minutes=30))),
    BSON.encode({"date": DUE}).decode()["date"], {"$date": "2026-10-01T00:00:00Z"},
    {"$date": MS}, {"$date": {"$numberLong": str(MS)}}, DatetimeMS(MS)]

@pytest.mark.parametrize("value", DATE_VALUES)
def test_date_contract_preserves_utc_instant(value):
    assert finance_date(value) == DUE

@pytest.mark.parametrize("value", [None, "bad", {}, {"$date": True}, {"$date": {"$numberLong": "bad"}},
    {"$date": 10**30}, DatetimeMS(2**63-1), 1790812800000, True])
def test_invalid_or_unsupported_dates_never_invent_instant(value):
    assert finance_date(value) is None

PATHS = ["/incentives", "/incentives/{id}", "/customer-incentives", "/customer-incentives/{id}"]

@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("value", DATE_VALUES)
def test_legacy_reads_all_date_representations_are_read_only(batch, monkeypatch, prefix, path, value):
    store, actor, source, client = batch
    publish_final(store, source["_id"], actor, prepare)
    parent = store.list("incentives")[0][0]
    store.update_one("incentives", {"_id": parent["_id"]}, {"status": "ACTIVE", "created_at": value,
        "payment_confirmation_date": value, "incentive_due_date": value}, unset_fields=["commission_ledger_version"])
    monkeypatch.setattr("app.finance.service.utcnow", lambda: NOW)
    before = financial_snapshot(store)
    response = client.get(prefix + path.format(id=parent["_id"]))
    assert response.status_code == 200, response.json
    data = response.json["data"]
    rows = data["items"] if "items" in data else [data]
    assert rows and all(not r["date_review_required"] for r in rows)
    assert all(r["status"] == "OVERDUE" for r in rows)
    assert financial_snapshot(store) == before
    if path == "/incentives":
        response = client.get(prefix + path + "?from_date=2026-10-01&to_date=2026-10-01")
        assert response.status_code == 200 and response.json["data"]["items"]
        assert financial_snapshot(store) == before

@pytest.mark.parametrize("value", [None, "bad", {"$date": "bad"}, DatetimeMS(2**63-1)])
@pytest.mark.parametrize("path", PATHS)
def test_invalid_due_is_explicit_and_does_not_mutate_or_invent_status(batch, value, path):
    store, actor, source, client = batch
    publish_final(store, source["_id"], actor, prepare)
    parent = store.list("incentives")[0][0]
    store.update_one("incentives", {"_id": parent["_id"]}, {"payment_confirmation_date": DUE,
        "incentive_due_date": value, "status": "ACTIVE"}, unset_fields=["commission_ledger_version"])
    before = financial_snapshot(store)
    response = client.get("/api/v1" + path.format(id=parent["_id"]))
    assert response.status_code == 200, response.json
    data = response.json["data"]
    rows = data["items"] if "items" in data else [data]
    assert rows and all(r["date_review_required"] and "incentive_due_date" in r["date_review_fields"] for r in rows)
    assert all(r["incentive_due_date"] is None and r["status"] == "ACTIVE" for r in rows)
    assert financial_snapshot(store) == before


def zero_publication(batch, *, customer=False):
    store, actor, source, client = batch
    store.update_one("orders", {"_id": source["_id"]}, {"created_by_user_id": actor["_id"], "created_by_role": "superadmin"})
    if not customer:
        store.update_one("customers", {"_id": "lc-customer"}, {"have_to_give_incentive": False})
    result = publish_final(store, source["_id"], actor, prepare)
    return store.list("incentives")[0][0], result["final"]

@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("target", ["incentives", "orders"])
def test_verified_empty_archive_preserves_history_and_retries(batch, prefix, target):
    store, actor, source, client = batch
    parent, final = zero_publication(batch)
    assert parent["incentive_lines"] == []
    before = deepcopy(store._data)
    require_reversed(store, [parent])
    assert store._data == before
    key = parent["_id"] if target == "incentives" else final["_id"]
    response = client.delete(f"{prefix}/{target}/{key}", json={"reason": "Verified no liability"})
    assert response.status_code == 200, response.json
    after = deepcopy(store._data)
    response = client.delete(f"{prefix}/{target}/{key}", json={"reason": "Verified no liability"})
    assert response.status_code == (200 if target == "incentives" else 404)
    current=deepcopy(store._data)
    if target == "incentives":
        # Existing atomic_request source lock legitimately advances on a successful retry.
        for records in (current,after):
            for order in records.get("orders",[]):
                order.pop("commission_lifecycle_revision",None)
                order.pop("updated_at",None)
    assert current == after
    assert store._data.get("commission_ledger", {}) == before.get("commission_ledger", {})
    assert all(store.find_one("audit_logs", {"_id": r["_id"]}) == r for r in before.get("audit_logs", []))
    assert store.find_one("incentives", {"_id":parent["_id"]})["incentive_lines"] == []

@pytest.mark.parametrize("damage", ["source", "gross", "customer", "paid", "invalid_paid", "adjustment", "credit", "publication", "missing_paid", "mirror", "orphan_movement", "unknown_customer_policy"])
def test_empty_unknown_is_not_zero(batch, damage):
    store, actor, source, client = batch
    parent, final = zero_publication(batch)
    if damage == "source": store.update_one("orders", {"_id":source["_id"]}, {"final_oc_id": "wrong"})
    if damage == "gross": store.update_one("incentives", {"_id":parent["_id"]}, {"gross_incentive_amount_decimal": "1"})
    if damage == "customer": store.update_one("incentives", {"_id":parent["_id"]}, {"customer_incentive_amount_snapshot": 4})
    if damage == "paid": store.update_one("incentives", {"_id":parent["_id"]}, {"paid_amount": 1})
    if damage == "invalid_paid": store.update_one("incentives", {"_id":parent["_id"]}, {"paid_amount": "bad"})
    if damage == "adjustment": store.insert_one("incentive_adjustments", {"incentive_id":parent["_id"]})
    if damage == "credit": store.insert_one("credit_notes", {"order_id":final["_id"], "status":"ACTIVE"})
    if damage == "publication": store.update_one("orders", {"_id":source["_id"]}, {"commission_publication_state":"PUBLISHING"})
    if damage == "missing_paid": store.update_one("incentives", {"_id":parent["_id"]}, {}, unset_fields=["paid_amount"])
    if damage == "mirror": store.update_one("incentives", {"_id":parent["_id"]}, {"gross_incentive_amount":1})
    if damage == "unknown_customer_policy": store.update_one("incentives", {"_id":parent["_id"]}, {}, unset_fields=["customer_incentive_enabled_snapshot"])
    if damage == "orphan_movement": store.insert_one("commission_ledger", {"entry_type":"SETTLEMENT_DEBIT", "source_incentive_id":parent["_id"]})
    before=financial_snapshot(store)
    with pytest.raises(PublicationError): require_reversed(store,[store.find_one("incentives", {"_id":parent["_id"]})])
    assert financial_snapshot(store)==before
    assert client.delete(f"/api/v1/orders/{final['_id']}").status_code == 409
    assert financial_snapshot(store)==before

@pytest.mark.parametrize("role", ["admin", "user", "manager_sales_admin"])
def test_zero_archive_unauthorized(batch, role):
    store, actor, source, client = batch
    parent, final=zero_publication(batch)
    store.update_one("users", {"_id":"lc-employee"}, {"role_id":role})
    seed_authenticated_session(client.application, client, "lc-employee")
    before=financial_snapshot(store)
    assert client.delete(f"/api/v1/orders/{final['_id']}").status_code == 403
    if role != "admin":
        assert client.delete(f"/api/v1/incentives/{parent['_id']}").status_code == 403
        assert financial_snapshot(store)==before
    else:
        # Existing Admin incentives.delete grant is retained; OC archive remains Superadmin-only.
        assert client.delete(f"/api/v1/incentives/{parent['_id']}").status_code == 200

@pytest.mark.parametrize("damage", ["outstanding", "missing_ledger", "missing_allocation"])
def test_nonempty_publication_cannot_masquerade_as_empty(ready, damage):
    store, actor = ready
    parent=store.list("incentives")[0][0]
    if damage == "missing_ledger":
        entry=store.list("commission_ledger")[0][0]
        store.delete_one("commission_ledger", {"_id":entry["_id"]})
    if damage == "missing_allocation":
        entry=store.list("incentive_allocations")[0][0]
        store.delete_one("incentive_allocations", {"_id":entry["_id"]})
    before=deepcopy(store._data)
    with pytest.raises(PublicationError): require_reversed(store,[parent])
    assert store._data==before

@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_customer_only_read_then_reversal_is_exact_idempotent_and_payout_blocked(batch, prefix):
    store, actor, source, client=batch
    received=receipt(store,status="CONFIRMED")
    store.update_one("payments", {"_id":received["_id"]}, {"confirmed_at": NOW-timedelta(days=31)})
    parent, final=zero_publication(batch, customer=True)
    assert Decimal(parent["gross_incentive_amount_decimal"]) == 0
    original=financial_snapshot(store)
    for path in PATHS:
        assert client.get(prefix+path.format(id=parent["_id"])).status_code==200
    assert financial_snapshot(store)==original
    report=balances(store)
    customer=next(r for r in report["entries"] if r["recipient_category"]=="CUSTOMER_INCENTIVE")
    assert "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY" not in customer["reasons"]
    assert "CUSTOMER_BENEFICIARY_UNVERIFIED" in customer["reasons"]
    with pytest.raises(PublicationError): approve(store,actor,approval(store,"1","CUSTOMER_INCENTIVE"))
    body=reversal(store,"4.00","CUSTOMER_INCENTIVE")
    response=client.post(prefix+"/commission-reversals",json=body)
    assert response.status_code==200, response.json
    record=response.json["data"]
    after=financial_snapshot(store)
    assert client.post(prefix+"/commission-reversals",json=body).json["data"] == record
    current=financial_snapshot(store)
    for records in (current,after):
        for order in records.get("orders",[]):
            order.pop("commission_lifecycle_revision",None)
            order.pop("updated_at",None)
    assert current==after
    assert store.find_one("incentives", {"_id":parent["_id"]}) == parent
    assert not [r for r in balances(store)["entries"] if r["recipient_category"] != "CUSTOMER_INCENTIVE"]
    assert Decimal(balances(store)["entries"][0]["reversed_decimal"]) == 4
    assert all(store.find_one("commission_ledger", {"_id":r["_id"]})==r for r in original["commission_ledger"])
    before_reads=financial_snapshot(store)
    for path in PATHS:
        assert client.get(prefix+path.format(id=parent["_id"])).status_code==200
    assert financial_snapshot(store)==before_reads
    require_reversed(store,[parent])

@pytest.mark.parametrize("role", ["admin", "user", "manager_sales_admin"])
def test_customer_correction_service_and_api_authority(batch, role):
    store, actor, source, client=batch
    parent, final=zero_publication(batch, customer=True)
    body=reversal(store,"4.00","CUSTOMER_INCENTIVE")
    lower=store.update_one("users", {"_id":"lc-employee"}, {"role_id":role})
    seed_authenticated_session(client.application,client,lower["_id"])
    before=financial_snapshot(store)
    with pytest.raises(PublicationError): reverse(store,lower,body)
    assert client.post("/api/v1/commission-reversals",json=body).status_code==403
    assert financial_snapshot(store)==before


def test_preexisting_paid_customer_history_stays_blocked_pending_review(batch):
    store, actor, source, client=batch
    parent, final=zero_publication(batch,customer=True)
    store.update_one("incentives", {"_id":parent["_id"]}, {"status":"PAID"})
    before=financial_snapshot(store)
    assert client.get(f"/api/v1/incentives/{parent['_id']}").status_code==200
    with pytest.raises(PublicationError): reverse(store,actor,reversal(store,"4.00","CUSTOMER_INCENTIVE"))
    assert financial_snapshot(store)==before


def test_customer_reversal_does_not_move_employee_or_manager_balances(ready):
    store, actor=ready
    parent=store.list("incentives")[0][0]
    original=deepcopy(store.list("commission_ledger")[0])
    before=[r for r in balances(store)["entries"] if r["recipient_category"] != "CUSTOMER_INCENTIVE"]
    read_incentive_totals(store,parent["_id"])
    body=reversal(store,"2.00","CUSTOMER_INCENTIVE")
    recorded=reverse(store,actor,body)
    assert reverse(store,actor,body)==recorded
    assert [r for r in balances(store)["entries"] if r["recipient_category"] != "CUSTOMER_INCENTIVE"]==before
    assert all(store.find_one("commission_ledger", {"_id":r["_id"]})==r for r in original)
    assert recorded["recovery_decimal"] == "0"
    with pytest.raises(PublicationError): approve(store,actor,approval(store,"1","CUSTOMER_INCENTIVE"))
    snapshot=deepcopy(store._data)
    with pytest.raises(PublicationError): reverse(store,actor,reversal(store,"3.00","CUSTOMER_INCENTIVE",key="excess"))
    assert store._data==snapshot


def test_explicit_zero_allocations_can_archive_without_reversal(batch):
    store,actor,source,client=batch
    store.update_one("orders", {"_id":source["_id"]}, {"order_amount":0,
        "eur_totals":{"grand_total":0}, "totals":{"grand_total":0},
        "lines":[{"item_id":"lc-line", "category_id":"blankets", "line_total":0, "master_final_total":0}]})
    store.update_one("customers", {"_id":"lc-customer"}, {"have_to_give_incentive":False})
    final=publish_final(store,source["_id"],actor,prepare)["final"]
    parent=store.list("incentives")[0][0]
    entries=store.list("commission_ledger")[0]
    assert entries and all(Decimal(r["amount_decimal"])==0 for r in entries)
    require_reversed(store,[parent])
    assert client.delete(f"/api/v1/orders/{final['_id']}").status_code==200
    assert all(store.find_one("commission_ledger", {"_id":r["_id"]})==r for r in entries)


def test_customer_reversal_unauthenticated_leaves_records_unchanged(batch):
    store,actor,source,client=batch
    zero_publication(batch,customer=True)
    before=financial_snapshot(store)
    anonymous=client.application.test_client()
    assert anonymous.post("/api/v1/commission-reversals",json=reversal(store,"4","CUSTOMER_INCENTIVE")).status_code==401
    assert financial_snapshot(store)==before


@pytest.mark.parametrize("query", ["from_date=bad", "to_date=bad", "from_date=", "from_date=%20", "to_date=9999-12-31"])
def test_invalid_date_filters_are_explicit_not_current_date(batch, query):
    store,actor,source,client=batch
    publish_final(store,source["_id"],actor,prepare)
    before=financial_snapshot(store)
    response=client.get("/api/v1/incentives?"+query)
    assert response.status_code==422 and response.json["error"]=="INVALID_INCENTIVE_DATE_FILTER"
    assert financial_snapshot(store)==before
