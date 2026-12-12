"""Step 6 scoped report contracts; uses the existing isolated financial engine."""
from copy import deepcopy
from decimal import Decimal
import pytest

from app.finance.commission_view import commission_view
from app.finance.publication import publish_final
from app.finance.settlements import approve, finish, reverse
from test_commission_settlements import ready, approval, payment, reversal
from test_commission_lifecycle import seed, prepare, receipt
from app.repositories.store import utcnow
from datetime import timedelta


def report(store, actor, filters=None):
    return commission_view(store, actor, filters or {}, lambda parent, entry: True)


def test_report_exact_totals_filters_pagination_and_read_only(ready):
    store, actor = ready
    before = deepcopy(store._data)
    result = report(store, actor, {"limit": "1"})
    assert len(result["entries"]) == 1 and result["total"] == 3
    assert {r["recipient_category"]: Decimal(r["accrued_decimal"]) for r in result["totals"]} == {
        "EMPLOYEE_COMMISSION": Decimal(3), "MANAGER_COMMISSION": Decimal(1), "CUSTOMER_INCENTIVE": Decimal(4)}
    entry = report(store, actor, {"recipient_id": "lc-employee"})["entries"][0]
    assert Decimal(entry["base_decimal"]) == 100 and Decimal(entry["rate_decimal"]) == 3
    assert entry["can_approve"] and entry["publication_id"] and entry["snapshot_reference"]
    assert report(store, actor, {"currency": "USD"})["total"] == 0
    assert report(store, actor, {"search": "does not exist"})["totals"] == []
    assert report(store, actor, {"date_to": "2000-01-01"})["total"] == 0
    assert report(store, actor, {"order_id": "lc-source"})["total"] == 3
    assert store._data == before


def test_financial_workflow_report_reconciles(ready):
    store, actor = ready
    record = approve(store, actor, approval(store))
    pending = report(store, actor, {"recipient_id": "lc-employee"})
    assert pending["settlements"][0]["status"] == "PENDING_SETTLEMENT"
    assert Decimal(pending["totals"][0]["pending_decimal"]) == 2
    finish(store, actor, record["_id"], payment(store, record))
    reverse(store, actor, reversal(store, "2"))
    result = report(store, actor, {"recipient_id": "lc-employee"})
    assert Decimal(result["totals"][0]["settled_decimal"]) == 2
    assert Decimal(result["totals"][0]["available_decimal"]) == 0
    assert Decimal(result["totals"][0]["recovery_decimal"]) == 1
    assert result["reversals"][0]["reason"] and result["movements"]
    assert result["settlements"][0]["payment_reference"] == "TEST-PAY-1"
    assert "request_hash" not in result["settlements"][0]


@pytest.mark.parametrize("filters", [{"page":"bad"}, {"date_from":"bad"}, {"date_from":"2027-01-01", "date_to":"2026-01-01"}])
def test_invalid_report_filters(ready, filters):
    from app.finance.publication import PublicationError
    store, actor = ready
    with pytest.raises(PublicationError) as exc: report(store, actor, filters)
    assert exc.value.status == 422


def test_historical_records_visible_without_exact_money(ready):
    store, actor = ready
    store.insert_one("incentives", {"_id": "legacy-read", "order_id": "legacy-oc", "gross_incentive_amount": 12.345})
    result = report(store, actor)
    assert result["historical_records"][0]["precision_status"] == "UNKNOWN_LEGACY_NUMERIC"
    assert "gross_incentive_amount" not in result["historical_records"][0]


@pytest.mark.parametrize("role", ["admin", "user", "manager_sales_admin"])
def test_workspace_api_never_leaks_hidden_recipients_or_customer(app, authenticated, role):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    received = receipt(store, status="CONFIRMED")
    store.update_one("payments", {"_id": received["_id"]}, {"confirmed_at": utcnow() - timedelta(days=31)})
    publish_final(store, source["_id"], actor, prepare)
    store.update_one("customers", {"_id": "lc-customer"}, {"assigned_user_ids": [actor["_id"]]})
    store.update_one("users", {"_id": actor["_id"]}, {"role_id": role})
    if role == "manager_sales_admin": store.update_one("users", {"_id": "lc-employee"}, {"manager_id": actor["_id"]})
    response = authenticated.get("/api/v1/commission-settlements/balances?view=workspace")
    assert response.status_code == 200
    data = response.json["data"]
    assert data["balance_token"] is None and not data["can_settle"]
    assert not any(r["recipient_category"] == "CUSTOMER_INCENTIVE" for r in data["entries"])
    assert all(not r["can_approve"] and not r["can_reverse"] for r in data["entries"])
    if role == "user": assert data["entries"] == []
    if role == "manager_sales_admin": assert {r["recipient_id"] for r in data["entries"]} <= {"lc-employee", actor["_id"]}
    filtered = authenticated.get("/api/v1/commission-settlements/balances?view=workspace&recipient_category=CUSTOMER_INCENTIVE")
    assert filtered.json["data"]["entries"] == []
    assert authenticated.post("/api/v1/commission-settlements/approve", json=approval(store)).status_code == 403


