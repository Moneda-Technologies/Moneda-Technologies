"""Durable derived work, isolated MemoryStore and provider mocks only."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest.mock import Mock
import pytest
from app.finance.effects import COLLECTION, TerminalEffectError, drain, run_job
from app.finance.publication import publish_final, confirm_receipt
from app.repositories.store import utcnow
from test_commission_lifecycle import seed, prepare, receipt

@pytest.fixture
def published(app):
    store=app.extensions["store"]
    actor,source=seed(store,"user-demo-admin")
    outcome=publish_final(store,source["_id"],actor,prepare)
    return app,store,actor,source,outcome["final"]


def job(store,kind):
    return next(r for r in store.list(COLLECTION,limit=100)[0] if r["effect_type"]==kind)


def due(store,row):
    store.update_one(COLLECTION,{"_id":row["_id"]},{"next_retry_at":utcnow()-timedelta(seconds=1)})


def financial(store):
    return {name:deepcopy(store._data.get(name)) for name in ("orders","payments","incentives","incentive_allocations","commission_ledger","commission_settlements","commission_reversals")}

@pytest.mark.parametrize("kind",["oc_pdf","oc_archive","receipt_notification"])
def test_committed_failure_is_durable_and_recovery_never_repeats_finance(published,kind):
    app,store,actor,source,final=published
    if kind=="receipt_notification":
        payment=receipt(store)
        confirm_receipt(store,payment["_id"],actor)
    row=job(store,kind)
    before=financial(store)
    def broken(*args): raise RuntimeError("password=DO_NOT_STORE token=secret customer-payload")
    result=run_job(app,row["_id"],broken)
    assert result["status"]=="retryable_failure" and result["attempts"]==1
    assert "secret" not in str(result) and "DO_NOT_STORE" not in str(result)
    assert financial(store)==before
    due(store,row)
    handler=Mock()
    assert run_job(app,row["_id"],handler)["status"]=="completed"
    assert run_job(app,row["_id"],handler)["status"]=="completed"
    assert handler.call_count==1
    assert financial(store)==before


def test_enqueue_failure_rolls_back_financial_commit(published,monkeypatch):
    app,store,actor,source,final=published
    payment=receipt(store)
    before=deepcopy(store._data)
    original=store.upsert_one
    def broken(collection,*args,**kwargs):
        if collection==COLLECTION: raise RuntimeError("outbox unavailable")
        return original(collection,*args,**kwargs)
    monkeypatch.setattr(store,"upsert_one",broken)
    with pytest.raises(RuntimeError): confirm_receipt(store,payment["_id"],actor)
    assert store._data==before


def test_publication_replay_does_not_duplicate_jobs(published):
    app,store,actor,source,final=published
    before=deepcopy(store._data[COLLECTION])
    publish_final(store,source["_id"],actor,prepare)
    assert store._data[COLLECTION]==before


def test_terminal_failure_is_explicit(published):
    app,store,*_=published
    row=job(store,"oc_pdf")
    def terminal(*args): raise TerminalEffectError("sensitive source detail")
    result=run_job(app,row["_id"],terminal)
    assert result["status"]=="terminal_failure"
    assert result["last_error"]=="SOURCE_REVIEW_REQUIRED"
    handler=Mock()
    run_job(app,row["_id"],handler)
    handler.assert_not_called()


def test_concurrent_claims_have_one_active_handler(published):
    app,store,*_=published
    row=job(store,"oc_pdf")
    entered,release=Event(),Event()
    def handler(*args): entered.set();assert release.wait(5)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(run_job,app,row["_id"],handler)
        assert entered.wait(5)
        second=pool.submit(run_job,app,row["_id"],Mock(side_effect=AssertionError("duplicate claim")))
        assert second.result()["status"]=="processing"
        release.set()
        assert first.result()["status"]=="completed"


def test_expired_lease_recovers_and_old_claim_cannot_complete(published):
    app,store,*_=published
    row=job(store,"oc_pdf")
    store.update_one(COLLECTION,{"_id":row["_id"]},{"status":"processing","claim":"old","lease_until":utcnow()-timedelta(seconds=1)})
    result=run_job(app,row["_id"],Mock())
    assert result["status"]=="completed" and result["claim"]!="old"
    assert store.update_one(COLLECTION,{"_id":row["_id"],"claim":"old"},{"status":"retryable_failure"}) is None


def test_pending_records_survive_reconstructed_app_and_cli(published,monkeypatch):
    app,store,*_=published
    from flask import Flask
    from app.finance.effects import register_recovery_cli
    restarted=Flask("restart")
    restarted.extensions["store"]=store
    register_recovery_cli(restarted)
    handler=Mock()
    monkeypatch.setattr("app.finance.effects.perform",handler)
    result=restarted.test_cli_runner().invoke(args=["recover-commission-effects","--limit","10"])
    assert result.exit_code==0,result.output
    assert handler.call_count==2
    assert all(r["status"]=="completed" for r in store.list(COLLECTION)[0])


def test_actual_pdf_repair_archive_and_duplicate_reuse(published,monkeypatch):
    app,store,actor,source,final=published
    renderer=Mock(side_effect=RuntimeError("transient renderer"))
    monkeypatch.setattr("app.orders.routes.render_order_confirmation_pdf",renderer)
    row=job(store,"oc_pdf")
    assert run_job(app,row["_id"])["status"]=="retryable_failure"
    assert store.count("order_versions")==1
    renderer.side_effect=None;renderer.return_value=b"%PDF synthetic"
    due(store,row)
    assert run_job(app,row["_id"])["status"]=="completed"
    assert store.count("order_versions")==1 and store.count("order_documents")==1
    calls=renderer.call_count
    run_job(app,row["_id"])
    assert renderer.call_count==calls
    archive=Mock(return_value={"workdrive_sync_status":"FAILED"})
    monkeypatch.setattr("app.services.document_archive.archive_version",archive)
    row=job(store,"oc_archive")
    assert run_job(app,row["_id"])["status"]=="retryable_failure"
    archive.return_value={"workdrive_sync_status":"SYNCED"}
    due(store,row)
    assert run_job(app,row["_id"])["status"]=="completed"


def test_actual_notification_failure_and_retry(published):
    app,store,actor,source,final=published
    store.update_one("orders",{"_id":source["_id"]},{"customer_snapshot":{"email":"synthetic@example.com"}})
    payment=receipt(store)
    confirm_receipt(store,payment["_id"],actor)
    row=job(store,"receipt_notification")
    before=financial(store)
    mail=Mock(side_effect=RuntimeError("credential=SECRET"))
    app.extensions["email_service"]=Mock(send=mail)
    assert run_job(app,row["_id"])["status"]=="retryable_failure"
    mail.side_effect=None;mail.return_value={"id":"synthetic"}
    due(store,row)
    assert run_job(app,row["_id"])["status"]=="completed"
    run_job(app,row["_id"])
    assert mail.call_count==2 and financial(store)==before
    assert store.count("email_logs")==1


def test_missing_source_and_missing_recipient_terminal(published):
    app,store,actor,source,final=published
    payment=receipt(store)
    confirm_receipt(store,payment["_id"],actor)
    row=job(store,"receipt_notification")
    assert run_job(app,row["_id"])["status"]=="terminal_failure"
    store.delete_one("order_confirmations",{"_id":final["_id"]})
    assert run_job(app,job(store,"oc_pdf")["_id"])["status"]=="terminal_failure"


def test_oc_notification_intent_is_durable_before_send(published,monkeypatch):
    from app.orders.routes import _send_order_email
    app,store,actor,source,final=published
    store.update_one("order_confirmations",{"_id":final["_id"]},{"customer_snapshot":{"email":"synthetic@example.com"}})
    final=store.find_one("order_confirmations",{"_id":final["_id"]})
    monkeypatch.setattr("app.orders.routes.render_order_confirmation_pdf",lambda *a,**k:b"%PDF synthetic")
    assert run_job(app,job(store,"oc_pdf")["_id"])["status"]=="completed"
    mail=Mock(side_effect=RuntimeError("provider secret"))
    app.extensions["email_service"]=Mock(send_order_confirmation=mail)
    with app.test_request_context():
        with pytest.raises(RuntimeError): _send_order_email(final,"order_confirmation",b"%PDF synthetic")
    row=job(store,"oc_notification")
    assert row["status"]=="retryable_failure"
    before=financial(store)
    mail.side_effect=None;mail.return_value={"id":"synthetic"}
    due(store,row)
    assert run_job(app,row["_id"])["status"]=="completed"
    run_job(app,row["_id"])
    assert mail.call_count==2 and financial(store)==before


def test_failed_ack_keeps_durable_lease_and_never_replays_finance(published,monkeypatch):
    from app.finance.effects import attempt_job
    app,store,*_=published
    row=job(store,"oc_pdf")
    original=store.update_one
    def failed_ack(collection,query,changes,**kw):
        if collection==COLLECTION and changes.get("status")=="completed": raise RuntimeError("storage unavailable")
        return original(collection,query,changes,**kw)
    monkeypatch.setattr(store,"update_one",failed_ack)
    monkeypatch.setattr("app.finance.effects.perform",Mock())
    before=financial(store)
    assert attempt_job(app,row["_id"])["status"]=="retryable_failure"
    assert store.find_one(COLLECTION,{"_id":row["_id"]})["status"]=="processing"
    assert financial(store)==before


def test_publication_outbox_failure_aborts_entire_graph(app,monkeypatch):
    store=app.extensions["store"]
    actor,source=seed(store,"user-demo-admin")
    before=deepcopy(store._data)
    original=store.upsert_one
    def failed(collection,*args,**kwargs):
        if collection==COLLECTION: raise RuntimeError("outbox unavailable")
        return original(collection,*args,**kwargs)
    monkeypatch.setattr(store,"upsert_one",failed)
    with pytest.raises(RuntimeError): publish_final(store,source["_id"],actor,prepare)
    assert store._data==before


def test_archive_waits_for_pdf_without_financial_changes(published):
    app,store,*_=published
    before=financial(store)
    result=run_job(app,job(store,"oc_archive")["_id"])
    assert result["status"]=="retryable_failure"
    assert financial(store)==before


def test_inconsistent_receipt_reference_fails_closed(published):
    app,store,actor,*_=published
    payment=receipt(store)
    confirm_receipt(store,payment["_id"],actor)
    row=job(store,"receipt_notification")
    store.update_one(COLLECTION,{"_id":row["_id"]},{"financial_reference":"different"})
    app.extensions["email_service"]=Mock()
    assert run_job(app,row["_id"])["status"]=="terminal_failure"
    app.extensions["email_service"].send.assert_not_called()
