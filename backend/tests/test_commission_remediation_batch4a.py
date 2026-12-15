"""Batch 4A: no persistent storage or external calls; startup receipt safety only."""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pymongo.errors import OperationFailure

from app.finance.publication import PublicationError
from app.finance.service import _preflight_payment_repair, repair_payment_states
from app.repositories.store import MemoryStore, utcnow


def source(store, suffix="a", *, legacy=False):
    return store.insert_one("orders", {"_id":"startup-order-"+suffix, "order_number":"SYNTHETIC-"+suffix,
        "customer_id":"synthetic-customer", "currency":"EUR", "order_amount":100,
        "totals":{"grand_total":100}, "status":"Working", "payment_terms":"POD",
        **({} if legacy else {"record_type":"ORDER"})})


def receipt(store, order, suffix="a", *, confirmed=False):
    return store.insert_one("payments", {"_id":"startup-receipt-"+suffix,
        "order_id":order["_id"], "oc_id":order["_id"], "customer_id":"synthetic-customer",
        "amount":10, "payment_amount":10, "amount_decimal":"10.00", "payment_amount_decimal":"10.00",
        "currency":"EUR", "status":"PAID", "reference_number":"ORIGINAL-REFERENCE-"+suffix,
        "payment_date":utcnow()-timedelta(days=40), "audit":[{"action":"original_history"}],
        **({"confirmed_at":utcnow()-timedelta(days=31), "confirmed_by_user_id":"historical-actor"} if confirmed else {})})


@pytest.fixture
def startup():
    store=MemoryStore()
    order=source(store)
    row=receipt(store,order)
    return store,order,row


def no_writes(monkeypatch,store):
    def forbidden(*args,**kwargs):
        pytest.fail("Validation must finish before any storage write or source lock")
    for name in ("update_one","insert_one","delete_one","next_counter"):
        monkeypatch.setattr(store,name,forbidden)


@pytest.mark.parametrize("fault", ["invoice_currency","invoice_total","receipt_currency","amount","confirmation_date",
    "partial_confirmation","orphan","aliases","customer","cancelled","missing_final","missing_quote","wrong_final","audit"])
def test_late_invalid_record_causes_zero_mutations_in_entire_batch(startup,monkeypatch,fault):
    store,first,first_receipt=startup
    late=source(store,"z",legacy=fault=="missing_quote")
    row=receipt(store,late,"z",confirmed=fault in {"receipt_currency","confirmation_date","partial_confirmation"})
    if fault=="invoice_currency": store.update_one("orders",{"_id":late["_id"]},{},unset_fields=["currency"])
    if fault=="invoice_total": store.update_one("orders",{"_id":late["_id"]},{},unset_fields=["order_amount","totals"])
    if fault=="receipt_currency": store.update_one("payments",{"_id":row["_id"]},{},unset_fields=["currency"])
    if fault=="amount": store.update_one("payments",{"_id":row["_id"]},{"amount_decimal":"NaN"})
    if fault=="confirmation_date": store.update_one("payments",{"_id":row["_id"]},{"confirmed_at":"not-a-date"})
    if fault=="partial_confirmation": store.update_one("payments",{"_id":row["_id"]},{},unset_fields=["confirmed_by_user_id"])
    if fault=="orphan": store.delete_one("orders",{"_id":late["_id"]})
    if fault=="aliases": store.update_one("payments",{"_id":row["_id"]},{"oc_id":first["_id"]})
    if fault=="customer": store.update_one("payments",{"_id":row["_id"]},{"customer_id":"unrelated-customer"})
    if fault=="cancelled": store.update_one("orders",{"_id":late["_id"]},{"status":"Cancelled"})
    if fault=="missing_final": store.update_one("orders",{"_id":late["_id"]},{"final_oc_id":"missing-final"})
    if fault=="wrong_final":
        store.insert_one("order_confirmations",{"_id":"startup-wrong-final","source_order_id":first["_id"],"customer_id":"synthetic-customer"})
        store.update_one("orders",{"_id":late["_id"]},{"final_oc_id":"startup-wrong-final"})
    if fault=="audit": store.update_one("payments",{"_id":row["_id"]},{"audit":{"action":"malformed_history"}})
    if fault=="missing_quote": store.update_one("orders",{"_id":late["_id"]},{"quotation_id":"missing-quote"})
    before=deepcopy(store._data)
    no_writes(monkeypatch,store)
    with pytest.raises(PublicationError): repair_payment_states(store)
    assert store._data==before