def test_workspace_api_superadmin_customer_block_and_unauthed(app, authenticated, client):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    publish_final(store, source["_id"], actor, prepare)
    result = authenticated.get("/api/commission-settlements/balances?view=workspace").json["data"]
    customer = next(r for r in result["entries"] if r["recipient_category"] == "CUSTOMER_INCENTIVE")
    assert not customer["can_approve"] and "CUSTOMER_BENEFICIARY_UNVERIFIED" in customer["reasons"]
    anonymous = app.test_client()
    assert anonymous.get("/api/v1/commission-settlements/balances?view=workspace").status_code == 401


@pytest.mark.parametrize("user_id,expected", [("lc-employee", {"lc-employee"}), ("lc-manager", {"lc-employee", "lc-manager"})])
def test_real_employee_and_manager_sessions_receive_only_authorized_entries(app, authenticated, user_id, expected):
    from auth_helpers import seed_authenticated_session
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    store.update_one("users", {"_id": "lc-employee"}, {"manager_id": "lc-manager"})
    store.update_one("customers", {"_id": "lc-customer"}, {"assigned_user_ids": ["lc-employee", "lc-manager"]})
    publish_final(store, source["_id"], actor, prepare)
    scoped_client = app.test_client()
    seed_authenticated_session(app, scoped_client, user_id)
    response = scoped_client.get("/api/v1/commission-settlements/balances?view=workspace")
    assert response.status_code == 200
    data = response.json["data"]
    assert {r["recipient_id"] for r in data["entries"]} == expected
    assert {r["recipient_id"] for r in data["accounts"]} == expected
    assert not any(r["recipient_category"] == "CUSTOMER_INCENTIVE" for r in data["totals"])
    assert scoped_client.get("/api/v1/commission-settlements/balances?view=workspace&recipient_id=unrelated").json["data"]["entries"] == []


def test_manager_created_order_report_uses_existing_creator_behavior():
    from app.repositories.store import MemoryStore
    store = MemoryStore()
    actor, source = seed(store)
    store.update_one("orders", {"_id": source["_id"]}, {"created_by_user_id": "lc-manager", "created_by_role": "manager_sales_admin", "manager_id_at_creation": None})
    publish_final(store, source["_id"], actor, prepare)
    result = report(store, actor)
    assert {r["recipient_category"] for r in result["entries"]} == {"MANAGER_COMMISSION", "CUSTOMER_INCENTIVE"}
    assert not any(r["recipient_id"] == "lc-employee" for r in result["entries"])


def test_stale_eligibility_disables_recording_but_allows_pending_cancellation(ready):
    store, actor = ready
    approve(store, actor, approval(store))
    store.update_one("payments", {"_id": "lc-payment-one"}, {"status": "VOIDED"})
    result = report(store, actor)
    assert not result["settlements"][0]["can_record"]
    assert result["settlements"][0]["can_cancel"]


def test_historical_lines_respect_recipient_scope_and_pagination(ready):
    store, actor = ready
    for number in range(3):
        store.insert_one("incentives", {"_id": f"legacy-{number}", "incentive_lines": [
            {"recipient_user_id":"lc-employee","recipient_type":"USER","incentive_amount":12.345},
            {"recipient_user_id":"lc-manager","recipient_type":"MANAGER","incentive_amount":7},
            {"recipient_type":"CUSTOMER","incentive_amount":9}]})
    result = commission_view(store, actor, {"limit":"1", "history_page":"2"}, lambda parent, entry: entry is None or entry.get("recipient_id") == "lc-employee")
    assert result["historical_total"] == 3 and len(result["historical_records"]) == 1
    assert [r["recipient_user_id"] for r in result["historical_records"][0]["observed_lines"]] == ["lc-employee"]


def test_corrupt_source_snapshot_disables_actions_without_crashing_report(ready):
    store, actor = ready
    entry = store.find_one("commission_ledger", {"entry_type":"ACCRUAL", "recipient_id":"lc-employee"})
    store.update_one("commission_ledger", {"_id":entry["_id"]}, {"recipient_id": {"invalid":"recipient"}})
    result = report(store, actor)
    assert result["review_required"]
    assert all(not r["can_approve"] and not r["can_reverse"] for r in result["entries"])
