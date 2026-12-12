"""Step 3 financial publication: isolated memory tests and Mongo adapter contracts."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pymongo.errors import OperationFailure
from pymongo import ReadPreference

from app.finance.publication import (
    PublicationError, TransactionStore, atomic, confirm_receipt, publish_final,
)
from app.finance.service import IncentiveConfigurationError, PAYMENT_STATUS_AWAITING
from app.repositories.store import MemoryStore, utcnow


def seed(store, actor_id="lifecycle-superadmin"):
    actor = store.find_one("users", {"_id": actor_id}) or store.insert_one("users", {"_id": actor_id, "role_id": "superadmin", "active": True})
    store.insert_one("users", {"_id": "lc-employee", "role_id": "user", "active": True, "incentive_rates": {"blankets": 3}})
    store.insert_one("users", {"_id": "lc-manager", "role_id": "manager_sales_admin", "active": True, "incentive_rates": {"blankets": 1}})
    store.insert_one("customers", {"_id": "lc-customer", "customer_code": "LC", "name": "Synthetic customer", "active": True,
        "have_to_give_incentive": True, "incentive_bearer_name": "Bearer", "incentive_designation": "Buyer", "customer_incentive_percentage": 4})
    store.insert_one("quotations", {"_id": "lc-quote", "status": "Converted to Order"})
    source = store.insert_one("orders", {"_id": "lc-source", "order_number": "MT-ORD-LC-001", "record_type": "ORDER",
        "created_by_user_id": "lc-employee", "created_by_role": "user", "manager_id_at_creation": "lc-manager",
        "salesperson_id": "lc-employee", "customer_id": "lc-customer", "quotation_id": "lc-quote",
        "client_type_at_creation": "DEALER", "currency": "EUR", "master_currency": "EUR", "order_amount": 100,
        "totals": {"grand_total": 100}, "eur_totals": {"grand_total": 100}, "status": "Working", "version": 1,
        "payment_terms": "POD", "materials_ready_for_dispatch": True, "finalized": False, "locked": False,
        "lines": [{"item_id": "lc-line", "category_id": "blankets", "line_total": 100, "master_final_total": 100}]})
    return actor, source


def prepare(tx, source):
    # The actual engine is called only by production publish_final, never here.
    sequence = tx.next_counter("synthetic-oc")
    return {**deepcopy(source), "_id": "discarded", "source_order_id": source["_id"], "order_number": f"TEST-OC-{sequence}",
            "oc_number": f"TEST-OC-{sequence}", "record_type": "ORDER_CONFIRMATION", "status": "Finalized",
            "finalized_at": utcnow(), "finalized": True, "locked": True}


def receipt(store, *, amount=10, status=PAYMENT_STATUS_AWAITING, suffix="one"):
    return store.insert_one("payments", {"_id": f"lc-payment-{suffix}", "order_id": "lc-source", "oc_id": "lc-source",
        "customer_id": "lc-customer", "amount": amount, "payment_amount": amount, "currency": "EUR", "status": status,
        **({"confirmed_at": utcnow()} if status == "CONFIRMED" else {})})


@pytest.fixture
def lifecycle():
    store = MemoryStore()
    actor, source = seed(store)
    return store, actor, source


def published(store):
    parent = store.list("incentives", {}, limit=100)[0]
    assert len(parent) == 1
    parent = parent[0]
    children = store.list("incentive_allocations", {"incentive_id": parent["_id"]}, limit=100)[0]
    assert len(children) == 3  # Employee, additive manager and separate customer.
    assert parent["gross_incentive_amount_decimal"] == "4.00"
    assert parent["customer_incentive_amount_snapshot"] == 4
    assert {row["source_order_id"] for row in children} == {"lc-source"}
    assert {row["order_id"] for row in children} == {parent["order_id"]}
    assert {row["commission_publication_id"] for row in children} == {parent["commission_publication_id"]}
    assert {row["commission_publication_state"] for row in children} == {"PUBLISHED"}
    return parent, children


def reverse_published_for_cancellation(store, actor):
    """Step 5 requires explicit recipient corrections before archive/cancel."""
    from app.finance.settlements import balances, reverse
    for entry in balances(store)["entries"]:
        reverse(store, actor, {"idempotency_key": "cancel-" + entry["accrual_entry_id"],
            "accrual_entry_id": entry["accrual_entry_id"], "amount_decimal": entry["accrued_decimal"],
            "balance_token": balances(store)["balance_token"], "reason": "Synthetic explicit cancellation"})


def test_normal_pending_publication_and_repeated_request(lifecycle):
    store, actor, source = lifecycle
    first = publish_final(store, source["_id"], actor, prepare)
    parent, children = published(store)
    assert parent["status"] == "PENDING PAYMENT"
    assert {row["status"] for row in children} == {"PENDING"}
    assert store.find_one("orders", {"_id": source["_id"]})["final_oc_id"] == first["final"]["_id"]
    assert store.find_one("quotations", {"_id": "lc-quote"})["final_oc_id"] == first["final"]["_id"]
    again = publish_final(store, source["_id"], actor, prepare)
    assert not again["created"] and again["final"] == first["final"]
    assert store._counters["synthetic-oc"] == 1
    assert published(store)[0] == parent


@pytest.mark.parametrize("before,terms,amount", [(True, "Advance", 100), (True, "POD", 10), (False, "POD", 10)])
def test_receipt_and_finalization_orders_preserve_partial_policy(lifecycle, before, terms, amount):
    store, actor, source = lifecycle
    store.update_one("orders", {"_id": source["_id"]}, {"payment_terms": terms})
    payment = receipt(store, amount=amount)
    if before:
        assert confirm_receipt(store, payment["_id"], actor)["incentive"] is None
    outcome = publish_final(store, source["_id"], actor, prepare)
    if not before:
        confirm_receipt(store, payment["_id"], actor)
    parent, children = published(store)
    assert parent["status"] == "ACTIVE"
    assert {row["status"] for row in children} == {"ACTIVE"}
    confirmed = store.find_one("payments", {"_id": payment["_id"]})["confirmed_at"]
    assert parent["incentive_due_date"] == confirmed + timedelta(days=30)
    assert parent["activation_payment_id"] == payment["_id"]
    assert {row["activation_payment_id"] for row in children} == {payment["_id"]}
    assert outcome["final"]["source_order_id"] == source["_id"]


def test_confirmation_retry_is_idempotent_no_second_audit(lifecycle):
    store, actor, source = lifecycle
    publish_final(store, source["_id"], actor, prepare)
    payment = receipt(store)
    confirm_receipt(store, payment["_id"], actor)
    parent, children = published(store)
    audit_count = store.count("audit_logs")
    assert confirm_receipt(store, payment["_id"], actor)["repeated"]
    assert store.count("audit_logs") == audit_count
    assert published(store) == (parent, children)


@pytest.mark.parametrize("stage", ["oc", "parent", "second-allocation", "source-finalized", "audit"])
def test_failure_midway_rolls_back_all_records_and_counters(lifecycle, monkeypatch, stage):
    store, actor, source = lifecycle
    snapshot, counters = deepcopy(store._data), deepcopy(store._counters)
    insert, update = store.insert_one, store.update_one
    allocations = 0

    def fail_insert(collection, values):
        nonlocal allocations
        if collection == "incentive_allocations": allocations += 1
        if (stage == "oc" and collection == "order_confirmations") or (stage == "parent" and collection == "incentives") or (stage == "second-allocation" and allocations == 2) or (stage == "audit" and collection == "audit_logs"):
            raise RuntimeError("synthetic interrupted write")
        return insert(collection, values)

    def fail_update(collection, query, changes, **kwargs):
        if stage == "source-finalized" and collection == "orders" and changes.get("finalized"):
            raise RuntimeError("synthetic interrupted write")
        return update(collection, query, changes, **kwargs)

    monkeypatch.setattr(store, "insert_one", fail_insert)
    monkeypatch.setattr(store, "update_one", fail_update)
    with pytest.raises(RuntimeError): publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot and store._counters == counters
    monkeypatch.setattr(store, "insert_one", insert)
    monkeypatch.setattr(store, "update_one", update)
    assert publish_final(store, source["_id"], actor, prepare)["created"]
    published(store)


def test_calculation_failure_has_no_oc_or_financial_children(lifecycle):
    store, actor, source = lifecycle
    store.update_one("users", {"_id": "lc-manager"}, {"incentive_rates": {}})
    snapshot = deepcopy(store._data)
    with pytest.raises(IncentiveConfigurationError): publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot and not store._counters


def test_payment_failure_rolls_back_confirmation_and_activation(lifecycle, monkeypatch):
    store, actor, source = lifecycle
    publish_final(store, source["_id"], actor, prepare)
    payment = receipt(store)
    snapshot = deepcopy(store._data)
    update = store.update_one

    def fail(collection, query, changes, **kwargs):
        if collection == "incentives" and changes.get("status") == "ACTIVE":
            raise RuntimeError("synthetic activation failure")
        return update(collection, query, changes, **kwargs)
    monkeypatch.setattr(store, "update_one", fail)
    with pytest.raises(RuntimeError): confirm_receipt(store, payment["_id"], actor)
    assert store._data == snapshot
    monkeypatch.setattr(store, "update_one", update)
    confirm_receipt(store, payment["_id"], actor)
    assert published(store)[0]["status"] == "ACTIVE"


@pytest.mark.parametrize("terms,ready,amount", [("Advance", True, 10), ("POD", False, 10)])
def test_incomplete_source_gate_never_publishes(lifecycle, terms, ready, amount):
    store, actor, source = lifecycle
    store.update_one("orders", {"_id": source["_id"]}, {"payment_terms": terms, "materials_ready_for_dispatch": ready})
    receipt(store, amount=amount, status="CONFIRMED")
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError): publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot


def test_concurrent_finalization_and_confirmation(lifecycle):
    store, actor, source = lifecycle
    payment = receipt(store)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: publish_final(store, source["_id"], actor, prepare) if i % 2 else confirm_receipt(store, payment["_id"], actor), range(20)))
    assert len(results) == 20
    assert store.count("order_confirmations") == 1 and store.count("incentives") == 1
    assert published(store)[0]["status"] == "ACTIVE"
    assert store.count("audit_logs", {"action": "order.finalized"}) == 1
    assert store.count("audit_logs", {"action": "payment.confirm"}) == 1


def test_lost_success_response_retry_uses_same_snapshot(lifecycle, monkeypatch):
    store, actor, source = lifecycle
    first = publish_final(store, source["_id"], actor, prepare)
    parent, children = published(store)
    store.update_one("users", {"_id": "lc-employee"}, {"incentive_rates": {"blankets": 5}})
    monkeypatch.setattr("app.finance.service.build_internal_incentive_lines", lambda *a, **k: pytest.fail("Historical snapshot recalculated"))
    retry = publish_final(store, source["_id"], actor, prepare)
    assert retry["final"]["_id"] == first["final"]["_id"]
    assert published(store) == (parent, children)


@pytest.mark.parametrize("operation", ["publish", "confirm"])
def test_unauthorized_direct_service_call_changes_nothing(lifecycle, operation):
    store, actor, source = lifecycle
    payment = receipt(store)
    actor = store.insert_one("users", {"_id": "lc-admin", "role_id": "admin", "active": True})
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError) as exc:
        if operation == "publish": publish_final(store, source["_id"], actor, prepare)
        else: confirm_receipt(store, payment["_id"], actor)
    assert exc.value.status == 403 and store._data == snapshot


@pytest.mark.parametrize("status", ["Cancelled", "Deleted"])
def test_cancelled_deleted_source_never_publishes_or_confirms(lifecycle, status):
    store, actor, source = lifecycle
    payment = receipt(store)
    store.update_one("orders", {"_id": source["_id"]}, {"status": status})
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError): publish_final(store, source["_id"], actor, prepare)
    with pytest.raises(PublicationError): confirm_receipt(store, payment["_id"], actor)
    assert store._data == snapshot


@pytest.mark.parametrize("changes", [{"amount": 0}, {"amount": "0.004"}, {"status": "REJECTED"}, {"customer_id": "foreign"}, {"oc_id": "foreign"}, {"currency": "USD"}])
def test_failed_or_inconsistent_payment_cannot_activate(lifecycle, changes):
    store, actor, source = lifecycle
    publish_final(store, source["_id"], actor, prepare)
    payment = receipt(store)
    store.update_one("payments", {"_id": payment["_id"]}, changes)
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError): confirm_receipt(store, payment["_id"], actor)
    assert store._data == snapshot


def test_historical_partial_publication_is_review_only(lifecycle):
    store, actor, source = lifecycle
    store.insert_one("order_confirmations", {"_id": "old-final", "source_order_id": source["_id"]})
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError, match="review"): publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot


def test_stale_editor_cannot_overwrite_published_source(lifecycle):
    from app.orders.routes import _write_working_order
    store, actor, source = lifecycle
    publish_final(store, source["_id"], actor, prepare)
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError): _write_working_order(store, source, {"order_amount": 999})
    assert store._data == snapshot


def test_unsupported_mongo_transactions_fail_closed():
    session = MagicMock()
    session.with_transaction.side_effect = OperationFailure("Transactions require replica set", code=20)
    client = MagicMock()
    client.start_session.return_value.__enter__.return_value = session
    store = SimpleNamespace(client=client, db=MagicMock())
    with pytest.raises(PublicationError) as exc:
        atomic(store, lambda tx: pytest.fail("Sequential fallback used"))
    assert exc.value.status == 503
    assert session.with_transaction.call_args.kwargs["read_concern"].level == "snapshot"
    assert session.with_transaction.call_args.kwargs["write_concern"].document == {"w": "majority"}
    assert session.with_transaction.call_args.kwargs["read_preference"] == ReadPreference.PRIMARY
    assert not store.db.mock_calls


def test_mongo_adapter_threads_session_through_all_operations():
    db, session = MagicMock(), object()
    tx = TransactionStore(SimpleNamespace(db=db), session)
    coll = db.__getitem__.return_value
    coll.find_one_and_update.return_value = {"_id": "row"}
    tx.find_one("x", {})
    tx.list("x")
    tx.count("x")
    tx.insert_one("x", {})
    tx.update_one("x", {}, {})
    tx.upsert_one("x", {"key": 1}, {})
    tx.delete_one("x", {})
    db.quotation_counters.find_one_and_update.return_value = {"sequence": 1}
    assert tx.next_counter("counter") == 1
    tx.ensure_counter_at_least("counter", 1)
    for method in (coll.find_one, coll.find, coll.count_documents, coll.insert_one, coll.find_one_and_update,
                   coll.delete_one, db.quotation_counters.find_one_and_update, db.quotation_counters.update_one):
        assert method.call_args.kwargs["session"] is session


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_api_finalization_partial_receipt_legacy_activation_and_retries(app, authenticated, prefix, monkeypatch):
    from app.orders import routes
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    monkeypatch.setattr(routes, "_record_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_archive_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_ensure_order_pdf", lambda row: (b"synthetic", row))
    finalized = authenticated.post(f"{prefix}/orders/{source['_id']}/finalize", json={})
    assert finalized.status_code == 201, finalized.json
    parent, children = published(store)
    payment = receipt(store)
    confirmed = authenticated.post(f"{prefix}/payments/{payment['_id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.json
    assert authenticated.post(f"{prefix}/payments/{payment['_id']}/confirm", json={}).status_code == 200
    assert authenticated.post(f"{prefix}/incentives/{parent['_id']}/confirm-payment", json={"payment_id": payment["_id"]}).status_code == 200
    assert authenticated.post(f"{prefix}/orders/{source['_id']}/finalize", json={}).status_code == 200
    assert published(store)[0]["status"] == "ACTIVE"
    immutable = deepcopy(store.find_one("order_confirmations", {"_id": finalized.json["data"]["_id"]}))
    edited = authenticated.patch(f"{prefix}/orders/{source['_id']}", json={"notes": "unsafe"})
    assert edited.status_code == 423
    assert store.find_one("order_confirmations", {"_id": immutable["_id"]}) == immutable
    assert authenticated.post(f"{prefix}/payments/{payment['_id']}/void", json={"reason": "synthetic"}).status_code == 409


def test_api_unpaid_cancellation_preserves_history_and_cannot_reactivate(app, authenticated, monkeypatch):
    from app.orders import routes
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    monkeypatch.setattr(routes, "_record_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_archive_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_ensure_order_pdf", lambda row: (b"synthetic", row))
    assert authenticated.post(f"/api/v1/orders/{source['_id']}/finalize", json={}).status_code == 201
    parent, children = published(store)
    original_lines = deepcopy(parent["incentive_lines"])
    assert authenticated.delete(f"/api/v1/incentives/{parent['_id']}", json={"reason": "synthetic"}).status_code == 409
    reverse_published_for_cancellation(store, actor)
    assert authenticated.delete(f"/api/v1/incentives/{parent['_id']}", json={"reason": "synthetic"}).status_code == 200
    payment = receipt(store)
    assert authenticated.post(f"/api/v1/payments/{payment['_id']}/confirm", json={}).status_code == 409
    assert store.find_one("payments", {"_id": payment["_id"]})["status"] == PAYMENT_STATUS_AWAITING
    row = store.find_one("incentives", {"_id": parent["_id"]})
    assert row["status"] == "CANCELLED" and row["incentive_lines"] == original_lines
    assert store.count("incentive_allocations", {"incentive_id": parent["_id"]}) == 3
    assert authenticated.post(f"/api/v1/orders/{source['_id']}/finalize", json={}).status_code == 409


def test_api_anonymous_cannot_finalize_or_confirm(app, client):
    store = app.extensions["store"]
    actor, source = seed(store)
    payment = receipt(store)
    snapshot = deepcopy(store._data)
    assert client.post(f"/api/v1/orders/{source['_id']}/finalize", json={}).status_code == 401
    assert client.post(f"/api/v1/payments/{payment['_id']}/confirm", json={}).status_code == 401
    assert store._data == snapshot


@pytest.mark.parametrize("role", ["admin", "user", "manager_sales_admin"])
def test_api_lower_roles_cannot_publish_or_confirm(app, authenticated, role):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    payment = receipt(store)
    store.update_one("users", {"_id": actor["_id"]}, {"role_id": role})
    source_before = store.find_one("orders", {"_id": source["_id"]})
    assert authenticated.post(f"/api/v1/orders/{source['_id']}/finalize", json={}).status_code == 403
    assert authenticated.post(f"/api/v1/payments/{payment['_id']}/confirm", json={}).status_code == 403
    assert store.find_one("orders", {"_id": source["_id"]}) == source_before
    assert store.count("incentives") == 0


def test_api_new_unpaid_oc_deletion_is_atomic_and_does_not_republish(app, authenticated, monkeypatch):
    from app.orders import routes
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    monkeypatch.setattr(routes, "_record_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_archive_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_ensure_order_pdf", lambda row: (b"synthetic", row))
    response = authenticated.post(f"/api/v1/orders/{source['_id']}/finalize", json={})
    final_id = response.json["data"]["_id"]
    parent, children = published(store)
    assert authenticated.delete(f"/api/v1/orders/{final_id}", json={"reason": "synthetic"}).status_code == 409
    reverse_published_for_cancellation(store, actor)
    assert authenticated.delete(f"/api/v1/orders/{final_id}", json={"reason": "synthetic"}).status_code == 200
    assert store.find_one("incentives", {"_id": parent["_id"]})["status"] == "CANCELLED"
    assert store.count("incentive_allocations", {"incentive_id": parent["_id"]}) == 3
    assert store.find_one("order_confirmations", {"_id": final_id})["status"] == "Deleted"
    assert authenticated.post(f"/api/v1/orders/{source['_id']}/finalize", json={}).status_code == 409


def test_legacy_final_only_source_compatibility_activation(app, authenticated):
    store = app.extensions["store"]
    final = store.insert_one("order_confirmations", {"_id": "lc-legacy-final", "customer_id": "company-moneda-demo", "status": "Finalized", "order_amount": 100})
    parent = store.insert_one("incentives", {"order_id": final["_id"], "status": "PENDING PAYMENT", "gross_incentive_amount": 3})
    payment = store.insert_one("payments", {"order_id": final["_id"], "status": "CONFIRMED", "amount": 10, "confirmed_at": utcnow()})
    response = authenticated.post(f"/api/v1/incentives/{parent['_id']}/confirm-payment", json={"payment_id": payment["_id"]})
    assert response.status_code == 200, response.json
    assert response.json["data"]["status"] == "ACTIVE"


def test_preexisting_source_snapshot_blocks_stale_commercial_edit(lifecycle):
    from app.orders.routes import _write_working_order
    store, actor, source = lifecycle
    store.insert_one("incentives", {"order_id": source["_id"], "gross_incentive_amount": 9})
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError): _write_working_order(store, source, {"order_amount": 200})
    assert store._data == snapshot


def test_corrupt_existing_allocation_is_not_repaired_or_reported_complete(lifecycle):
    store, actor, source = lifecycle
    publish_final(store, source["_id"], actor, prepare)
    parent, children = published(store)
    store.update_one("incentive_allocations", {"_id": children[0]["_id"]}, {"incentive_amount_decimal": "999.00"})
    snapshot = deepcopy(store._data)
    with pytest.raises(PublicationError, match="differs"):
        publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot


def test_incorrect_child_write_aborts_publication(lifecycle, monkeypatch):
    store, actor, source = lifecycle
    snapshot = deepcopy(store._data)
    insert = store.insert_one
    def wrong(collection, values):
        if collection == "incentive_allocations": values = {**values, "incentive_amount_decimal": "999.00"}
        return insert(collection, values)
    monkeypatch.setattr(store, "insert_one", wrong)
    with pytest.raises(PublicationError): publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot


def test_cancellation_failure_rolls_back_parent_children_and_oc(app, authenticated, monkeypatch):
    from app.orders import routes
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    monkeypatch.setattr(routes, "_record_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_archive_order_version", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_ensure_order_pdf", lambda row: (b"synthetic", row))
    response = authenticated.post(f"/api/v1/orders/{source['_id']}/finalize", json={})
    final_id = response.json["data"]["_id"]
    reverse_published_for_cancellation(store, actor)
    snapshot = deepcopy(store._data)
    update = store.update_one
    def interrupted(collection, query, changes, **kwargs):
        if collection == "incentive_allocations" and changes.get("status") == "CANCELLED":
            raise RuntimeError("synthetic cancellation interrupted")
        return update(collection, query, changes, **kwargs)
    monkeypatch.setattr(store, "update_one", interrupted)
    with pytest.raises(RuntimeError, match="synthetic cancellation"):
        authenticated.delete(f"/api/v1/orders/{final_id}", json={"reason": "synthetic"})
    assert store._data == snapshot


def test_legacy_oc_only_references_activate_without_recalculation(app, authenticated):
    store = app.extensions["store"]
    store.insert_one("orders", {"_id": "lc-oc-alias", "customer_id": "company-moneda-demo", "order_amount": 100})
    parent = store.insert_one("incentives", {"oc_id": "lc-oc-alias", "status": "PENDING PAYMENT", "gross_incentive_amount": 3})
    payment = store.insert_one("payments", {"oc_id": "lc-oc-alias", "status": "CONFIRMED", "amount": 10, "confirmed_at": utcnow()})
    response = authenticated.post(f"/api/v1/incentives/{parent['_id']}/confirm-payment", json={"payment_id": payment["_id"]})
    assert response.status_code == 200, response.json
    assert response.json["data"]["status"] == "ACTIVE"
    assert response.json["data"]["gross_incentive_amount"] == 3


def test_working_order_conflict_is_a_backend_409(app, authenticated, monkeypatch):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    update = store.update_one
    def conflict(collection, query, changes, **kwargs):
        if collection == "orders" and changes.get("notes") == "synthetic conflict":
            return None
        return update(collection, query, changes, **kwargs)
    monkeypatch.setattr(store, "update_one", conflict)
    response = authenticated.patch(f"/api/v1/orders/{source['_id']}", json={"notes": "synthetic conflict"})
    assert response.status_code == 409, response.json
    assert response.json["error"] == "ORDER_REVISION_CONFLICT"
