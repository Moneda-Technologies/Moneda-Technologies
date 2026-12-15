"""Append-only recorded accruals, not a payable/settlement balance or rate engine.

Only Step 3's transaction publishes entries. Reconciliation is a snapshot read;
it never repairs legacy snapshots, guesses their precision, or writes a cache.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import json
from uuid import NAMESPACE_URL, uuid5

from app.finance.calculation import (
    ENGINE_VERSION, CalculationError, currency_code, decimal_value, percentage,
    rounded, sum_amounts,
)
from app.finance.publication import PublicationError, TransactionStore, atomic, audit_event
from app.repositories.store import utcnow


COLLECTION = "commission_ledger"
VERSION = 1
CATEGORIES = {"USER": "EMPLOYEE_COMMISSION", "MANAGER": "MANAGER_COMMISSION", "CUSTOMER": "CUSTOMER_INCENTIVE"}


def _required(value, name):
    if not isinstance(value, str) or not value.strip():
        raise PublicationError(f"Ledger is missing {name}; explicit review is required", 409, "LEDGER_SOURCE_INCOMPLETE")
    return value


def _exact(value, name):
    # A numeric JSON/BSON mirror is not evidence of its original precision.
    if not isinstance(value, str):
        raise PublicationError(f"Ledger requires an exact decimal string for {name}", 409, "LEDGER_PRECISION_UNKNOWN")
    try:
        return decimal_value(value, name)
    except CalculationError as exc:
        raise PublicationError(str(exc), 409, "LEDGER_INVALID_AMOUNT") from exc


def _identity(line, parent):
    kind = line.get("recipient_type")
    if kind not in CATEGORIES:
        raise PublicationError("Unknown ledger recipient category", 409, "LEDGER_SOURCE_INCOMPLETE")
    if kind != "CUSTOMER":
        return CATEGORIES[kind], _required(line.get("recipient_user_id"), "recipient ID"), None
    customer = _required(line.get("customer_id") or parent.get("customer_id"), "customer ID")
    bearer = _required(line.get("bearer_name_snapshot"), "customer bearer snapshot")
    designation = _required(line.get("bearer_designation_snapshot") or line.get("designation_snapshot"), "bearer designation snapshot")
    # A namespaced identity of the frozen customer/bearer configuration, not
    # a fabricated employee account or a verified bank-beneficiary identity.
    frozen = {"customer_id": customer, "bearer_name": bearer, "designation": designation}
    key = json.dumps(frozen, sort_keys=True, separators=(",", ":"))
    return CATEGORIES[kind], f"customer-bearer:{uuid5(NAMESPACE_URL, key)}", frozen


def expected_entries(parent):
    """Copy financial facts from Step 2 snapshots; never resolve or apply a rate."""
    if parent.get("calculation_engine_version") != ENGINE_VERSION:
        raise PublicationError("Historical calculation precision/version is unknown", 409, "LEDGER_PRECISION_UNKNOWN")
    _exact(parent.get("gross_incentive_amount_decimal"), "internal gross")
    incentive = _required(parent.get("_id"), "incentive ID")
    operation = _required(parent.get("commission_publication_id"), "publication operation")
    source = _required(parent.get("source_order_id"), "source Order ID")
    final = _required(parent.get("final_oc_id"), "final OC ID")
    if parent.get("incentive_currency_snapshot") != "EUR":
        raise PublicationError("Canonical commission snapshot must explicitly use EUR", 409, "LEDGER_SOURCE_INCOMPLETE")
    lines = parent.get("incentive_lines")
    if not isinstance(lines, list):
        raise PublicationError("Invalid historical line snapshot shape", 409, "LEDGER_SOURCE_INCOMPLETE")
    result = []
    identities = set()
    for line in lines:
        if not isinstance(line, dict) or line.get("calculation_engine_version") != ENGINE_VERSION:
            raise PublicationError("Historical line precision/version is unknown", 409, "LEDGER_PRECISION_UNKNOWN")
        category, recipient, bearer = _identity(line, parent)
        allocation_line = _required(line.get("oc_line_id"), "allocation product-line reference")
        source_line = None if category == "CUSTOMER_INCENTIVE" else _required(line.get("source_oc_line_id"), "source product-line reference")
        try:
            currency = currency_code(line.get("incentive_currency_snapshot"))
            if currency != parent["incentive_currency_snapshot"]:
                raise CalculationError("Line and parent calculation currencies differ")
            amount = _exact(line.get("incentive_amount_decimal"), "commission amount")
            base = _exact(line.get("product_amount_decimal"), "calculation base")
            rate = _exact(line.get("incentive_rate_decimal"), "percentage")
            percentage(rate)  # Existing validation only; no amount recalculation.
            if rounded(amount, currency) != amount:
                raise CalculationError("Snapshot amount exceeds currency precision")
        except CalculationError as exc:
            raise PublicationError(str(exc), 409, "LEDGER_INVALID_AMOUNT") from exc
        key = json.dumps(["ACCRUAL", operation, category, recipient, allocation_line], separators=(",", ":"))
        if key in identities:
            raise PublicationError("Duplicate recipient movement in calculation snapshots", 409, "LEDGER_DUPLICATE_SOURCE")
        identities.add(key)
        allocation_key = ":".join(str(value or "-") for value in (
            incentive, allocation_line, line.get("recipient_type"), line.get("recipient_user_id") or line.get("customer_id")))
        result.append({
            "_id": str(uuid5(NAMESPACE_URL, "moneda-accrual:" + key)),
            "schema_version": VERSION, "entry_type": "ACCRUAL", "source_entry_key": key,
            "source_operation_id": operation, "source_incentive_id": incentive,
            "source_order_id": source, "source_oc_id": final,
            "source_product_line_id": source_line, "allocation_line_id": allocation_line,
            "source_allocation_key": allocation_key, "product_id": line.get("product_id"),
            "recipient_id": recipient, "recipient_category": category,
            "customer_bearer_identity": bearer,
            "calculation_snapshot_reference": {"collection": "incentives", "document_id": incentive,
                "line_id": allocation_line, "engine_version": ENGINE_VERSION,
                "configuration_version": _required(line.get("configuration_version_snapshot"), "configuration fingerprint")},
            "original_percentage_decimal": str(rate), "calculation_base_decimal": str(base),
            "currency": currency, "amount_decimal": str(amount),
            **({"initial_quote_revision_id": f"{parent['quotation_id']}:{parent['quote_allocation_revision']}"}
               if parent.get("quote_allocation_revision") is not None else {}),
        })
    internal = [row["amount_decimal"] for row in result if row["recipient_category"] != "CUSTOMER_INCENTIVE"]
    if sum_amounts(internal) != _exact(parent["gross_incentive_amount_decimal"], "internal gross"):
        raise PublicationError("Internal snapshots do not reconcile; no ledger publication", 409, "LEDGER_AMOUNT_MISMATCH")
    return result


def _differences(actual, expected):
    differences = []
    decimal_fields = {"amount_decimal", "calculation_base_decimal", "original_percentage_decimal"}
    for field, value in expected.items():
        try:
            equal = _exact(actual.get(field), field) == _exact(value, field) if field in decimal_fields else actual.get(field) == value
        except PublicationError:
            equal = False
        if not equal:
            differences.append(field)
    audit = actual.get("audit") if isinstance(actual.get("audit"), dict) else {}
    if (not isinstance(actual.get("created_at"), datetime) or not actual.get("created_by_user_id")
            or audit.get("action") != "commission_accrual_recorded"
            or audit.get("actor_user_id") != actual.get("created_by_user_id")
            or audit.get("source_operation_id") != actual.get("source_operation_id")):
        differences.append("audit_information")
    return differences


def validate_ledger(store, parent):
    expected = {row["_id"]: row for row in expected_entries(parent)}
    rows = store.list(COLLECTION, {"source_operation_id": parent["commission_publication_id"]}, limit=100_000)[0]
    if len(rows) != len(expected) or {row["_id"] for row in rows} != set(expected):
        raise PublicationError("Ledger publication is incomplete or duplicated; explicit review is required", 409, "LEDGER_PUBLICATION_INCOMPLETE")
    for row in rows:
        if _differences(row, expected[row["_id"]]):
            raise PublicationError("Ledger entry differs from its immutable calculation source", 409, "LEDGER_SOURCE_MISMATCH")
    return rows


def append_accruals(store, parent, actor):
    """Internal publication hook: insert-only and inside the Step 3 transaction."""
    if not isinstance(store, TransactionStore) or parent.get("commission_ledger_version") != VERSION:
        raise PublicationError("Ledger publication must share the source transaction")
    final = store.find_one("order_confirmations", {"_id": parent.get("final_oc_id")})
    if (not final or final.get("source_order_id") != parent.get("source_order_id")
            or final.get("commission_publication_id") != parent.get("commission_publication_id")):
        raise PublicationError("Ledger source publication references do not match")
    if final.get("commission_publication_state") != "PUBLISHING":
        # A committed source is validation-only. This hook must never double
        # as an implicit historical backfill or missing-entry repair command.
        validate_ledger(store, parent)
        return []
    inserted = []
    for expected in expected_entries(parent):
        existing = store.find_one(COLLECTION, {"_id": expected["_id"]})
        if existing:
            if _differences(existing, expected):
                raise PublicationError("Ledger idempotency reference conflicts with existing history", 409, "LEDGER_SOURCE_MISMATCH")
            continue
        row = store.insert_one(COLLECTION, {**expected, "created_at": utcnow(),
            "created_by_user_id": _required(actor.get("_id"), "publishing actor"),
            "audit": {"action": "commission_accrual_recorded", "actor_user_id": actor["_id"],
                      "source_operation_id": parent["commission_publication_id"]}})
        inserted.append(row["_id"])
    validate_ledger(store, parent)
    if inserted:
        audit_event(store, actor, "commission.ledger_published", "incentive", parent["_id"],
                    {"source_operation_id": parent["commission_publication_id"], "entry_ids": inserted})
    return inserted


def _all(store, collection):
    page = 1
    while True:
        rows, total = store.list(collection, {}, page=page, limit=1000, sort="_id", direction=1)
        yield from rows
        if not rows or page * 1000 >= total:
            break
        page += 1


def _balance_key(row):
    return row.get("recipient_category"), row.get("recipient_id"), row.get("currency")


def _group_amounts(entries):
    groups = defaultdict(list)
    for row in entries:
        if row.get("schema_version") != VERSION or row.get("entry_type") != "ACCRUAL" or row.get("recipient_category") not in CATEGORIES.values():
            continue
        try:
            currency = currency_code(row.get("currency"))
            amount = _exact(row.get("amount_decimal"), "ledger amount")
            if currency != row.get("currency") or rounded(amount, currency) != amount:
                continue
        except (PublicationError, CalculationError):
            continue
        if not isinstance(row.get("recipient_id"), str) or not row["recipient_id"]:
            continue
        groups[_balance_key(row)].append(amount)
    return {key: sum_amounts(values) for key, values in groups.items()}


def reconcile_ledger(store):
    """Read-only consistent snapshot; no audit insert, repairs, locks or cache."""
    return atomic(store, _reconcile)


def _reconcile(store):
    from app.finance.review import historical_review
    from app.finance.settlements import MOVEMENT_TYPES, project
    from app.finance.quote_allocation import ADDITION
    parents = {row["_id"]: row for row in _all(store, "incentives")}
    all_entries = list(_all(store, COLLECTION))
    entries = [row for row in all_entries if row.get("entry_type") not in MOVEMENT_TYPES | {ADDITION}]
    allocation_groups = defaultdict(list)
    allocation_history = []
    for allocation in _all(store, "incentive_allocations"):
        allocation_groups[allocation.get("incentive_id")].append(allocation)
        if not isinstance(allocation.get("incentive_amount_decimal"), str) or allocation.get("calculation_engine_version") != ENGINE_VERSION:
            allocation_history.append({"allocation_id": allocation["_id"], "source_incentive_id": allocation.get("incentive_id"),
                "recipient_user_id": allocation.get("recipient_user_id"), "recipient_type": allocation.get("recipient_type"),
                "order_id": allocation.get("order_id"), "oc_id": allocation.get("oc_id"), "observed_status": allocation.get("status"),
                "observed_amount": allocation.get("incentive_amount", allocation.get("amount")), "precision_status": "UNKNOWN_LEGACY_NUMERIC"})
    issues, history, expectations = [], [], []

    def issue(code, parent_id=None, entry_id=None, **details):
        issues.append({"code": code, "source_incentive_id": parent_id, "entry_id": entry_id, **details})

    for parent_id, allocations in allocation_groups.items():
        if parent_id not in parents:
            for row in allocations:
                issue("ORPHANED_ALLOCATION", parent_id, allocation_id=row["_id"])

    expected_by_id = {}
    publication_parents = defaultdict(list)
    for parent_id, parent in parents.items():
        if isinstance(parent.get("commission_publication_id"), str) and parent["commission_publication_id"]:
            publication_parents[parent["commission_publication_id"]].append(parent_id)
        if parent.get("commission_ledger_version") != VERSION:
            # Preserve observations literally; never label their numeric values exact.
            history.append({"source_incentive_id": parent_id, "order_id": parent.get("order_id"), "oc_id": parent.get("oc_id"),
                "precision_status": "LEGACY_OR_UNPUBLISHED_LEDGER", **historical_review(parent),
                "observed_gross_amount": parent.get("gross_incentive_amount"),
                "observed_paid_amount": parent.get("paid_amount"),
                "observed_deduction": parent.get("credit_note_deduction"),
                "recipient_snapshots": [line.get("recipient_snapshot") for line in parent.get("incentive_lines", []) if isinstance(line, dict)] if isinstance(parent.get("incentive_lines"), list) else []})
            issue("LEGACY_LEDGER_NOT_PUBLISHED", parent_id)
        try:
            expected = expected_entries(parent)
        except PublicationError as exc:
            issue("LEGACY_PRECISION_UNKNOWN" if exc.code == "LEDGER_PRECISION_UNKNOWN" else "MISSING_OR_INVALID_SOURCE_SNAPSHOT", parent_id, detail=str(exc))
            expected = []
        expectations.extend(expected)
        expected_by_id.update({row["_id"]: row for row in expected})
        def reference_id(value):
            return value if isinstance(value, str) and value else None
        reference = reference_id(parent.get("order_id")) or reference_id(parent.get("oc_id"))
        final_id = reference_id(parent.get("final_oc_id")) or reference
        final = store.find_one("order_confirmations", {"_id": final_id}) if final_id else None
        source_id = reference_id(parent.get("source_order_id")) or reference_id((final or {}).get("source_order_id")) or reference
        source = store.find_one("orders", {"_id": source_id}) if source_id else None
        versions = [(row or {}).get("commission_ledger_version") for row in (source, final, parent)]
        if any(version is not None for version in versions) and versions != [VERSION, VERSION, VERSION]:
            issue("SOURCE_LEDGER_VERSION_MISMATCH", parent_id)
        if not source and not final:
            issue("MISSING_SOURCE_REFERENCE", parent_id)
        if parent.get("commission_ledger_version") == VERSION:
            if any(not parent.get(field) for field in ("source_order_id", "final_oc_id", "commission_publication_id")):
                issue("MISSING_SOURCE_REFERENCE", parent_id)
            if not source or not final:
                issue("MISSING_SOURCE_REFERENCE", parent_id)
            elif (final.get("source_order_id") != source["_id"] or source.get("final_oc_id") != final["_id"]
                  or final.get("commission_publication_id") != parent.get("commission_publication_id")):
                issue("SOURCE_REFERENCE_MISMATCH", parent_id)
            if final:
                source_lines = final.get("products_snapshot") or final.get("lines") or []
                line_ids = {str(line.get("_id") or line.get("line_id") or line.get("item_id") or index) for index, line in enumerate(source_lines) if isinstance(line, dict)}
                for row in expected:
                    if row["source_product_line_id"] is not None and row["source_product_line_id"] not in line_ids:
                        issue("MISSING_PRODUCT_LINE_REFERENCE", parent_id, row["_id"])
        voided_quote = parent.get("quote_allocation_revision") is not None and parent.get("status") == "VOIDED"
        if not voided_quote and (str(parent.get("status") or "").upper() == "CANCELLED" or any(str((row or {}).get("status") or "").upper() in {"CANCELLED", "DELETED"} for row in (source, final))):
            issue("CANCELLED_SOURCE_REQUIRES_REVIEW", parent_id)
        # Zero detection is not a reconstruction of historical paid precision.
        activity = False
        for field in ("paid_amount", "credit_note_deduction"):
            raw = parent.get(field)
            if raw is not None:
                try:
                    activity = activity or decimal_value(raw, field) != 0
                except CalculationError:
                    activity = True
        if activity or any(parent.get(field) for field in ("payout_id", "payout_batch_id", "payout_reference", "payout_transaction_id")):
            issue("FINANCIAL_ACTIVITY_NOT_REPRESENTED", parent_id)
        if expected:
            allocations = allocation_groups[parent_id]
            counts = defaultdict(int)
            for allocation in allocations:
                counts[allocation.get("allocation_key")] += 1
            for row in expected:
                count = counts[row["source_allocation_key"]]
                if count != 1:
                    issue("MISSING_ALLOCATION_REFERENCE" if count == 0 else "DUPLICATE_ALLOCATION_REFERENCE", parent_id, row["_id"])
                else:
                    allocation = next(item for item in allocations if item.get("allocation_key") == row["source_allocation_key"])
                    try:
                        if _exact(allocation.get("incentive_amount_decimal"), "allocation amount") != _exact(row["amount_decimal"], "snapshot amount"):
                            issue("ALLOCATION_AMOUNT_MISMATCH", parent_id, row["_id"], allocation_id=allocation["_id"])
                    except PublicationError:
                        issue("ALLOCATION_PRECISION_UNKNOWN", parent_id, row["_id"], allocation_id=allocation["_id"])
                    if allocation.get("incentive_currency_snapshot") != row["currency"]:
                        issue("ALLOCATION_CURRENCY_MISMATCH", parent_id, row["_id"])
                    if allocation.get("order_id") != row["source_oc_id"] or allocation.get("source_order_id") != row["source_order_id"]:
                        issue("ALLOCATION_SOURCE_MISMATCH", parent_id, row["_id"])

    by_id, by_key = defaultdict(list), defaultdict(list)
    for operation, parent_ids in publication_parents.items():
        if len(parent_ids) > 1:
            for parent_id in parent_ids:
                issue("DUPLICATE_PUBLICATION_REFERENCE", parent_id, source_operation_id=operation)
    for entry in entries:
        by_id[entry["_id"]].append(entry)
        parent_id = entry.get("source_incentive_id")
        if not isinstance(parent_id, str):
            parent_id = None
            issue("MISSING_SOURCE_REFERENCE", entry_id=entry["_id"])
        if isinstance(entry.get("source_entry_key"), str) and entry["source_entry_key"]:
            by_key[entry["source_entry_key"]].append(entry)
        else:
            issue("MISSING_IDEMPOTENCY_REFERENCE", parent_id, entry["_id"])
        if parent_id not in parents:
            issue("ORPHANED_LEDGER_ENTRY", parent_id, entry["_id"])
        if entry.get("schema_version") != VERSION or entry.get("entry_type") != "ACCRUAL":
            issue("UNSUPPORTED_LEDGER_ENTRY", parent_id, entry["_id"])
        try:
            currency = currency_code(entry.get("currency"))
            amount = _exact(entry.get("amount_decimal"), "ledger amount")
            if currency != entry.get("currency") or rounded(amount, currency) != amount:
                raise CalculationError("Invalid ledger currency precision")
        except (CalculationError, PublicationError):
            issue("INVALID_LEDGER_AMOUNT_OR_CURRENCY", parent_id, entry["_id"])
        expected = expected_by_id.get(entry["_id"])
        if expected is None:
            issue("UNEXPECTED_LEDGER_ENTRY", parent_id, entry["_id"])
        else:
            fields = _differences(entry, expected)
            if "amount_decimal" in fields:
                issue("AMOUNT_MISMATCH", parent_id, entry["_id"])
            if "currency" in fields:
                issue("CURRENCY_MISMATCH", parent_id, entry["_id"])
            if any(field in fields for field in ("recipient_id", "recipient_category", "customer_bearer_identity")):
                issue("RECIPIENT_REFERENCE_MISMATCH", parent_id, entry["_id"])
            other = [field for field in fields if field not in {"amount_decimal", "currency", "recipient_id", "recipient_category", "customer_bearer_identity"}]
            if other:
                issue("SNAPSHOT_REFERENCE_MISMATCH", parent_id, entry["_id"], fields=other)
    for key, values in by_key.items():
        if len(values) > 1:
            issue("DUPLICATE_LEDGER_ENTRY", entry_id=values[0]["_id"], entry_ids=[row["_id"] for row in values])
    for entry_id, values in by_id.items():
        if len(values) > 1:
            issue("DUPLICATE_LEDGER_ENTRY", entry_id=entry_id)
    for entry_id, expected in expected_by_id.items():
        if entry_id not in by_id:
            issue("MISSING_LEDGER_ENTRY", expected["source_incentive_id"], entry_id)
    actual_balances, expected_balances = _group_amounts(entries), _group_amounts(expectations)
    for key in actual_balances.keys() | expected_balances.keys():
        if actual_balances.get(key, 0) != expected_balances.get(key, 0):
            issue("RECIPIENT_BALANCE_MISMATCH", recipient_category=key[0], recipient_id=key[1], currency=key[2],
                  recorded_amount_decimal=str(actual_balances.get(key, 0)), expected_amount_decimal=str(expected_balances.get(key, 0)))
    balances = []
    for key, amount in sorted(actual_balances.items()):
        relevant = [row for row in entries if _balance_key(row) == key]
        parent_ids = {row["source_incentive_id"] for row in relevant if isinstance(row.get("source_incentive_id"), str)}
        entry_ids = {row["_id"] for row in relevant}
        review = any(row.get("source_incentive_id") in parent_ids or row.get("entry_id") in entry_ids or row.get("recipient_id") == key[1] for row in issues)
        balances.append({"recipient_category": key[0], "recipient_id": key[1], "currency": key[2],
            "recorded_accrual_decimal": str(amount), "entry_count": len(relevant),
            "balance_basis": "RECORDED_ACCRUALS_ONLY", "reconciliation_status": "REVIEW_REQUIRED" if review else "RECONCILED"})
    financial = project(store)
    effective = {(row["recipient_category"], row["recipient_id"], row["currency"]): row for row in financial["balances"]}
    by_balance = {_balance_key(row): row for row in balances}
    for key, row in effective.items():
        if key not in by_balance:
            balances.append({"recipient_category": key[0], "recipient_id": key[1], "currency": key[2],
                             "recorded_accrual_decimal": "0", "entry_count": 0,
                             "balance_basis": "RECORDED_ACCRUALS_ONLY",
                             "reconciliation_status": "REVIEW_REQUIRED" if financial["discrepancies"] else "RECONCILED"})
            by_balance[key] = balances[-1]
        by_balance[key].update(adjusted_accrual_decimal=row["accrued_decimal"],
                              available_decimal=row["available_decimal"])
    issues.extend(financial["discrepancies"])
    return {"ledger_version": VERSION, "read_only": True, "complete": not issues,
        "balance_basis": "RECORDED_ACCRUALS_ONLY", "entries": all_entries, "balances": balances,
        "settlement_balances": financial["balances"], "settlement_entries": financial["entries"],
        "discrepancies": issues, "historical_observations": history, "historical_allocation_observations": allocation_history}
