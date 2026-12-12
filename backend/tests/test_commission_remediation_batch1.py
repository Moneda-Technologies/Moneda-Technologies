"""Batch 1: persisted terminal guards, legacy DTO scope and exact EUR gates."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal

import pytest

from app.finance.publication import PublicationError, confirm_receipt, publish_final, reconcile_activation
from app.finance.service import payment_rollup, sync_order_payment_state
from app.finance.receipt_policy import invoice_eur, receipt_eur
from app.repositories.store import MemoryStore, utcnow
from auth_helpers import seed_authenticated_session
from test_commission_lifecycle import seed, receipt, prepare

FINANCIAL = ("orders", "order_confirmations", "payments", "incentives", "incentive_allocations", "commission_ledger", "audit_logs")
def financial_snapshot(store):
    return {name: deepcopy(store._data.get(name)) for name in FINANCIAL}


@pytest.fixture
def batch(app, authenticated):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    store.update_one("users", {"_id": "lc-employee"}, {"name": "Own Employee", "manager_id": "lc-manager"})
    store.update_one("users", {"_id": "lc-manager"}, {"name": "Hidden Manager"})
    store.update_one("customers", {"_id": "lc-customer"}, {"assigned_user_ids": ["lc-employee", "lc-manager", actor["_id"]]})
    return store, actor, source, authenticated


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("operation", ["create", "update", "submit", "confirm"])
@pytest.mark.parametrize("terminal", [{"status":"Cancelled"}, {"lifecycle_state":"CANCELLED"}, {"order_status":"CANCELED"}, {"status":"Deleted"}])
def test_terminal_receipt_requests_and_retries_leave_financial_records_unchanged(batch, prefix, operation, terminal):
    store, actor, source, client = batch
    payment = receipt(store)
    store.update_one("orders", {"_id": source["_id"]}, terminal)
    before = financial_snapshot(store)
    for _ in range(2):
        if operation == "create":
            response = client.post(prefix + "/payments", json={"order_id":source["_id"],"amount":"1.00","payment_date":"2026-12-01","status":"Working","lifecycle_state":"READY_TO_FINALIZE"})
        elif operation == "update": response = client.patch(f"{prefix}/payments/{payment['_id']}", json={"amount":"2.00","status":"CONFIRMED"})
        else: response = client.post(f"{prefix}/payments/{payment['_id']}/{operation}", json={"status":"Working"})
        assert response.status_code == 409
        assert response.json["error"] == "ORDER_TERMINAL"
        assert financial_snapshot(store) == before
    with pytest.raises(PublicationError): publish_final(store, source["_id"], actor, prepare)
    assert financial_snapshot(store) == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_compatibility_activation_cannot_revive_cancelled_source(batch, prefix):
    store, actor, source, client = batch
    publish_final(store, source["_id"], actor, prepare)
    parent = store.list("incentives")[0][0]
    received = receipt(store, status="CONFIRMED")
    store.update_one("orders", {"_id": source["_id"]}, {"status":"Cancelled"})
    before = financial_snapshot(store)
    response = client.post(f"{prefix}/incentives/{parent['_id']}/confirm-payment", json={"payment_id": received["_id"]})
    assert response.status_code == 409 and financial_snapshot(store) == before
    with pytest.raises(PublicationError): reconcile_activation(store, source["_id"])
    assert financial_snapshot(store) == before


def test_rollup_and_void_preserve_terminal_source_without_deleting_history(batch):
    store, actor, source, client = batch
    received = receipt(store)
    store.update_one("orders", {"_id": source["_id"]}, {"status":"Cancelled","lifecycle_state":"CANCELLED"})
    before = store.find_one("orders", {"_id":source["_id"]})
    assert sync_order_payment_state(store, source["_id"]) == before
    response = client.post(f"/api/v1/payments/{received['_id']}/void", json={"reason":"Cancel an unpaid receipt"})
    assert response.status_code == 200
    saved = store.find_one("orders", {"_id":source["_id"]})
    assert {k:v for k,v in saved.items() if k not in {"updated_at","commission_lifecycle_revision"}} == {k:v for k,v in before.items() if k not in {"updated_at","commission_lifecycle_revision"}}
    assert store.find_one("payments", {"_id":received["_id"]})["status"] == "VOIDED"


def test_legacy_void_cleanup_does_not_invent_missing_invoice_currency(batch):
    store, actor, source, client = batch
    received=receipt(store)
    store.update_one("orders", {"_id":source["_id"]}, {}, unset_fields=["currency"])
    before=store.find_one("orders", {"_id":source["_id"]})
    response=client.post(f"/api/v1/payments/{received['_id']}/void",json={"reason":"Unpaid historical cleanup"})
    assert response.status_code == 200
    saved=store.find_one("orders", {"_id":source["_id"]})
    assert "currency" not in saved
    assert {k:v for k,v in saved.items() if k not in {"updated_at","commission_lifecycle_revision"}} == {k:v for k,v in before.items() if k not in {"updated_at","commission_lifecycle_revision"}}


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_active_partial_receipt_remains_valid_and_publication_atomic(batch, prefix):
    store, actor, source, client = batch
    response = client.post(prefix+"/payments", json={"order_id":source["_id"],"amount":"10.00","payment_date":"2026-12-01"})
    assert response.status_code == 201
    received = response.json["data"]
    assert received["amount_decimal"] == "10.00"
    confirm_receipt(store, received["_id"], actor)
    publish_final(store, source["_id"], actor, prepare)
    parent = store.list("incentives")[0][0]
    assert parent["status"] == "ACTIVE" and parent["gross_incentive_amount_decimal"] == "4.00"
    assert parent["incentive_due_date"] == parent["payment_confirmation_date"] + timedelta(days=30)
    assert store.count("commission_ledger", {"entry_type":"ACCRUAL"}) == 3


def test_cancelled_working_order_writers_do_not_offer_an_implicit_reopen(batch):
    from app.orders.routes import _write_working_order
    store, actor, source, client = batch
    stale = deepcopy(source)
    store.update_one("orders", {"_id":source["_id"]}, {"status":"Cancelled","lifecycle_state":"CANCELLED"})
    before = financial_snapshot(store)
    with pytest.raises(PublicationError): _write_working_order(store, stale, {"status":"Working"})
    assert client.post(f"/api/v1/orders/{source['_id']}/materials-ready", json={}).status_code == 409
    assert financial_snapshot(store) == before


@pytest.fixture
def access_graph(batch, app):
    store, actor, source, client = batch
    for uid, role in (("other-employee","user"),("other-manager","manager_sales_admin"),("batch-admin","admin"),("unsupported","auditor")):
        store.insert_one("users", {"_id":uid,"role_id":role,"active":True,"name":uid,"incentive_rates":{"blankets":5 if role == "user" else 1}})
    store.update_one("users", {"_id":"other-employee"}, {"manager_id":"other-manager"})
    store.update_one("customers", {"_id":"lc-customer"}, {"assigned_user_ids":["lc-employee","lc-manager","other-employee","other-manager","batch-admin"]})
    first = publish_final(store, source["_id"], actor, prepare)["final"]
    other = {**source,"_id":"other-source","quotation_id":None,"created_by_user_id":"other-employee","salesperson_id":"other-employee","manager_id_at_creation":"other-manager"}
    store.insert_one("orders", other)
    second = publish_final(store, other["_id"], actor, prepare)["final"]
    parents = {row["order_id"]:row for row in store.list("incentives")[0]}
    def login(uid):
        c = app.test_client();seed_authenticated_session(app,c,uid);return c
    return store, parents[first["_id"]], parents[second["_id"]], login, client


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
@pytest.mark.parametrize("uid,own_ids,total", [("lc-employee",{"lc-employee"},Decimal(3)),("lc-manager",{"lc-employee","lc-manager"},Decimal(4)),("batch-admin",{"lc-employee","lc-manager","other-employee","other-manager"},Decimal(10))])
def test_legacy_list_and_detail_aggregates_cannot_leak_other_recipients(access_graph, prefix, uid, own_ids, total):
    store, own, other, login, _ = access_graph
    c = login(uid)
    response = c.get(prefix+"/incentives?include_cancelled=true&limit=500")
    assert response.status_code == 200
    rows = response.json["data"]["items"]
    assert {row["recipient_user_id"] for row in rows} == own_ids
    assert sum(Decimal(row["gross_incentive_amount_decimal"]) for row in rows) == total
    for row in rows:
        assert Decimal(row["gross_incentive_amount_decimal"]) == sum(Decimal(line["incentive_amount_decimal"]) for line in row["incentive_lines"])
        assert "bearer_name_snapshot" not in row and "manager_snapshot" not in row
        assert row["paid_amount"] is None
    own_result = c.get(f"{prefix}/incentives/{own['_id']}")
    assert own_result.status_code == 200
    data = own_result.json["data"]
    assert "bearer_name_snapshot" not in data and "bearer_designation_snapshot" not in data
    assert not data["customer_incentive_lines"]
    assert {r["recipient_user_id"] for r in data["incentive_lines"]} <= own_ids
    assert Decimal(data["gross_incentive_amount_decimal"]) == sum(Decimal(r["incentive_amount_decimal"]) for r in data["incentive_lines"])
    if uid != "batch-admin":
        assert c.get(f"{prefix}/incentives/{other['_id']}").status_code == 403
        assert c.get(f"{prefix}/incentives?order_id={other['order_id']}&recipient_user_id=other-employee").json["data"]["items"] == []
        assert c.get(f"{prefix}/incentives/{own['_id']}?recipient_user_id=other-employee").status_code == 404
    limited = c.get(prefix+"/incentives?limit=1&page=100&recipient_id=other-employee").json["data"]["items"]
    assert all(r["recipient_user_id"] in own_ids for r in limited)


def test_hidden_recipient_search_and_nested_customer_aliases_cannot_leak(access_graph):
    store, own, _, login, _ = access_graph
    parent = store.find_one("incentives", {"_id":own["_id"]})
    store.update_one("incentives", {"_id":own["_id"]}, {"customer_snapshot":{"name":"Allowed customer","incentive_bearer_name":"Hidden nested bearer"},"paid_amount":2,"credit_note_deduction":1})
    c = login("lc-employee")
    assert c.get("/api/v1/incentives?search=Hidden%20Manager").json["data"]["items"] == []
    response = c.get(f"/api/v1/incentives/{parent['_id']}").json["data"]
    assert response["customer_snapshot"] == {"name":"Allowed customer"}
    assert response["paid_amount"] is None and response["credit_note_deduction"] is None
    assert "creator_snapshot" not in response and "manager_snapshot" not in response


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_admin_existing_global_customer_permission_and_superadmin_reads_are_preserved(access_graph, prefix):
    store, own, other, login, sup = access_graph
    store.update_one("customers", {"_id":"lc-customer"}, {"assigned_user_ids":["lc-employee","lc-manager"]})
    admin=login("batch-admin")
    # The existing seeded Admin role grants customers.view_all. Removing a
    # customer assignment must not silently remove that established grant.
    assert len(admin.get(prefix+"/incentives").json["data"]["items"]) == 4
    assert admin.get(f"{prefix}/incentives/{own['_id']}").status_code == 200
    assert admin.get(prefix+"/customer-incentives").status_code == 403
    assert admin.post(f"{prefix}/incentives/{own['_id']}/pay",json={"paid_amount":100}).status_code == 403
    result=sup.get(prefix+"/incentives").json["data"]["items"]
    assert {r["recipient_user_id"] for r in result} == {"lc-employee","lc-manager","other-employee","other-manager"}
    assert sum(Decimal(r["gross_incentive_amount_decimal"]) for r in result) == 10


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_customer_views_remain_separate_and_visibility_and_scope_are_enforced(access_graph, prefix):
    store, own, other, login, sup = access_graph
    for uid in ("lc-employee","lc-manager","batch-admin","unsupported"):
        c = login(uid)
        assert c.get(prefix+"/customer-incentives").status_code == 403
        assert c.get(f"{prefix}/customer-incentives/{own['_id']}").status_code == 403
    store.update_one("app_settings", {"_id":"system"}, {"show_customer_incentives_to_salesperson":True,"show_customer_incentives_to_manager":True})
    employee = login("lc-employee")
    rows = employee.get(prefix+"/customer-incentives").json["data"]["items"]
    assert {r["_id"] for r in rows} == {own["_id"]}
    assert employee.get(f"{prefix}/customer-incentives/{other['_id']}").status_code == 403
    data = sup.get(f"{prefix}/customer-incentives/{own['_id']}").json["data"]
    assert Decimal(data["gross_incentive_amount_decimal"]) == 4
    assert all(r["recipient_type"] == "CUSTOMER" for r in data["incentive_lines"])
    assert data["paid_amount"] is None and "manager_snapshot" not in data
    assert data["bearer_name_snapshot"] == "Bearer"
    internal = sup.get(f"{prefix}/incentives/{own['_id']}?recipient_user_id=lc-employee").json["data"]
    assert Decimal(internal["gross_incentive_amount_decimal"]) == 3
    assert Decimal(str(internal["total_incentive"])) == 3
    assert {r["recipient_user_id"] for r in internal["allocations"]} == {"lc-employee"}


@pytest.mark.parametrize("path", ["/incentives", "/incentives/fake", "/customer-incentives", "/customer-incentives/fake"])
def test_legacy_reads_reject_unauthenticated_and_unsupported_roles(access_graph, app, path):
    store, own, _, login, _ = access_graph
    path = path.replace("fake",own["_id"])
    assert app.test_client().get("/api/v1"+path).status_code == 401
    assert login("unsupported").get("/api/v1"+path).status_code == 403


@pytest.mark.parametrize("display,rate", [("EUR",1),("USD",1.2),("INR",100),("INR",150)])
@pytest.mark.parametrize("amount,status", [("99.99","PARTIALLY_PAID"),("100.00","PAID"),("100.01","PAID")])
def test_advance_gate_compares_exact_common_eur_without_using_current_fx(display, rate, amount, status):
    store=MemoryStore();actor,source=seed(store)
    store.update_one("orders", {"_id":source["_id"]}, {"currency":display,"payment_terms":"Advance","exchange_rate":rate,"order_amount":100*rate,"totals":{"grand_total":100*rate}})
    receipt(store,status="CONFIRMED",amount=amount)
    saved=store.find_one("orders", {"_id":source["_id"]})
    assert payment_rollup(saved,store.list("payments")[0],strict_currency=True)["invoice_status"] == status
    before=deepcopy(store._data)
    if status == "PAID":
        publish_final(store,source["_id"],actor,prepare)
        assert {r["currency"] for r in store.list("commission_ledger")[0]} == {"EUR"}
        assert store.list("incentives")[0][0]["gross_incentive_amount_decimal"] == "4.00"
    else:
        with pytest.raises(PublicationError):publish_final(store,source["_id"],actor,prepare)
        assert store._data == before


def test_multiple_receipts_decimal_precision_and_grand_total_basis():
    order={"currency":"EUR","eur_totals":{"grand_total":"0.30"},"net_total_eur":"0.20"}
    rows=[{"amount":value,"currency":"EUR","status":"CONFIRMED"} for value in ("0.10","0.20")]
    result=payment_rollup(order,rows,strict_currency=True)
    assert result["invoice_status"] == "PAID" and result["confirmed_received_decimal"] == "0.30"
    assert result["invoice_amount_decimal"] == "0.30" # Do not omit invoiced transport/net difference.
    large={"currency":"EUR","eur_totals":{"grand_total":"9007199254740992.01"}}
    result=payment_rollup(large,[{"amount":9007199254740992.0,"amount_decimal":"9007199254740992.00","currency":"EUR","status":"CONFIRMED"}],strict_currency=True)
    assert result["invoice_status"] == "PARTIALLY_PAID" and result["remaining_balance_decimal"] == "0.01"
    assert receipt_eur({"amount":"1.005","currency":"EUR"}) == Decimal("1.01")


@pytest.mark.parametrize("order", [{"currency":"INR","order_amount":10000,"exchange_rate":100},{"currency":"INR","net_total_eur":100},{"currency":"BAD","eur_totals":{"grand_total":100}},{"eur_totals":{"grand_total":100}},{"currency":"EUR","eur_totals":{"grand_total":100},"master_totals":{"grand_total":99}}])
def test_ambiguous_or_missing_invoice_currency_evidence_rejected(order):
    with pytest.raises(PublicationError):invoice_eur(order,strict_currency=True)


@pytest.mark.parametrize("row", [{"amount":100},{"amount":100,"currency":"USD","exchange_rate":1.2,"amount_eur":83.33},{"amount":100,"currency":"INVALID"},{"amount":"NaN","currency":"EUR"},{"amount":100,"payment_amount":99,"currency":"EUR"}])
def test_unverified_receipt_currency_and_crafted_conversion_metadata_rejected(row):
    with pytest.raises(PublicationError):receipt_eur(row,strict_currency=True)


def test_confirmation_rejects_unlabelled_legacy_receipt_without_mutating_it(batch):
    store, actor, source, _ = batch
    received=receipt(store)
    store.update_one("payments", {"_id":received["_id"]}, {}, unset_fields=["currency"])
    before=financial_snapshot(store)
    with pytest.raises(PublicationError):confirm_receipt(store,received["_id"],actor)
    assert financial_snapshot(store) == before


def test_receipt_creation_rolls_back_if_non_eur_invoice_has_no_eur_total(batch):
    store, actor, source, c = batch
    store.update_one("orders", {"_id":source["_id"]}, {"currency":"INR","order_amount":10000,"totals":{"grand_total":10000}}, unset_fields=["eur_totals"])
    before,counters=financial_snapshot(store),deepcopy(store._counters)
    response=c.post("/api/v1/payments",json={"order_id":source["_id"],"amount":"100.00","payment_date":"2026-12-01"})
    assert response.status_code == 409
    assert financial_snapshot(store) == before and store._counters == counters


@pytest.mark.parametrize("currency", ["USD", "INR"])
def test_receipt_api_does_not_trust_client_fx_or_eur_amount(batch, currency):
    store,actor,source,c=batch
    before=financial_snapshot(store)
    response=c.post("/api/v1/payments",json={"order_id":source["_id"],"amount":"120.00","payment_date":"2026-12-01","currency":currency,"exchange_rate":1.2,"amount_eur":100})
    assert response.status_code == 422 and financial_snapshot(store) == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_api_advance_finalization_uses_persisted_eur_and_preserves_display(batch, monkeypatch, prefix):
    from app.orders import routes
    store,actor,source,c=batch
    store.update_one("orders", {"_id":source["_id"]}, {"payment_terms":"Advance","currency":"INR","order_amount":10000,"totals":{"grand_total":10000},"exchange_rate":None})
    monkeypatch.setattr(routes,"_record_order_version",lambda *a,**k:{})
    monkeypatch.setattr(routes,"_archive_order_version",lambda *a,**k:{})
    monkeypatch.setattr(routes,"_ensure_order_pdf",lambda row:(b"synthetic",row))
    received=c.post(prefix+"/payments",json={"order_id":source["_id"],"payment_amount":"100.00","payment_date":"2026-12-01"})
    assert received.status_code == 201
    confirm_receipt(store,received.json["data"]["_id"],actor)
    response=c.post(f"{prefix}/orders/{source['_id']}/finalize",json={})
    assert response.status_code == 201
    final=store.find_one("order_confirmations",{"_id":response.json["data"]["_id"]})
    assert final["order_amount"] == 10000 and final["currency"] == "INR" and final["eur_totals"]["grand_total"] == 100