@pytest.mark.parametrize("confirmed", [False,True])
def test_success_preserves_money_references_history_and_is_idempotent(startup,monkeypatch,confirmed):
    store,order,row=startup
    if confirmed:
        store.update_one("payments",{"_id":row["_id"]},{"confirmed_at":utcnow()-timedelta(days=31),"confirmed_by_user_id":"historical-actor"})
    original=store.find_one("payments",{"_id":row["_id"]})
    assert repair_payment_states(store)=={"payments":1,"orders":1}
    changed=store.find_one("payments",{"_id":row["_id"]})
    assert changed["status"]==("CONFIRMED" if confirmed else "AWAITING SUPERADMIN CONFIRMATION")
    assert {k:v for k,v in changed.items() if k not in {"status","submitted_at","audit","updated_at"}}=={k:v for k,v in original.items() if k not in {"status","submitted_at","audit","updated_at"}}
    assert changed["audit"][:-1]==original["audit"]
    assert changed["audit"][-1]["action"]=="payment_state_repaired"
    assert store.find_one("orders",{"_id":order["_id"]})["confirmed_received"]==(10 if confirmed else 0)
    completed=deepcopy(store._data)
    no_writes(monkeypatch,store)
    assert repair_payment_states(store)=={"payments":0,"orders":1}
    assert store._data==completed


def test_startup_ignores_zero_confirmed_receipt_without_rewriting_history(monkeypatch, caplog):
    store = MemoryStore()
    order = source(store)
    legacy = store.insert_one("payments", {
        "_id": "legacy-zero", "order_id": order["_id"], "customer_id": order["customer_id"],
        "status": "CONFIRMED", "amount": 0, "payment_amount_decimal": "0.00", "currency": "EUR",
        "confirmed_at": utcnow(), "audit": [{"action": "original_history"}],
    })

    assert repair_payment_states(store) == {"payments": 0, "orders": 1}
    assert "legacy_zero_confirmed_ignored payment_id=legacy-zero" in caplog.text
    assert store.find_one("orders", {"_id": order["_id"]})["confirmed_received"] == 0
    assert store.find_one("payments", {"_id": legacy["_id"]}) == legacy
    assert store.count("commission_ledger") == store.count("incentives") == 0
    completed = deepcopy(store._data)
    no_writes(monkeypatch, store)
    assert repair_payment_states(store) == {"payments": 0, "orders": 1}
    assert store._data == completed


@pytest.mark.parametrize("other_evidence", [
    {"payment_amount": 5}, {"payment_amount": "NaN"}, {"amount": -1}, {"amount": "0.001"}, {"currency": "USD"},
])
def test_other_invalid_confirmed_receipt_evidence_still_aborts_repair(monkeypatch, other_evidence):
    store = MemoryStore()
    order = source(store)
    store.insert_one("payments", {"_id": "invalid-confirmed", "order_id": order["_id"],
                                  "status": "CONFIRMED", "amount": 0, "currency": "EUR", **other_evidence})
    before = deepcopy(store._data)
    no_writes(monkeypatch, store)
    with pytest.raises(PublicationError):
        repair_payment_states(store)
    assert store._data == before


def test_preflight_is_read_only_and_projects_all_mirrors(startup,monkeypatch):
    store,order,row=startup
    store.update_one("orders",{"_id":order["_id"]},{},unset_fields=["record_type"])
    store.update_one("orders",{"_id":order["_id"]},{"quotation_id":"startup-quote","final_oc_id":"startup-final"})
    store.insert_one("order_confirmations",{"_id":"startup-final","source_order_id":order["_id"],"customer_id":"synthetic-customer"})
    store.insert_one("quotations",{"_id":"startup-quote","status":"Sent"})
    before=deepcopy(store._data)
    no_writes(monkeypatch,store)
    plan,sources,result=_preflight_payment_repair(store)
    assert store._data==before
    assert sources=={order["_id"]} and result=={"payments":1,"orders":1}
    assert {key[0] for key in plan.updates}=={"payments","orders","order_confirmations","quotations"}


