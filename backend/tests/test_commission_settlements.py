"""Step 5 isolated financial workflow tests; no provider or persistent database."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal

import pytest

from app.finance.publication import PublicationError, publish_final
from app.finance.settlements import approve, balances, finish as strict_finish, reverse, settlement, require_reversed, _signer, _authorization_facts
from app.finance.ledger import reconcile_ledger
from app.repositories.store import MemoryStore, utcnow
from test_commission_lifecycle import seed, prepare, receipt


@pytest.fixture
def ready():
    store = MemoryStore()
    actor, source = seed(store)
    payment = receipt(store, status="CONFIRMED", amount=10)
    store.update_one("payments", {"_id": payment["_id"]}, {"confirmed_at": utcnow() - timedelta(days=31)})
    publish_final(store, source["_id"], actor, prepare)
    return store, actor


def row(store, category="EMPLOYEE_COMMISSION"):
    return next(r for r in balances(store)["entries"] if r["recipient_category"] == category)


def signed(store, actor, action, body, key=None):
    try:
        body["authorization_token"] = _signer().dumps(_authorization_facts(store, actor, action, body, key))
    except PublicationError:
        body["authorization_token"] = "unauthorized-fixture"
    return body


def finish(store, actor, key, payload, *, cancel=False):
    if "authorization_token" not in payload:
        signed(store, actor, "cancel" if cancel else "payment", payload, key)
    return strict_finish(store, actor, key, payload, cancel=cancel)


def approval(store, value="2.00", category="EMPLOYEE_COMMISSION", key="approval-one"):
    report = balances(store)
    entry = next(r for r in report["entries"] if r["recipient_category"] == category)
    return signed(store, store.find_one("users", {"_id": "lifecycle-superadmin"}) or store.find_one("users", {"_id": "user-demo-admin"}), "approval", {"idempotency_key": key, "accrual_entry_ids": [entry["accrual_entry_id"]],
        "recipient_id": entry["recipient_id"], "recipient_category": category, "currency": entry["currency"],
        "amount_decimal": value, "balance_token": report["balance_token"]})


def payment(store, record, key="payment-one", reference="TEST-PAY-1"):
    return signed(store, store.find_one("users", {"_id": "lifecycle-superadmin"}) or store.find_one("users", {"_id": "user-demo-admin"}), "payment", {"idempotency_key": key, "state_token": settlement(store, record["_id"])["state_token"],
            "payment_reference": reference, "payment_method": "manual bank confirmation", "payment_date": utcnow().isoformat()}, record["_id"])


def reversal(store, value="3.00", category="EMPLOYEE_COMMISSION", key="reversal-one"):
    entry = row(store, category)
    return {"idempotency_key": key, "accrual_entry_id": entry["accrual_entry_id"], "amount_decimal": value,
            "balance_token": balances(store)["balance_token"], "reason": "Verified cancellation/refund correction"}


def test_partial_confirmed_receipt_due_and_customer_separation(ready):
    store, actor = ready
    assert row(store)["available_decimal"] == "3.00"
    assert row(store, "MANAGER_COMMISSION")["available_decimal"] == "1.00"
    customer = row(store, "CUSTOMER_INCENTIVE")
    assert customer["accrued_decimal"] == "4.00" and Decimal(customer["available_decimal"]) == 0
    assert "CUSTOMER_BENEFICIARY_UNVERIFIED" in customer["reasons"]
    with pytest.raises(PublicationError, match="CUSTOMER_BENEFICIARY"):
        approve(store, actor, approval(store, "1", "CUSTOMER_INCENTIVE"))


@pytest.mark.parametrize("change,reason", [
    ("unconfirmed", "VERIFIED_RECEIPT_EVIDENCE_MISSING"), ("missing", "VERIFIED_RECEIPT_EVIDENCE_MISSING"),
    ("cancelled", "CANCELLED_SOURCE"), ("not_due", "NOT_DUE"), ("recipient", "RECIPIENT_UNAVAILABLE"),
    ("legacy_paid", "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY"), ("association", "VERIFIED_RECEIPT_EVIDENCE_MISSING")])
def test_ineligible_sources_cannot_approve(ready, change, reason):
    store, actor = ready
    parent = store.list("incentives")[0][0]
    if change == "unconfirmed": store.update_one("payments", {"_id": "lc-payment-one"}, {"status": "AWAITING"})
    if change == "missing": store.delete_one("payments", {"_id": "lc-payment-one"})
    if change == "cancelled": store.update_one("orders", {"_id": "lc-source"}, {"status": "Cancelled"})
    if change == "recipient": store.update_one("users", {"_id": "lc-employee"}, {"active": False})
    if change == "legacy_paid": store.update_one("incentives", {"_id": parent["_id"]}, {"paid_amount": 1})
    if change == "association": store.update_one("payments", {"_id": "lc-payment-one"}, {"customer_id": "other"})
    if change == "not_due":
        now = utcnow()
        store.update_one("payments", {"_id": "lc-payment-one"}, {"confirmed_at": now})
        store.update_one("incentives", {"_id": parent["_id"]}, {"payment_confirmation_date": now, "incentive_due_date": now + timedelta(days=30)})
    assert reason in row(store)["reasons"]
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): approve(store, actor, approval(store))
    assert store._data == before


def test_partial_pending_then_settled_and_idempotent(ready):
    store, actor = ready
    original = deepcopy(store.list("commission_ledger")[0])
    body = approval(store)
    record = approve(store, actor, body)
    assert approve(store, actor, body) == record
    entry = row(store)
    assert entry["pending_decimal"] == "2.00" and entry["available_decimal"] == "1.00"
    assert entry["state"] == "PENDING_SETTLEMENT"
    body = payment(store, record)
    paid = finish(store, actor, record["_id"], body)
    assert paid["status"] == "SETTLED" and finish(store, actor, record["_id"], body) == paid
    entry = row(store)
    assert Decimal(entry["pending_decimal"]) == 0 and entry["settled_decimal"] == "2.00"
    assert entry["available_decimal"] == "1.00" and entry["state"] == "PARTIALLY_SETTLED"
    assert not balances(store)["discrepancies"]
    assert all(store.find_one("commission_ledger", {"_id": r["_id"]}) == r for r in original)
    assert reconcile_ledger(store)["complete"]


@pytest.mark.parametrize("value", ["0", "-1", "4", "0.001", "NaN", 2, True])
def test_invalid_or_excessive_amount_rollback(ready, value):
    store, actor = ready
    body = approval(store, value)
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): approve(store, actor, body)
    assert store._data == before


@pytest.mark.parametrize("field,value", [("currency", "USD"), ("recipient_id", "lc-manager"), ("recipient_category", "MANAGER_COMMISSION"), ("paid_amount", "10"), ("balance_token", "stale")])
def test_crafted_and_stale_requests(ready, field, value):
    store, actor = ready
    body = approval(store)
    body[field] = value
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): approve(store, actor, body)
    assert store._data == before


@pytest.mark.parametrize("role", ["admin", "user", "manager_sales_admin"])
def test_existing_role_boundary_denies_admin_and_employee(ready, role):
    store, _ = ready
    actor = store.insert_one("users", {"_id": "unauthorized", "role_id": role, "active": True})
    before = deepcopy(store._data)
    with pytest.raises(PublicationError) as exc: approve(store, actor, approval(store))
    assert exc.value.status == 403 and store._data == before


def test_self_approval_and_stale_authority(ready):
    store, actor = ready
    employee = store.update_one("users", {"_id": "lc-employee"}, {"role_id": "superadmin"})
    with pytest.raises(PublicationError, match="own"): approve(store, employee, approval(store))
    store.update_one("users", {"_id": actor["_id"]}, {"role_id": "admin"})
    with pytest.raises(PublicationError): approve(store, actor, approval(store))


def test_concurrent_approval_cannot_double_spend(ready):
    store, actor = ready
    one = approval(store, "3.00")
    two = {**one, "idempotency_key": "approval-two"}
    def run(body):
        try: return approve(store, actor, body)["status"]
        except PublicationError: return "REJECTED"
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(run, [one, two]))
    assert sorted(result) == ["PENDING_SETTLEMENT", "REJECTED"]
    assert row(store)["pending_decimal"] == "3.00"


def test_payment_rechecks_eligibility_and_payload(ready):
    store, actor = ready
    record = approve(store, actor, approval(store))
    body = payment(store, record)
    with pytest.raises(PublicationError): finish(store, actor, record["_id"], {**body, "amount_decimal": "500"})
    store.update_one("payments", {"_id": "lc-payment-one"}, {"status": "VOIDED"})
    body["state_token"] = settlement(store, record["_id"])["state_token"]
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): finish(store, actor, record["_id"], body)
    assert store._data == before


def test_cancel_pending_releases_without_cash_payment(ready):
    store, actor = ready
    record = approve(store, actor, approval(store))
    body = {"idempotency_key": "cancel-one", "state_token": settlement(store, record["_id"])["state_token"], "reason": "Not paid"}
    done = finish(store, actor, record["_id"], body, cancel=True)
    assert done["status"] == "CANCELLED" and finish(store, actor, record["_id"], body, cancel=True) == done
    assert row(store)["available_decimal"] == "3.00" and Decimal(row(store)["settled_decimal"]) == 0


@pytest.mark.parametrize("paid,reverse_value,recovery,available", [("0", "1.00", "0", "2.00"), ("2.00", "2.00", "1.00", "0"), ("3.00", "3.00", "3.00", "0")])
def test_linked_reversal_and_explicit_recovery(ready, paid, reverse_value, recovery, available):
    store, actor = ready
    if Decimal(paid):
        record = approve(store, actor, approval(store, paid))
        finish(store, actor, record["_id"], payment(store, record))
    body = reversal(store, reverse_value)
    result = reverse(store, actor, body)
    assert reverse(store, actor, body) == result
    projected = row(store)
    assert Decimal(projected["recovery_decimal"]) == Decimal(recovery)
    assert Decimal(projected["available_decimal"]) == Decimal(available)
    assert projected["reversed_decimal"] == reverse_value
    assert not balances(store)["discrepancies"]
    assert Decimal(row(store, "MANAGER_COMMISSION")["available_decimal"]) == 1


def test_reversal_limits_and_pending_conflict(ready):
    store, actor = ready
    with pytest.raises(PublicationError, match="exceeds"): reverse(store, actor, reversal(store, "4"))
    approve(store, actor, approval(store))
    with pytest.raises(PublicationError, match="pending"): reverse(store, actor, reversal(store))
    reverse(store, actor, reversal(store, "1.00"))
    with pytest.raises(PublicationError): reverse(store, actor, reversal(store, "3.00", key="another"))


def test_source_cancellation_requires_all_recipient_reversals(ready):
    store, actor = ready
    parent = store.list("incentives")[0][0]
    with pytest.raises(PublicationError): require_reversed(store, [parent])
    for category, value in [("EMPLOYEE_COMMISSION", "3.00"), ("MANAGER_COMMISSION", "1.00"), ("CUSTOMER_INCENTIVE", "4.00")]:
        reverse(store, actor, reversal(store, value, category, key=category))
    require_reversed(store, [parent])
    assert store.count("commission_reversals") == 3


@pytest.mark.parametrize("operation", ["approval", "payment", "reversal"])
def test_mid_transaction_failure_rolls_back_all_financial_facts(ready, monkeypatch, operation):
    store, actor = ready
    if operation == "payment": record = approve(store, actor, approval(store))
    body = approval(store) if operation == "approval" else payment(store, record) if operation == "payment" else reversal(store)
    original = store.insert_one
    def interrupted(collection, values):
        if collection == "commission_ledger": raise RuntimeError("synthetic movement failure")
        return original(collection, values)
    monkeypatch.setattr(store, "insert_one", interrupted)
    before = deepcopy(store._data)
    with pytest.raises(RuntimeError):
        if operation == "approval": approve(store, actor, body)
        elif operation == "payment": finish(store, actor, record["_id"], body)
        else: reverse(store, actor, body)
    assert store._data == before


@pytest.mark.parametrize("corruption", ["missing", "amount", "recipient", "orphan"])
def test_corrupt_movement_graph_blocks_spending(ready, corruption):
    store, actor = ready
    approve(store, actor, approval(store))
    move = store.list("commission_ledger", {"entry_type": "RESERVATION"})[0][0]
    if corruption == "missing": store.delete_one("commission_ledger", {"_id": move["_id"]})
    if corruption == "amount": store.update_one("commission_ledger", {"_id": move["_id"]}, {"amount_decimal": "-0.01"})
    if corruption == "recipient": store.update_one("commission_ledger", {"_id": move["_id"]}, {"recipient_id": "other"})
    if corruption == "orphan": store.delete_one("commission_settlements", {})
    assert balances(store)["discrepancies"]
    assert all(Decimal(r["available_decimal"]) == 0 for r in balances(store)["entries"])
    assert all(r["state"] != "ELIGIBLE_FOR_SETTLEMENT" for r in balances(store)["entries"])


def test_read_only_projection(ready, monkeypatch):
    store, _ = ready
    before = deepcopy(store._data)
    def forbidden(*args, **kwargs): raise AssertionError("Read must not write")
    for method in ("insert_one", "update_one", "delete_one", "next_counter"):
        monkeypatch.setattr(store, method, forbidden)
    balances(store)
    reconcile_ledger(store)
    assert store._data == before


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_api_workflow_and_legacy_bypass_blocked(app, authenticated, prefix):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    received = receipt(store, status="CONFIRMED")
    store.update_one("payments", {"_id": received["_id"]}, {"confirmed_at": utcnow() - timedelta(days=31)})
    publish_final(store, source["_id"], actor, prepare)
    parent = store.list("incentives")[0][0]
    before = deepcopy(store._data)
    assert authenticated.post(f"{prefix}/incentives/{parent['_id']}/pay", json={"paid_amount": 1000}).status_code == 409
    assert authenticated.post(f"{prefix}/credit-notes", json={"order_id": parent["order_id"], "amount": 10, "credit_note_date": utcnow().isoformat()}).status_code == 409
    assert store._data == before
    report = authenticated.get(prefix + "/commission-settlements/balances")
    assert report.status_code == 200
    body = approval(store)
    body.pop("authorization_token")
    issued = authenticated.post(prefix + "/commission-settlements/authorize-action", json={"action": "approval", "request": body})
    assert issued.status_code == 200, issued.json
    body["authorization_token"] = issued.json["data"]["authorization_token"]
    response = authenticated.post(prefix + "/commission-settlements/approve", json=body)
    assert response.status_code == 200
    record = response.json["data"]
    assert authenticated.get(f"{prefix}/commission-settlements/{record['_id']}").status_code == 200
    body = payment(store, record)
    body.pop("authorization_token")
    issued = authenticated.post(prefix + "/commission-settlements/authorize-action", json={"action": "payment", "settlement_id": record["_id"], "request": body})
    assert issued.status_code == 200, issued.json
    body["authorization_token"] = issued.json["data"]["authorization_token"]
    assert authenticated.post(f"{prefix}/commission-settlements/{record['_id']}/record-payment", json=body).json["data"]["status"] == "SETTLED"
    assert authenticated.post(f"{prefix}/commission-settlements/{record['_id']}/record-payment", json=body).status_code == 200
    assert authenticated.post(prefix + "/commission-reversals", json=reversal(store)).status_code == 200
    assert Decimal(row(store)["recovery_decimal"]) == 2
    assert row(store)["state"] == "REVERSED"


@pytest.mark.parametrize("path", ["commission-settlements/approve", "commission-settlements/fake/record-payment", "commission-settlements/fake/cancel", "commission-reversals"])
def test_unauthenticated_api_requests(client, path):
    assert client.post("/api/v1/" + path, json={}).status_code == 401


@pytest.mark.parametrize("role", ["admin", "user"])
def test_authenticated_non_superadmin_api_denied(app, authenticated, role):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    received = receipt(store, status="CONFIRMED")
    store.update_one("payments", {"_id": received["_id"]}, {"confirmed_at": utcnow() - timedelta(days=31)})
    publish_final(store, source["_id"], actor, prepare)
    body = approval(store)
    store.update_one("users", {"_id": actor["_id"]}, {"role_id": role})
    before = deepcopy(store._data)
    assert authenticated.post("/api/v1/commission-settlements/approve", json=body).status_code == 403
    assert authenticated.get("/api/v1/commission-settlements/balances").status_code == 403
    # Existing authentication middleware refreshes session/user activity only.
    for collection in ("commission_ledger", "commission_settlements", "commission_reversals", "commission_payment_references", "incentives", "incentive_allocations", "orders", "order_confirmations", "audit_logs"):
        assert store._data.get(collection) == before.get(collection)


def test_duplicate_payment_reference_and_concurrent_recording(ready):
    store, actor = ready
    record = approve(store, actor, approval(store, "1"))
    body = payment(store, record)
    def run(_): return finish(store, actor, record["_id"], body)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert results[0] == results[1]
    assert store.count("commission_ledger", {"entry_type": "SETTLEMENT_DEBIT"}) == 1
    other = approve(store, actor, approval(store, "1", key="approval-two"))
    before = deepcopy(store._data)
    with pytest.raises(PublicationError, match="reference"):
        finish(store, actor, other["_id"], payment(store, other, key="payment-two", reference="test-pay-1"))
    assert store._data == before


def test_idempotency_collision_and_new_request_after_full_settlement(ready):
    store, actor = ready
    original = approval(store, "3")
    record = approve(store, actor, original)
    with pytest.raises(PublicationError, match="different request"):
        approve(store, actor, {**original, "amount_decimal": "1"})
    finish(store, actor, record["_id"], payment(store, record))
    assert row(store)["state"] == "SETTLED"
    with pytest.raises(PublicationError): approve(store, actor, approval(store, "1", key="approval-two"))


def test_cancel_receipt_after_full_linked_reversals(app, authenticated):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    received = receipt(store, status="CONFIRMED")
    store.update_one("payments", {"_id": received["_id"]}, {"confirmed_at": utcnow() - timedelta(days=31)})
    publish_final(store, source["_id"], actor, prepare)
    before = deepcopy(store._data)
    assert authenticated.post("/api/v1/payments/lc-payment-one/void", json={"reason": "refund"}).status_code == 409
    assert store._data == before
    for category, value in [("EMPLOYEE_COMMISSION", "3.00"), ("MANAGER_COMMISSION", "1.00"), ("CUSTOMER_INCENTIVE", "4.00")]:
        reverse(store, actor, reversal(store, value, category, key=category))
    assert authenticated.post("/api/v1/payments/lc-payment-one/void", json={"reason": "refund"}).status_code == 200
    assert store.count("commission_ledger", {"entry_type": "ACCRUAL"}) == 3


def test_concurrent_reversal_and_approval(ready):
    store, actor = ready
    approval_body, reversal_body = approval(store, "3"), reversal(store)
    def run(kind):
        try:
            return approve(store, actor, approval_body) if kind == "approve" else reverse(store, actor, reversal_body)
        except PublicationError: return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, ["approve", "reverse"]))
    assert sum(r is not None for r in results) == 1
    assert not balances(store)["discrepancies"]


def test_exact_decimal_and_currency_isolation(ready):
    store, actor = ready
    record = approve(store, actor, approval(store, "0.01"))
    finish(store, actor, record["_id"], payment(store, record))
    assert row(store)["available_decimal"] == "2.99"
    # Unverified USD history is visible in its own bucket and never spendable.
    source = store.find_one("commission_ledger", {"entry_type": "ACCRUAL", "recipient_category": "EMPLOYEE_COMMISSION"})
    store.insert_one("commission_ledger", {**source, "_id": "unverified-usd", "source_operation_id": "unverified", "currency": "USD", "amount_decimal": "7.00"})
    accounts = [r for r in balances(store)["balances"] if r["recipient_id"] == "lc-employee"]
    assert {r["currency"]: Decimal(r["accrued_decimal"]) for r in accounts} == {"EUR": Decimal("3"), "USD": Decimal("7")}
    usd = next(r for r in accounts if r["currency"] == "USD")
    assert Decimal(usd["available_decimal"]) == 0


def test_direct_cancellation_service_cannot_hide_liability(ready):
    from app.finance.service import cancel_unpaid_incentives_for_order
    store, _ = ready
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): cancel_unpaid_incentives_for_order(store, "lc-source")
    assert store._data == before


@pytest.mark.parametrize("date", ["invalid", "2099-01-01T00:00:00Z", None])
def test_payment_date_validation_keeps_reservation(ready, date):
    store, actor = ready
    record = approve(store, actor, approval(store))
    before = deepcopy(store._data)
    body = {**payment(store, record), "payment_date": date}
    with pytest.raises(PublicationError): finish(store, actor, record["_id"], body)
    assert store._data == before


def test_payment_authority_rechecked_and_self_recording_blocked(ready):
    store, actor = ready
    record = approve(store, actor, approval(store))
    body = payment(store, record)
    employee = store.update_one("users", {"_id": "lc-employee"}, {"role_id": "superadmin"})
    with pytest.raises(PublicationError, match="own"): finish(store, employee, record["_id"], body)
    store.update_one("users", {"_id": actor["_id"]}, {"role_id": "admin"})
    with pytest.raises(PublicationError) as exc: finish(store, actor, record["_id"], body)
    assert exc.value.status == 403


def test_missing_source_and_audit_evidence_block_spending(ready):
    store, actor = ready
    record = approve(store, actor, approval(store))
    movement = store.list("commission_ledger", {"entry_type": "RESERVATION"})[0][0]
    store.delete_one("audit_logs", {"_id": movement["audit_log_id"]})
    assert balances(store)["discrepancies"][0]["code"] == "FINANCIAL_AUDIT_MISSING"
    with pytest.raises(PublicationError): finish(store, actor, record["_id"], payment(store, record))


def test_reversal_idempotency_conflict_and_recovery_not_available(ready):
    store, actor = ready
    record = approve(store, actor, approval(store, "3"))
    finish(store, actor, record["_id"], payment(store, record))
    body = reversal(store, "2")
    reverse(store, actor, body)
    with pytest.raises(PublicationError): reverse(store, actor, {**body, "amount_decimal": "1"})
    assert Decimal(row(store)["effective_settled_decimal"]) == 1
    assert Decimal(row(store)["recovery_decimal"]) == 2
    assert Decimal(row(store)["available_decimal"]) == 0
    with pytest.raises(PublicationError): approve(store, actor, approval(store, "1", key="again"))


def test_positive_receipt_must_not_have_conflicting_amount_mirrors(ready):
    store, actor = ready
    store.update_one("payments", {"_id": "lc-payment-one"}, {"amount": 0, "payment_amount": 10})
    with pytest.raises(PublicationError): approve(store, actor, approval(store))


def test_missing_accrual_prevents_archive_even_after_remaining_reversals(ready):
    store, actor = ready
    for category, value in [("EMPLOYEE_COMMISSION", "3.00"), ("MANAGER_COMMISSION", "1.00"), ("CUSTOMER_INCENTIVE", "4.00")]:
        reverse(store, actor, reversal(store, value, category, key=category))
    parent = store.list("incentives")[0][0]
    store.delete_one("commission_ledger", {"entry_type": "ACCRUAL", "recipient_category": "CUSTOMER_INCENTIVE"})
    with pytest.raises(PublicationError): require_reversed(store, [parent])


@pytest.mark.parametrize("category,value", [("EMPLOYEE_COMMISSION", "3.00"), ("MANAGER_COMMISSION", "1.00")])
def test_full_settlement_of_each_supported_category(ready, category, value):
    store, actor = ready
    record = approve(store, actor, approval(store, value, category))
    finish(store, actor, record["_id"], payment(store, record))
    assert row(store, category)["state"] == "SETTLED"
    assert Decimal(row(store, category)["available_decimal"]) == 0
    assert not balances(store)["discrepancies"]


@pytest.mark.parametrize("legacy", ["allocation_paid", "adjustment", "credit_note"])
def test_legacy_recipient_financial_activity_cannot_be_paid_again(ready, legacy):
    store, actor = ready
    parent = store.list("incentives")[0][0]
    if legacy == "allocation_paid":
        allocation = store.list("incentive_allocations")[0][0]
        store.update_one("incentive_allocations", {"_id": allocation["_id"]}, {"paid_amount": 1})
    elif legacy == "adjustment": store.insert_one("incentive_adjustments", {"incentive_id": parent["_id"], "deduction_amount": 1})
    else: store.insert_one("credit_notes", {"order_id": parent["order_id"], "status": "APPROVED", "amount": 1})
    assert "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY" in row(store)["reasons"]
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): approve(store, actor, approval(store))
    assert store._data == before
