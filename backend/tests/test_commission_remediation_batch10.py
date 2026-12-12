"""Quarantine is a read-only classification, never historical data repair."""
from copy import deepcopy
import pytest
from app.finance.review import historical_review
from app.finance.settlements import approve, finish, balances, require_reversed
from app.finance.service import cancel_unpaid_incentives_for_order
from app.finance.publication import PublicationError
from app.finance.ledger import reconcile_ledger
from app.finance.commission_view import commission_view
from test_commission_settlements import ready, approval, payment
from test_commission_remediation_batch7 import issued

@pytest.mark.parametrize("currency,lines,reason", [
    (None,[],"CURRENCY_UNKNOWN"),
    ("EUR",[{"incentive_currency_snapshot":"USD"}],"CURRENCY_CONFLICT"),
    ("EUR",[{"incentive_currency_snapshot":"EUR","recipient_type":"USER"}],"BENEFICIARY_MAPPING_MISSING"),
    ("EUR",[{"incentive_currency_snapshot":"EUR","recipient_type":"USER","recipient_user_id":"one","recipient_snapshot":{"_id":"two"}}],"BENEFICIARY_MAPPING_CONFLICT"),
])
def test_historical_categories_never_supply_zero_or_payment_facts(currency,lines,reason):
    row={"incentive_currency_snapshot":currency,"incentive_lines":lines,"status":"PAID","paid_amount":0}
    before=deepcopy(row)
    result=historical_review(row)
    assert result["review_status"]=="REVIEW_REQUIRED"
    assert reason in result["review_reasons"]
    assert result["liability_decimal"] is None
    assert result["verified_paid"] is None and result["verified_unpaid"] is None
    assert result["payment_evidence"]=="AMBIGUOUS" and row==before

@pytest.mark.parametrize("row", [{},{"gross_incentive_amount":0,"paid_amount":0,"credit_note_deduction":0},{"gross_incentive_amount":10,"status":"PAID"}])
def test_legacy_cannot_archive_by_absence_or_numeric_zero(ready,row):
    store,actor=ready
    parent=store.insert_one("incentives",{"_id":"legacy","order_id":"legacy-order",**row})
    before=deepcopy(store._data)
    with pytest.raises(PublicationError): require_reversed(store,[parent])
    with pytest.raises(PublicationError): cancel_unpaid_incentives_for_order(store,"legacy-order")
    assert store._data==before

@pytest.mark.parametrize("value", [None,"NaN","invalid"])
def test_invalid_amount_stays_null_in_entries_aggregates_and_workspace(ready,value):
    store,actor=ready
    entry=next(r for r in store.list("commission_ledger")[0] if r.get("recipient_category")=="EMPLOYEE_COMMISSION")
    store.update_one("commission_ledger",{"_id":entry["_id"]},{"amount_decimal":value})
    before=deepcopy(store._data)
    report=balances(store)
    item=next(r for r in report["entries"] if r["accrual_entry_id"]==entry["_id"])
    assert item["accrued_decimal"] is None and item["settled_decimal"] is None
    assert item["state"]=="REVIEW_REQUIRED"
    account=next(r for r in report["balances"] if r["recipient_category"]=="EMPLOYEE_COMMISSION")
    assert account["accrued_decimal"] is None
    view=commission_view(store,actor,{},lambda p,e:True)
    assert view["review_required"] is True
    assert next(r for r in view["totals"] if r["recipient_category"]=="EMPLOYEE_COMMISSION")["accrued_decimal"] is None
    assert reconcile_ledger(store)["complete"] is False
    assert store._data==before

@pytest.mark.parametrize("change", ["currency_missing","currency_conflict","beneficiary_missing","beneficiary_conflict"])
@pytest.mark.parametrize("action",["approval","payment"])
def test_quarantined_evidence_blocks_approval_payment_with_no_mutation(ready,change,action):
    store,actor=ready
    record=approve(store,actor,issued(store,actor,"approval",approval(store))) if action=="payment" else None
    body=issued(store,actor,"payment",payment(store,record),record["_id"]) if record else issued(store,actor,"approval",approval(store))
    if change=="currency_missing": store.update_one("payments",{"_id":"lc-payment-one"},{"currency":None})
    if change=="currency_conflict": store.update_one("orders",{"_id":"lc-source"},{"master_currency":"USD"})
    if change=="beneficiary_missing": store.delete_one("users",{"_id":"lc-employee"})
    if change=="beneficiary_conflict":
        parent=store.list("incentives")[0][0]
        lines=deepcopy(parent["incentive_lines"])
        for line in lines:
            if line.get("recipient_user_id")=="lc-employee":line["recipient_snapshot"]={"_id":"other"}
        store.update_one("incentives",{"_id":parent["_id"]},{"incentive_lines":lines})
    before=deepcopy(store._data)
    with pytest.raises(PublicationError):
        if record: finish(store,actor,record["_id"],body)
        else: approve(store,actor,body)
    assert store._data==before
    # New issuance against the changed state also fails, independently of a stale token.
    with pytest.raises(PublicationError):
        issued(store,actor,"approval",approval(store))


