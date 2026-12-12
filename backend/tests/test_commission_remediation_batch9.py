"""Startup boundaries and diagnostics: isolated MemoryStore/mocks only."""
from copy import deepcopy
from unittest.mock import Mock
import pytest
from flask import Flask
from app import create_app
from app.config import TestConfig
from app.repositories.store import MemoryStore
from app.finance.publication import PublicationError, TransactionStore
from app.finance.service import repair_payment_states
from app.startup import StartupOperation, preflight_conversions, repair_startup_conversions


def fixtures():
    store=MemoryStore()
    store.insert_one("orders",{"_id":"source","record_type":"ORDER","currency":"EUR","order_amount":100,"status":"Working"})
    store.insert_one("payments",{"_id":"receipt","order_id":"source","currency":"EUR","amount":10,"status":"PAID"})
    return store


def quote(store,key="quote"):
    return store.insert_one("quotations",{"_id":key,"status":"Converted to Order","converted_order_id":"missing","history":[{"status":"Accepted"}]})


def test_quotation_preflight_zero_mutations_and_repeat_no_writes():
    store=MemoryStore();quote(store)
    before=deepcopy(store._data)
    plan,result=preflight_conversions(store)
    assert plan.updates and store._data==before
    assert repair_startup_conversions(store)["repaired"]==1
    assert store.count("audit_logs")==1
    before=deepcopy(store._data)
    assert repair_startup_conversions(store)["repaired"]==0
    assert store._data==before

@pytest.mark.parametrize("bad",["history",["bad"],{}])
def test_malformed_late_record_rejects_entire_quotation_batch(bad):
    store=MemoryStore();quote(store)
    store.insert_one("quotations",{"_id":"late","history":bad})
    before=deepcopy(store._data)
    with pytest.raises(PublicationError): repair_startup_conversions(store)
    assert store._data==before

@pytest.mark.parametrize("stage",["quotation","audit","archive"])
def test_apply_failure_rolls_back_quotation_and_history(stage,monkeypatch):
    store=MemoryStore();quote(store)
    store.insert_one("orders",{"_id":"archived","status":"Deleted","quotation_id":"quote"})
    before=deepcopy(store._data)
    original_update=TransactionStore.update_one;original_insert=TransactionStore.insert_one
    def update(self,collection,*a,**kw):
        if (stage=="quotation" and collection=="quotations") or (stage=="archive" and collection=="orders"):
            raise RuntimeError("storage failure")
        return original_update(self,collection,*a,**kw)
    def insert(self,collection,*a,**kw):
        if stage=="audit" and collection=="audit_logs": raise RuntimeError("storage failure")
        return original_insert(self,collection,*a,**kw)
    monkeypatch.setattr(TransactionStore,"update_one",update);monkeypatch.setattr(TransactionStore,"insert_one",insert)
    with pytest.raises(RuntimeError): repair_startup_conversions(store)
    assert store._data==before


def test_later_failure_keeps_committed_receipt_and_retry_does_not_replay(monkeypatch):
    store=fixtures();quote(store)
    assert repair_payment_states(store)["payments"]==1
    receipt=deepcopy(store.find_one("payments",{"_id":"receipt"}))
    original=TransactionStore.insert_one
    def failed(self,collection,*a,**kw):
        if collection=="audit_logs": raise RuntimeError("later repair failed")
        return original(self,collection,*a,**kw)
    with monkeypatch.context() as patch:
        patch.setattr(TransactionStore,"insert_one",failed)
        with pytest.raises(RuntimeError): repair_startup_conversions(store)
    assert store.find_one("payments",{"_id":"receipt"})==receipt
    assert repair_payment_states(store)["payments"]==0
    assert repair_startup_conversions(store)["repaired"]==1
    assert store.find_one("payments",{"_id":"receipt"})==receipt
    for name in ("incentives","commission_ledger","commission_settlements","commission_effects"):
        assert store.count(name)==0


def test_invalid_receipt_progress_reports_no_writes(caplog):
    store=fixtures();store.update_one("orders",{"_id":"source"},{"currency":None})
    before=deepcopy(store._data)
    app=Flask("diagnostics");operation=StartupOperation(app,"receipt_repair")
    with pytest.raises(PublicationError):
        operation.run(lambda:repair_payment_states(store,progress=operation.progress))
    assert operation.state["stage"]=="preflight"
    assert operation.state["mutation_began"] is False
    assert operation.state["outcome_uncertain"] is False
    assert store._data==before


