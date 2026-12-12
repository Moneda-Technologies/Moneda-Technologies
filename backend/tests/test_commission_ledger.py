"""Recipient accrual ledger, read-only reconciliation and legacy compatibility."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal

import pytest

from app.finance.ledger import COLLECTION, append_accruals, expected_entries, reconcile_ledger
from app.finance.publication import PublicationError, atomic, confirm_receipt, publish_final
from app.repositories.store import MemoryStore
from test_commission_lifecycle import seed, prepare, receipt


@pytest.fixture
def ledger():
    store = MemoryStore()
    actor, source = seed(store)
    outcome = publish_final(store, source["_id"], actor, prepare)
    parent = store.find_one("incentives", {"order_id": outcome["final"]["_id"]})
    return store, actor, source, parent


def codes(report):
    return {issue["code"] for issue in report["discrepancies"]}


def test_employee_manager_customer_entries_separate_and_traceable(ledger):
    store, actor, source, parent = ledger
    report = reconcile_ledger(store)
    assert report["complete"], report["discrepancies"]
    entries = {row["recipient_category"]: row for row in report["entries"]}
    assert set(entries) == {"EMPLOYEE_COMMISSION", "MANAGER_COMMISSION", "CUSTOMER_INCENTIVE"}
    assert entries["EMPLOYEE_COMMISSION"]["recipient_id"] == "lc-employee"
    assert entries["MANAGER_COMMISSION"]["recipient_id"] == "lc-manager"
    assert entries["CUSTOMER_INCENTIVE"]["recipient_id"].startswith("customer-bearer:")
    assert entries["CUSTOMER_INCENTIVE"]["customer_bearer_identity"]["customer_id"] == "lc-customer"
    assert entries["EMPLOYEE_COMMISSION"]["amount_decimal"] == "3.00"
    assert entries["MANAGER_COMMISSION"]["amount_decimal"] == "1.00"
    assert entries["CUSTOMER_INCENTIVE"]["amount_decimal"] == "4.00"
    assert parent["gross_incentive_amount_decimal"] == "4.00"  # Customer never added.
    assert {row["source_order_id"] for row in entries.values()} == {source["_id"]}
    assert {row["source_incentive_id"] for row in entries.values()} == {parent["_id"]}
    assert {row["source_oc_id"] for row in entries.values()} == {parent["final_oc_id"]}
    for row in entries.values():
        assert row["created_at"] and row["created_by_user_id"] == actor["_id"]
        assert row["entry_type"] == "ACCRUAL" and row["currency"] == "EUR"
        assert row["calculation_snapshot_reference"]["document_id"] == parent["_id"]
        assert row["source_operation_id"] == parent["commission_publication_id"]
        assert row["source_allocation_key"] and row["calculation_base_decimal"] == "100"
    assert entries["CUSTOMER_INCENTIVE"]["source_product_line_id"] is None
    assert entries["EMPLOYEE_COMMISSION"]["source_product_line_id"] == "lc-line"


def test_multiple_product_line_entries_reconcile_exactly():
    store = MemoryStore()
    actor, source = seed(store)
    lines = [{"item_id": f"line-{i}", "category_id": "blankets", "master_final_total": ".10", "line_total": ".10"} for i in range(2)]
    store.update_one("orders", {"_id": source["_id"]}, {"lines": lines, "order_amount": ".20", "eur_totals": {"grand_total": ".20"}})
    publish_final(store, source["_id"], actor, prepare)
    report = reconcile_ledger(store)
    assert report["complete"], report["discrepancies"]
    assert len(report["entries"]) == 5
    balances = {row["recipient_category"]: row["recorded_accrual_decimal"] for row in report["balances"]}
    assert balances == {"EMPLOYEE_COMMISSION": "0.01", "MANAGER_COMMISSION": "0.00", "CUSTOMER_INCENTIVE": "0.01"}
    assert {row["source_product_line_id"] for row in report["entries"] if row["recipient_category"] != "CUSTOMER_INCENTIVE"} == {"line-0", "line-1"}


def test_exact_large_decimal_preserved_not_recovered_from_numeric_mirror():
    store = MemoryStore()
    actor, source = seed(store)
    value = "99999999999999999999.99"
    store.update_one("users", {"_id": "lc-employee"}, {"incentive_rates": {"blankets": 100}})
    store.update_one("orders", {"_id": source["_id"]}, {"lines": [{"item_id": "big", "category_id": "blankets", "line_total": value, "master_final_total": value}],
        "order_amount": value, "eur_totals": {"grand_total": value}})
    publish_final(store, source["_id"], actor, prepare)
    report = reconcile_ledger(store)
    assert report["complete"], report["discrepancies"]
    entry = next(row for row in report["entries"] if row["recipient_category"] == "EMPLOYEE_COMMISSION")
    assert entry["amount_decimal"] == value and entry["calculation_base_decimal"] == value
    assert all(isinstance(row["amount_decimal"], str) for row in report["entries"])


def test_duplicate_and_concurrent_publication_does_not_duplicate_movements(ledger):
    store, actor, source, parent = ledger
    original = deepcopy(store.list(COLLECTION, {}, limit=100)[0])
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda _: publish_final(store, source["_id"], actor, prepare), range(16)))
    assert store.count(COLLECTION) == 3
    assert store.list(COLLECTION, {}, limit=100)[0] == original
    assert reconcile_ledger(store)["complete"]


def test_internal_append_is_insert_only_and_idempotent(ledger, monkeypatch):
    store, actor, source, parent = ledger
    snapshot = deepcopy(store._data)
    for name in ("insert_one", "update_one", "upsert_one", "delete_one"):
        monkeypatch.setattr(store, name, lambda *a, **k: pytest.fail("An idempotent ledger retry wrote data"))
    assert atomic(store, lambda tx: append_accruals(tx, parent, actor)) == []
    assert store._data == snapshot
    with pytest.raises(PublicationError): append_accruals(store, parent, actor)


def test_ledger_write_failure_aborts_entire_step3_publication(monkeypatch):
    store = MemoryStore()
    actor, source = seed(store)
    snapshot, counters = deepcopy(store._data), deepcopy(store._counters)
    insert = store.insert_one
    seen = 0
    def interrupted(collection, values):
        nonlocal seen
        if collection == COLLECTION:
            seen += 1
            if seen == 2: raise RuntimeError("synthetic ledger interruption")
        return insert(collection, values)
    monkeypatch.setattr(store, "insert_one", interrupted)
    with pytest.raises(RuntimeError, match="ledger interruption"): publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot and store._counters == counters
    monkeypatch.setattr(store, "insert_one", insert)
    publish_final(store, source["_id"], actor, prepare)
    assert store.count(COLLECTION) == 3 and reconcile_ledger(store)["complete"]


def test_missing_entry_detected_and_retry_never_backfills_history(ledger):
    store, actor, source, parent = ledger
    entry = store.list(COLLECTION, {}, limit=1)[0][0]
    store.delete_one(COLLECTION, {"_id": entry["_id"]})
    snapshot = deepcopy(store._data)
    report = reconcile_ledger(store)
    assert {"MISSING_LEDGER_ENTRY", "RECIPIENT_BALANCE_MISMATCH"} <= codes(report)
    with pytest.raises(PublicationError, match="Ledger publication"):
        publish_final(store, source["_id"], actor, prepare)
    with pytest.raises(PublicationError, match="Ledger publication"):
        atomic(store, lambda tx: append_accruals(tx, parent, actor))
    assert store._data == snapshot


@pytest.mark.parametrize("changes,expected_code", [
    ({"amount_decimal": "99.00"}, "AMOUNT_MISMATCH"),
    ({"currency": "USD"}, "CURRENCY_MISMATCH"),
    ({"recipient_id": "foreign"}, "RECIPIENT_REFERENCE_MISMATCH"),
    ({"recipient_id": {"invalid": "identity"}}, "RECIPIENT_REFERENCE_MISMATCH"),
    ({"source_entry_key": []}, "MISSING_IDEMPOTENCY_REFERENCE"),
    ({"source_incentive_id": {}}, "MISSING_SOURCE_REFERENCE"),
    ({"source_order_id": "missing"}, "SNAPSHOT_REFERENCE_MISMATCH"),
    ({"amount_decimal": 3.0}, "INVALID_LEDGER_AMOUNT_OR_CURRENCY"),
    ({"amount_decimal": "NaN"}, "INVALID_LEDGER_AMOUNT_OR_CURRENCY"),
    ({"amount_decimal": "0.001"}, "INVALID_LEDGER_AMOUNT_OR_CURRENCY"),
    ({"currency": "XXX"}, "INVALID_LEDGER_AMOUNT_OR_CURRENCY"),
    ({"currency": "eur"}, "INVALID_LEDGER_AMOUNT_OR_CURRENCY"),
    ({"audit": None}, "SNAPSHOT_REFERENCE_MISMATCH"),
    ({"entry_type": "SETTLEMENT"}, "UNSUPPORTED_LEDGER_ENTRY"),
])
def test_reconciliation_identifies_mismatch_without_repair(ledger, changes, expected_code):
    store, actor, source, parent = ledger
    entry = store.list(COLLECTION, {}, limit=1)[0][0]
    store.update_one(COLLECTION, {"_id": entry["_id"]}, changes)
    snapshot = deepcopy(store._data)
    report = reconcile_ledger(store)
    assert expected_code in codes(report)
    assert not report["complete"] and store._data == snapshot


def test_duplicate_recorded_movements_reported_never_silently_deduplicated(ledger):
    store, actor, source, parent = ledger
    original = next(row for row in store.list(COLLECTION, {}, limit=100)[0] if row["recipient_category"] == "EMPLOYEE_COMMISSION")
    store.insert_one(COLLECTION, {**original, "_id": "invalid-duplicate"})
    report = reconcile_ledger(store)
    assert {"DUPLICATE_LEDGER_ENTRY", "RECIPIENT_BALANCE_MISMATCH"} <= codes(report)
    balance = next(row for row in report["balances"] if row["recipient_id"] == "lc-employee")
    assert balance["recorded_accrual_decimal"] == "6.00" and balance["reconciliation_status"] == "REVIEW_REQUIRED"


def test_currency_balances_never_combined_or_converted(ledger):
    store, actor, source, parent = ledger
    employee = next(row for row in store.list(COLLECTION, {}, limit=100)[0] if row["recipient_category"] == "EMPLOYEE_COMMISSION")
    for currency in ("USD", "INR"):
        store.insert_one(COLLECTION, {**employee, "_id": f"foreign-{currency}", "currency": currency, "source_entry_key": f"foreign-{currency}"})
    report = reconcile_ledger(store)
    balances = [row for row in report["balances"] if row["recipient_id"] == "lc-employee"]
    assert {row["currency"] for row in balances} == {"EUR", "USD", "INR"}
    assert all(row["recorded_accrual_decimal"] == "3.00" for row in balances)
    assert not report["complete"]  # Foreign movements are not approved EUR snapshots.


@pytest.mark.parametrize("collection,code", [("orders", "MISSING_SOURCE_REFERENCE"), ("order_confirmations", "MISSING_SOURCE_REFERENCE"), ("incentives", "ORPHANED_LEDGER_ENTRY")])
def test_orphan_and_missing_source_references(ledger, collection, code):
    store, actor, source, parent = ledger
    key = {"orders": source["_id"], "order_confirmations": parent["final_oc_id"], "incentives": parent["_id"]}[collection]
    store.delete_one(collection, {"_id": key})
    snapshot = deepcopy(store._data)
    assert code in codes(reconcile_ledger(store))
    assert store._data == snapshot


@pytest.mark.parametrize("change,code", [({"incentive_amount_decimal": "99.00"}, "ALLOCATION_AMOUNT_MISMATCH"), ({"incentive_currency_snapshot": "USD"}, "ALLOCATION_CURRENCY_MISMATCH"), ({"source_order_id": "foreign"}, "ALLOCATION_SOURCE_MISMATCH")])
def test_allocation_mismatches_in_read_only_reconciliation(ledger, change, code):
    store, actor, source, parent = ledger
    allocation = store.list("incentive_allocations", {}, limit=1)[0][0]
    store.update_one("incentive_allocations", {"_id": allocation["_id"]}, change)
    assert code in codes(reconcile_ledger(store))


@pytest.mark.parametrize("amount", [12.340000000000002, 12, "12.34"])
def test_historical_numeric_or_unversioned_string_is_not_claimed_exact(amount):
    store = MemoryStore()
    store.insert_one("orders", {"_id": "legacy-order"})
    parent = store.insert_one("incentives", {"_id": "legacy-parent", "oc_id": "legacy-order", "gross_incentive_amount": amount,
        "paid_amount": 5, "incentive_lines": [{"recipient_type": "USER", "recipient_user_id": "legacy-user", "incentive_amount": amount}]})
    store.insert_one("incentive_allocations", {"_id": "legacy-allocation", "incentive_id": parent["_id"], "recipient_user_id": "legacy-user", "amount": amount, "status": "ELIGIBLE"})
    snapshot = deepcopy(store._data)
    report = reconcile_ledger(store)
    assert {"LEGACY_LEDGER_NOT_PUBLISHED", "LEGACY_PRECISION_UNKNOWN", "FINANCIAL_ACTIVITY_NOT_REPRESENTED"} <= codes(report)
    assert report["historical_observations"][0]["observed_gross_amount"] == amount
    assert report["historical_allocation_observations"][0]["observed_status"] == "ELIGIBLE"
    assert report["entries"] == [] and report["balances"] == []
    assert store._data == snapshot


@pytest.mark.parametrize("lines", [None, "invalid", []])
def test_missing_optional_legacy_fields_remain_readable(lines):
    store = MemoryStore()
    store.insert_one("incentives", {"oc_id": "unknown", "incentive_lines": lines})
    snapshot = deepcopy(store._data)
    assert "LEGACY_PRECISION_UNKNOWN" in codes(reconcile_ledger(store))
    assert store._data == snapshot


def test_read_only_reconciliation_never_calls_a_writer_or_recalculates(ledger, monkeypatch):
    store, actor, source, parent = ledger
    snapshot, counters = deepcopy(store._data), deepcopy(store._counters)
    for name in ("insert_one", "update_one", "upsert_one", "delete_one", "next_counter", "ensure_counter_at_least"):
        monkeypatch.setattr(store, name, lambda *a, **k: pytest.fail("Reconciliation attempted a write"))
    monkeypatch.setattr("app.finance.service.build_internal_incentive_lines", lambda *a, **k: pytest.fail("Historical amounts recalculated"))
    first = reconcile_ledger(store)
    assert first["complete"] and reconcile_ledger(store) == first
    assert store._data == snapshot and store._counters == counters


def test_prior_step3_exact_snapshot_is_reported_missing_not_automatically_migrated(ledger):
    store, actor, source, parent = ledger
    for entry in store.list(COLLECTION, {}, limit=100)[0]: store.delete_one(COLLECTION, {"_id": entry["_id"]})
    for collection in ("incentives", "incentive_allocations", "orders", "order_confirmations"):
        for row in store.list(collection, {}, limit=100)[0]:
            store.update_one(collection, {"_id": row["_id"]}, {}, unset_fields=["commission_ledger_version"])
    snapshot = deepcopy(store._data)
    report = reconcile_ledger(store)
    assert {"LEGACY_LEDGER_NOT_PUBLISHED", "MISSING_LEDGER_ENTRY"} <= codes(report)
    assert not publish_final(store, source["_id"], actor, prepare)["created"]
    assert store.count(COLLECTION) == 0
    assert store.find_one("incentives", {"_id": parent["_id"]}) == next(row for row in snapshot["incentives"] if row["_id"] == parent["_id"])


def test_rate_changes_and_payment_activation_never_rewrite_accrual_entries(ledger):
    store, actor, source, parent = ledger
    original = deepcopy(store.list(COLLECTION, {}, limit=100)[0])
    store.update_one("users", {"_id": "lc-employee"}, {"incentive_rates": {"blankets": 5}})
    payment = receipt(store)
    confirm_receipt(store, payment["_id"], actor)
    publish_final(store, source["_id"], actor, prepare)
    assert store.list(COLLECTION, {}, limit=100)[0] == original
    assert reconcile_ledger(store)["complete"]


def test_cancellation_or_legacy_payment_is_a_discrepancy_not_a_new_debit(ledger):
    store, actor, source, parent = ledger
    original = deepcopy(store.list(COLLECTION, {}, limit=100)[0])
    store.update_one("incentives", {"_id": parent["_id"]}, {"status": "CANCELLED", "paid_amount": 1})
    report = reconcile_ledger(store)
    assert {"CANCELLED_SOURCE_REQUIRES_REVIEW", "FINANCIAL_ACTIVITY_NOT_REPRESENTED"} <= codes(report)
    assert all(row["reconciliation_status"] == "REVIEW_REQUIRED" for row in report["balances"])
    assert store.list(COLLECTION, {}, limit=100)[0] == original
    assert {row["entry_type"] for row in original} == {"ACCRUAL"}


def test_reconciliation_reads_beyond_first_page_without_silently_truncating():
    store = MemoryStore()
    for index in range(1005):
        store.insert_one(COLLECTION, {"_id": f"orphan-{index:04d}", "source_entry_key": str(index), "source_incentive_id": "absent",
            "schema_version": 1, "entry_type": "ACCRUAL", "recipient_id": "synthetic", "recipient_category": "EMPLOYEE_COMMISSION",
            "currency": "EUR", "amount_decimal": "0.01"})
    report = reconcile_ledger(store)
    assert len(report["entries"]) == 1005
    assert report["balances"][0]["recorded_accrual_decimal"] == "10.05"
    assert "ORPHANED_LEDGER_ENTRY" in codes(report)


@pytest.mark.parametrize("prefix", ["/api", "/api/v1"])
def test_read_only_api_and_existing_historical_lookup(app, authenticated, prefix):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    publish_final(store, source["_id"], actor, prepare)
    snapshot = deepcopy(store._data)
    report = authenticated.get(f"{prefix}/commission-ledger/reconciliation")
    assert report.status_code == 200 and report.json["data"]["complete"]
    entries = authenticated.get(f"{prefix}/commission-ledger?recipient_category=EMPLOYEE_COMMISSION")
    assert entries.status_code == 200 and entries.json["data"]["total"] == 1
    assert entries.json["data"]["balances"][0]["recorded_accrual_decimal"] == "3.00"
    assert store._data == snapshot
    legacy = store.insert_one("incentives", {"order_id": source["_id"], "gross_incentive_amount": 12.34, "status": "PENDING PAYMENT"})
    existing = authenticated.get(f"{prefix}/incentives/{legacy['_id']}")
    assert existing.status_code == 200  # Existing lookup API still accepts legacy rows.


@pytest.mark.parametrize("role", ["admin", "user", "manager_sales_admin"])
def test_ledger_review_does_not_expand_existing_role_authority(app, authenticated, role):
    store = app.extensions["store"]
    store.update_one("users", {"_id": "user-demo-admin"}, {"role_id": role})
    for path in ("/commission-ledger", "/commission-ledger/reconciliation"):
        assert authenticated.get("/api/v1" + path).status_code == 403


def test_anonymous_ledger_review_denied(client):
    assert client.get("/api/v1/commission-ledger").status_code == 401
    assert client.get("/api/v1/commission-ledger/reconciliation").status_code == 401


def test_same_customer_different_frozen_bearers_do_not_merge(ledger):
    store, actor, source, parent = ledger
    second = deepcopy(source)
    second.update(_id="lc-source-two", order_number="SECOND")
    store.insert_one("orders", second)
    store.update_one("customers", {"_id": "lc-customer"}, {"incentive_bearer_name": "Different bearer"})
    publish_final(store, second["_id"], actor, prepare)
    report = reconcile_ledger(store)
    assert report["complete"], report["discrepancies"]
    customer = [row for row in report["balances"] if row["recipient_category"] == "CUSTOMER_INCENTIVE"]
    assert len(customer) == 2 and len({row["recipient_id"] for row in customer}) == 2
    assert {row["recorded_accrual_decimal"] for row in customer} == {"4.00"}


def test_duplicate_parent_operation_is_reported_without_modifying_history(ledger):
    store, actor, source, parent = ledger
    store.insert_one("incentives", {**parent, "_id": "invalid-cloned-parent"})
    snapshot = deepcopy(store._data)
    assert "DUPLICATE_PUBLICATION_REFERENCE" in codes(reconcile_ledger(store))
    assert store._data == snapshot


def test_manager_created_order_has_no_invented_employee_ledger_entry():
    store = MemoryStore()
    actor, source = seed(store)
    store.update_one("orders", {"_id": source["_id"]}, {"created_by_user_id": "lc-manager", "created_by_role": "manager_sales_admin", "manager_id_at_creation": None})
    publish_final(store, source["_id"], actor, prepare)
    report = reconcile_ledger(store)
    assert report["complete"], report["discrepancies"]
    assert {row["recipient_category"] for row in report["entries"]} == {"MANAGER_COMMISSION", "CUSTOMER_INCENTIVE"}
    assert next(row for row in report["entries"] if row["recipient_category"] == "MANAGER_COMMISSION")["amount_decimal"] == "1.00"


def test_historical_recipient_id_survives_account_removal(ledger):
    store, actor, source, parent = ledger
    original = deepcopy(store.list(COLLECTION, {}, limit=100)[0])
    store.delete_one("users", {"_id": "lc-employee"})
    report = reconcile_ledger(store)
    assert report["complete"], report["discrepancies"]
    assert store.list(COLLECTION, {}, limit=100)[0] == original
    assert next(row for row in report["balances"] if row["recipient_category"] == "EMPLOYEE_COMMISSION")["recipient_id"] == "lc-employee"


def test_partial_new_ledger_version_cannot_bypass_validation_or_be_backfilled(ledger):
    store, actor, source, parent = ledger
    store.update_one("incentives", {"_id": parent["_id"]}, {}, unset_fields=["commission_ledger_version"])
    snapshot = deepcopy(store._data)
    assert "SOURCE_LEDGER_VERSION_MISMATCH" in codes(reconcile_ledger(store))
    with pytest.raises(PublicationError, match="Ledger publication versions"):
        publish_final(store, source["_id"], actor, prepare)
    assert store._data == snapshot