def test_historical_review_scope_and_no_writes(ready,monkeypatch):
    store,actor=ready
    parent=store.insert_one("incentives",{"_id":"legacy","order_id":"old","status":"PAID","gross_incentive_amount":999,"incentive_lines":[
        {"recipient_type":"USER","recipient_user_id":"visible","incentive_amount":10},
        {"recipient_type":"USER","recipient_user_id":"hidden","incentive_amount":989}]})
    before=deepcopy(store._data)
    def no_write(*args,**kwargs): raise AssertionError("Read attempted storage mutation")
    for method in ("update_one","insert_one","delete_one","upsert_one"):
        monkeypatch.setattr(store,method,no_write)
    def visible(p,e):return p["_id"]=="legacy" and (e is None or e.get("recipient_id")=="visible")
    view=commission_view(store,actor,{},visible)
    row=view["historical_records"][0]
    assert row["review_status"]=="REVIEW_REQUIRED" and row["verified_paid"] is None
    assert [l["recipient_user_id"] for l in row["observed_lines"]]==["visible"]
    assert "999" not in str(row) and "hidden" not in str(row)
    assert commission_view(store,actor,{},lambda p,e:False)["historical_total"]==0
    assert store._data==before


def test_valid_ledger_and_verified_payment_remain_unchanged(ready):
    store,actor=ready
    original=deepcopy(store._data["commission_ledger"])
    record=approve(store,actor,issued(store,actor,"approval",approval(store)))
    finish(store,actor,record["_id"],issued(store,actor,"payment",payment(store,record),record["_id"]))
    report=balances(store)
    assert report["discrepancies"]==[] and reconcile_ledger(store)["complete"] is True
    row=next(r for r in report["entries"] if r["recipient_category"]=="EMPLOYEE_COMMISSION")
    assert row["settled_decimal"]=="2.00" and row["available_decimal"]=="1.00"
    for value in original: assert store.find_one("commission_ledger", {"_id":value["_id"]})==value


def test_orphan_allocation_cannot_be_discarded_as_zero(ready):
    store,actor=ready
    store.insert_one("incentive_allocations",{"_id":"orphan","order_id":"orphan-oc","paid_amount":0})
    before=deepcopy(store._data)
    with pytest.raises(PublicationError): require_reversed(store,[],order_id="orphan-oc")
    with pytest.raises(PublicationError): cancel_unpaid_incentives_for_order(store,"orphan-oc")
    assert store._data==before


def test_legacy_zero_mirrors_do_not_invent_paid_status(app,authenticated):
    from app.finance.service import read_incentive_totals
    store=app.extensions["store"]
    store.insert_one("order_confirmations",{"_id":"old","record_type":"ORDER_CONFIRMATION","customer_id":"company-moneda-demo","status":"Finalized"})
    row=store.insert_one("incentives",{"_id":"unknown-history","order_id":"old","customer_id":"company-moneda-demo","status":"ACTIVE","gross_incentive_amount":0,"payment_confirmation_date":"2020-01-01T00:00:00Z","incentive_lines":[]})
    before=deepcopy(store._data)
    assert read_incentive_totals(store,row["_id"])["status"]=="ACTIVE"
    response=authenticated.get("/api/v1/incentives/unknown-history")
    assert response.status_code==200,response.json
    dto=response.json["data"]
    assert dto["review_status"]=="REVIEW_REQUIRED" and dto["verified_paid"] is None
    assert dto["net_payable_incentive"] is None and dto["paid_amount"] is None
    assert dto["liability_decimal"] is None
    assert store._data["incentives"]==before["incentives"]


def test_unknown_banking_record_stays_visible_without_fabricated_balance(app,authenticated):
    store=app.extensions["store"]
    store.insert_one("order_confirmations",{"_id":"legacy-bank-oc","record_type":"ORDER_CONFIRMATION","customer_id":"company-moneda-demo","status":"Finalized"})
    row=store.insert_one("payments",{"_id":"legacy-bank-receipt","order_id":"legacy-bank-oc","customer_id":"company-moneda-demo","status":"PAID","amount":10})
    before=deepcopy(store._data)
    response=authenticated.get("/api/v1/payments")
    assert response.status_code==200,response.json
    item=next(r for r in response.json["data"]["items"] if r["_id"]==row["_id"])
    assert item["workflow_status"]=="PAID" and item["review_status"]=="REVIEW_REQUIRED"
    assert item["remaining_balance"] is None and item["payment_evidence"]=="UNVERIFIED"
    assert response.json["data"]["summary"]["outstanding"] is None
    assert store._data["payments"]==before["payments"]