@pytest.mark.parametrize("stage", ["source_lock","receipt","order","final","quotation"])
def test_apply_failure_rolls_back_receipts_and_all_financial_mirrors(startup,monkeypatch,stage):
    store,order,row=startup
    store.update_one("orders",{"_id":order["_id"]},{"quotation_id":"startup-quote","final_oc_id":"startup-final"},unset_fields=["record_type"])
    store.insert_one("order_confirmations",{"_id":"startup-final","source_order_id":order["_id"],"customer_id":"synthetic-customer"})
    store.insert_one("quotations",{"_id":"startup-quote","status":"Sent"})
    before=deepcopy(store._data)
    update=store.update_one
    def failed(collection,query,changes,**kwargs):
        if ((stage=="source_lock" and "commission_lifecycle_revision" in changes)
            or (stage=="receipt" and collection=="payments")
            or (stage=="order" and collection=="orders" and "payment_status" in changes)
            or (stage=="final" and collection=="order_confirmations")
            or (stage=="quotation" and collection=="quotations")):
            raise RuntimeError("synthetic apply failure")
        return update(collection,query,changes,**kwargs)
    monkeypatch.setattr(store,"update_one",failed)
    with pytest.raises(RuntimeError,match="synthetic apply failure"): repair_payment_states(store)
    assert store._data==before
    monkeypatch.setattr(store,"update_one",update)
    assert repair_payment_states(store)["payments"]==1


def test_unsupported_atomic_storage_fails_closed_without_fallback(monkeypatch):
    session=MagicMock()
    session.with_transaction.side_effect=OperationFailure("synthetic unsupported transaction",code=20)
    client=MagicMock()
    client.start_session.return_value.__enter__.return_value=session
    base=SimpleNamespace(client=client,db=MagicMock())
    monkeypatch.setattr("app.finance.service._preflight_payment_repair",lambda store:(SimpleNamespace(updates={"required":True}),set(),{}))
    with pytest.raises(PublicationError) as error: repair_payment_states(base)
    assert error.value.code=="COMMISSION_TRANSACTION_FAILED"
    assert not base.db.mock_calls


def test_empty_startup_is_read_only_and_keeps_catalog_and_service_initialization(app,monkeypatch):
    store=app.extensions["store"]
    assert store.count("products")>0 and store.count("roles")>0
    assert "exchange_rate_service" in app.extensions and "email_service" in app.extensions
    before=deepcopy(store._data)
    no_writes(monkeypatch,store)
    assert repair_payment_states(store)=={"payments":0,"orders":0}
    assert store._data==before


def test_create_app_rejects_invalid_repair_without_changing_financial_records(startup,monkeypatch):
    import app as app_module
    from app.config import TestConfig
    store,order,row=startup
    store.update_one("orders",{"_id":order["_id"]},{},unset_fields=["currency"])
    before=deepcopy(store._data)
    monkeypatch.setattr(app_module,"build_store",lambda config:store)
    with pytest.raises(PublicationError,match="currency"): app_module.create_app(TestConfig)
    for name in ("payments","orders","order_confirmations","quotations","incentives","incentive_allocations","commission_ledger"):
        assert store._data.get(name)==before.get(name)


def test_full_startup_twice_preserves_completed_receipt_and_unrelated_functionality(startup,monkeypatch):
    import app as app_module
    from app.config import TestConfig
    store,order,row=startup
    monkeypatch.setattr(app_module,"build_store",lambda config:store)
    first=app_module.create_app(TestConfig)
    assert first.extensions["store"] is store and store.count("products")>0
    completed={name:deepcopy(store._data.get(name)) for name in ("payments","orders","order_confirmations","quotations")}
    second=app_module.create_app(TestConfig)
    assert second.extensions["store"] is store and "email_service" in second.extensions
    assert {name:store._data.get(name) for name in completed}==completed