def test_failure_observability_sanitized_and_optional_policy(caplog):
    app=Flask("diagnostics")
    def failed(): raise RuntimeError("token=SECRET customer-sensitive")
    operation=StartupOperation(app,"required")
    with pytest.raises(RuntimeError): operation.run(failed)
    assert "SECRET" not in caplog.text and "customer-sensitive" not in caplog.text
    assert "startup_operation" in caplog.text and "required" in caplog.text
    optional=StartupOperation(app,"optional",required=False)
    assert optional.run(failed) is None
    assert optional.state["status"]=="failed"


def test_late_preflight_failure_prevents_receipt_and_service_start(monkeypatch):
    store=fixtures();quote(store)
    store.insert_one("quotations",{"_id":"invalid","history":"bad"})
    import app as module
    monkeypatch.setattr(module,"build_store",lambda config:store)
    monkeypatch.setattr(module,"seed",lambda *a,**kw:None)
    service=Mock();monkeypatch.setattr(module,"ZohoMailOAuth",service)
    with pytest.raises(PublicationError): create_app(TestConfig)
    assert store.find_one("payments",{"_id":"receipt"})["status"]=="PAID"
    service.assert_not_called()


def test_required_receipt_failure_blocks_later_repairs_and_services(monkeypatch):
    store=fixtures();store.update_one("orders",{"_id":"source"},{"currency":None})
    import app as module
    monkeypatch.setattr(module,"build_store",lambda config:store)
    monkeypatch.setattr(module,"seed",lambda *a,**kw:None)
    later=Mock();monkeypatch.setattr(module,"repair_startup_conversions",later)
    with pytest.raises(PublicationError): create_app(TestConfig)
    later.assert_not_called()


def test_inventory_order_and_optional_worker_failure(monkeypatch):
    import app.communication.security_outbox as outbox
    monkeypatch.setattr(outbox,"initialize_security_email_worker",Mock(side_effect=RuntimeError("worker unavailable")))
    app=create_app(TestConfig)
    names=[row["operation"] for row in app.extensions["startup_operations"]]
    expected=["store_indexes","seed","ensure_business_logic_schema","sync_blanket_catalog","sync_underpacking_catalog","sync_machine_catalog","sync_commercial_units","repair_customer_assignments","quotation_preflight","receipt_repair","quotation_repair","email_status","initialize_device_limits","optional_login_email_worker"]
    assert names==expected
    assert app.extensions["startup_operations"][-1]["status"]=="failed"
    assert app.test_client().get("/health").status_code==200
    assert "recover-commission-effects" in app.cli.commands


def test_invalid_email_configuration_precedes_database_mutations(monkeypatch):
    import app as module
    build=Mock();monkeypatch.setattr(module,"build_store",build)
    with pytest.raises(RuntimeError,match="EMAIL_PROVIDER"):
        create_app({"TESTING":True,"EMAIL_PROVIDER":"invalid"})
    build.assert_not_called()


def test_index_failure_stops_bootstrap_and_redacts_exception(monkeypatch,caplog):
    import app as module
    def failed(config): raise RuntimeError("SECRET credentials customer details")
    monkeypatch.setattr(module,"build_store",failed)
    later=Mock();monkeypatch.setattr(module,"seed",later)
    with pytest.raises(RuntimeError): create_app(TestConfig)
    later.assert_not_called()
    assert "SECRET" not in caplog.text and "customer details" not in caplog.text
    assert "store_indexes" in caplog.text


def test_late_required_failure_never_starts_optional_delivery(monkeypatch):
    import app.devices.migration as migration
    import app.communication.security_outbox as outbox
    def failed(store): raise RuntimeError("device metadata unavailable")
    monkeypatch.setattr(migration,"initialize_device_limits",failed)
    worker=Mock();monkeypatch.setattr(outbox,"initialize_security_email_worker",worker)
    with pytest.raises(RuntimeError): create_app(TestConfig)
    worker.assert_not_called()


def test_transaction_revalidation_observes_new_conversion_without_writes(monkeypatch):
    import app.startup as module
    store=MemoryStore();quote(store)
    original=module.preflight_conversions
    calls=[]
    def preflight(base):
        result=original(base)
        calls.append(1)
        if len(calls)==1:
            store.insert_one("orders",{"_id":"new-order","record_type":"ORDER","status":"Working","quotation_id":"quote"})
            store.update_one("quotations",{"_id":"quote"},{"converted_order_id":"new-order"})
        return result
    monkeypatch.setattr(module,"preflight_conversions",preflight)
    stages=[]
    result=module.repair_startup_conversions(store,progress=lambda stage,**facts:stages.append((stage,facts)))
    assert len(calls)==2 and result["repaired"]==0
    assert store.count("audit_logs")==0
    assert stages[-1][0]=="noop" and stages[-1][1]["mutation_confirmed"] is False