def test_conflicting_rollup_mirrors_fail_preflight_before_writes(startup,monkeypatch):
    store,order,row=startup
    final=store.insert_one("order_confirmations",{"_id":"startup-final","source_order_id":order["_id"],
        "customer_id":"synthetic-customer","currency":"EUR","order_amount":200,"totals":{"grand_total":200}})
    store.update_one("orders",{"_id":order["_id"]},{"final_oc_id":final["_id"]})
    receipt(store,final,"z")
    before=deepcopy(store._data)
    no_writes(monkeypatch,store)
    with pytest.raises(PublicationError,match="conflicting mirror"): repair_payment_states(store)
    assert store._data==before


def test_nonlegacy_rollup_failure_does_not_repair_earlier_legacy_receipt(startup,monkeypatch):
    store,order,row=startup
    late=source(store,"z")
    store.update_one("orders",{"_id":late["_id"]},{},unset_fields=["currency"])
    pending=receipt(store,late,"z")
    store.update_one("payments",{"_id":pending["_id"]},{"status":"AWAITING SUPERADMIN CONFIRMATION"})
    before=deepcopy(store._data)
    no_writes(monkeypatch,store)
    with pytest.raises(PublicationError): repair_payment_states(store)
    assert store._data==before


def test_unlabelled_unconfirmed_legacy_row_remains_unknown_and_only_returns_to_review(startup):
    store,order,row=startup
    store.update_one("payments",{"_id":row["_id"]},{},unset_fields=["currency"])
    repair_payment_states(store)
    saved=store.find_one("payments",{"_id":row["_id"]})
    assert "currency" not in saved and saved["status"]=="AWAITING SUPERADMIN CONFIRMATION"
    assert store.find_one("orders",{"_id":order["_id"]})["confirmed_received"]==0


def test_validation_reads_every_payment_page_before_any_mutation(startup,monkeypatch):
    store,order,row=startup
    store._data["payments"]=[{**deepcopy(row),"_id":f"startup-receipt-{i:05d}"} for i in range(1001)]
    store._data["payments"][-1]["amount_decimal"]="NaN"
    before=deepcopy(store._data)
    no_writes(monkeypatch,store)
    with pytest.raises(PublicationError): repair_payment_states(store)
    assert store._data==before


def test_truncated_final_relationship_set_fails_closed(startup,monkeypatch):
    store,order,row=startup
    for index in range(11):
        store.insert_one("order_confirmations",{"_id":f"startup-final-{index}","source_order_id":order["_id"]})
    before=deepcopy(store._data)
    no_writes(monkeypatch,store)
    with pytest.raises(PublicationError,match="truncated relationship"): repair_payment_states(store)
    assert store._data==before


def test_missing_target_during_apply_rolls_back_prior_writes(startup,monkeypatch):
    store,order,row=startup
    before=deepcopy(store._data)
    update=store.update_one
    def lost_target(collection,query,changes,**kwargs):
        if collection=="orders" and "payment_status" in changes: return None
        return update(collection,query,changes,**kwargs)
    monkeypatch.setattr(store,"update_one",lost_target)
    with pytest.raises(PublicationError,match="target changed"): repair_payment_states(store)
    assert store._data==before


def test_concurrent_startup_retries_commit_one_repair(startup):
    from concurrent.futures import ThreadPoolExecutor
    store,order,row=startup
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda unused:repair_payment_states(store),range(4)))
    assert sum(result["payments"] for result in results)==1
    saved=store.find_one("payments",{"_id":row["_id"]})
    assert len([a for a in saved["audit"] if a["action"]=="payment_state_repaired"])==1


def test_noop_repair_does_not_require_a_mutation_session():
    memory=MemoryStore()
    readonly=SimpleNamespace(list=memory.list,find_one=memory.find_one)
    assert repair_payment_states(readonly)=={"payments":0,"orders":0}


def test_changed_evidence_is_revalidated_inside_transaction(startup,monkeypatch):
    import app.finance.service as service
    store,order,row=startup
    original=service._preflight_payment_repair
    snapshots=[]
    def changed_after_preview(target):
        plan=original(target)
        if target is store:
            store._data["orders"][0].pop("currency")
            snapshots.append(deepcopy(store._data))
        return plan
    monkeypatch.setattr(service,"_preflight_payment_repair",changed_after_preview)
    no_writes(monkeypatch,store)
    with pytest.raises(PublicationError,match="currency"): repair_payment_states(store)
    assert store._data==snapshots[0]
