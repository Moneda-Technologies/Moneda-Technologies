"""Recipient settlement commands. No rate calculation, external transfer or recovery offset.

All mutations join the publication transaction and lock every affected source.
Balances are projections of immutable accruals and linked movement records.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from flask import current_app, has_app_context
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from uuid import uuid5, NAMESPACE_URL

from app.finance.review import known_total
from app.finance.calculation import CalculationError, decimal_value, rounded, sum_amounts
from app.finance.publication import PublicationError, atomic, audit_event, lock_source, validate_allocations
from app.finance.ledger import COLLECTION, _all, expected_entries, _differences
from app.repositories.store import utcnow
from app.finance.quote_allocation import ADDITION, ADJUSTMENT, STATES, financial_history

ACCRUAL_TYPES = {"ACCRUAL", ADDITION}
MOVEMENT_TYPES = {"RESERVATION", "RESERVATION_RELEASE", "SETTLEMENT_DEBIT", "ACCRUAL_REVERSAL", "RECOVERY_OBLIGATION", ADJUSTMENT}
ZERO = Decimal(0)


def reject(message, code="SETTLEMENT_CONFLICT", status=409):
    raise PublicationError(message, status, code)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def identity(kind, key):
    return str(uuid5(NAMESPACE_URL, "moneda:settlement:v1:" + kind + ":" + key))


def text(value, field):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        reject(f"{field} must be a nonempty string of at most 500 characters", "INVALID_SETTLEMENT", 422)
    return value.strip()


def amount(value, currency, *, positive=False):
    try:
        if not isinstance(value, str):
            raise CalculationError("Exact decimal string required")
        result = decimal_value(value, "Settlement amount")
        if result != rounded(result, currency) or (positive and result <= 0):
            raise CalculationError("Amount must be positive and use currency precision")
        return result
    except CalculationError as exc:
        reject(str(exc), "INVALID_SETTLEMENT_AMOUNT", 422)


def strict(payload, required, optional=()):
    if not isinstance(payload, dict) or set(payload) - set(required) - set(optional) or set(required) - set(payload):
        reject("Missing or unsupported settlement fields", "INVALID_SETTLEMENT", 422)
    text(payload["idempotency_key"], "idempotency_key")


def authorize(tx, actor, recipient=None):
    fresh = tx.find_one("users", {"_id": actor.get("_id"), "active": {"$ne": False}})
    if not fresh or fresh.get("role_id") != "superadmin" or actor.get("role_id") != "superadmin":
        reject("Only an active Superadmin can perform settlement operations", "superadmin_required", 403)
    if recipient and fresh["_id"] == recipient:
        reject("You cannot approve or record your own settlement", "SELF_SETTLEMENT_FORBIDDEN", 403)


def _movement(accrual, kind, operation, value, actor, at):
    row = {key: value for key, value in accrual.items() if key not in {"_id", "created_at", "updated_at", "created_by", "created_by_user_id", "audit", "audit_log_id"}}
    key = f"{kind}:{operation}:{accrual['_id']}"
    row.update(_id=identity("movement", key), entry_type=kind, source_entry_key=key,
        source_operation_id=operation, source_publication_id=accrual["source_operation_id"],
        source_accrual_id=accrual["_id"], amount_decimal=str(value), created_by=actor,
        created_at=at)
    return row


def _specifications(store, accruals):
    """Expected immutable movements from recorded workflow facts; validate both directions."""
    expected, issues = {}, []
    records = list(_all(store, "commission_settlements"))
    reversals = list(_all(store, "commission_reversals"))
    def add(accrual_id, kind, record, value, actor, at):
        source = accruals.get(accrual_id)
        if not source:
            raise ValueError("Missing accrual")
        row = _movement(source, kind, record["_id"], value, actor, at)
        if row["_id"] in expected:
            raise ValueError("Duplicate source allocation")
        expected[row["_id"]] = row
    for record in records:
        try:
            if record["status"] not in {"PENDING_SETTLEMENT", "SETTLED", "CANCELLED"}:
                raise ValueError("Unknown settlement state")
            values = []
            for allocation in record["allocations"]:
                entry = accruals[allocation["accrual_entry_id"]]
                if any(entry[k] != record[k] for k in ("recipient_id", "recipient_category", "currency")):
                    raise ValueError("Recipient mismatch")
                value = amount(allocation["amount_decimal"], record["currency"], positive=True)
                values.append(value)
                add(entry["_id"], "RESERVATION", record, value.copy_negate(), record["approved_by"], record["approved_at"])
                if record["status"] != "PENDING_SETTLEMENT":
                    action = "payment" if record["status"] == "SETTLED" else "cancel"
                    add(entry["_id"], "RESERVATION_RELEASE", record, value, record[action + "_by"], record[action + "_at"])
                if record["status"] == "SETTLED":
                    add(entry["_id"], "SETTLEMENT_DEBIT", record, value.copy_negate(), record["payment_by"], record["payment_at"])
            if sum_amounts(values) != amount(record["amount_decimal"], record["currency"], positive=True):
                raise ValueError("Allocation total mismatch")
            if not record.get("approved_by") or not record.get("approved_at"):
                raise ValueError("Missing approval")
            if record["status"] == "SETTLED":
                reference = store.find_one("commission_payment_references", {"_id": identity("payment-reference", record["payment_reference"].casefold())})
                if not reference or reference.get("settlement_id") != record["_id"] or not record.get("payment_date") or not record.get("payment_method"):
                    raise ValueError("Missing payment evidence")
        except (KeyError, TypeError, ValueError, PublicationError):
            issues.append({"code": "INVALID_SETTLEMENT_RECORD", "record_id": record.get("_id")})
    for record in reversals:
        try:
            entry = accruals[record["accrual_entry_id"]]
            value = amount(record["amount_decimal"], entry["currency"], positive=True)
            add(entry["_id"], "ACCRUAL_REVERSAL", record, value.copy_negate(), record["created_by"], record["created_at"])
            recovery = amount(record["recovery_decimal"], entry["currency"])
            if recovery < 0 or not record.get("reason"):
                raise ValueError("Invalid reversal")
            if recovery:
                add(entry["_id"], "RECOVERY_OBLIGATION", record, recovery, record["created_by"], record["created_at"])
        except (KeyError, TypeError, ValueError, PublicationError):
            issues.append({"code": "INVALID_REVERSAL_RECORD", "record_id": record.get("_id")})
    return expected, issues, records, reversals


def _date(value):
    if not isinstance(value, datetime):
        raise ValueError("Missing date")
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _eligibility(store, entry, addition=None):
    parent = store.find_one("incentives", {"_id": entry.get("source_incentive_id")})
    reasons, evidence = [], {}
    if not parent or parent.get("commission_ledger_version") != 1:
        return ["UNVERIFIED_ACCRUAL"], evidence
    allocations = []
    try:
        allocations = validate_allocations(store, parent)
        expected = addition if entry.get("entry_type") == ADDITION else next(row for row in expected_entries(parent) if row["_id"] == entry["_id"])
        if not expected or (any(entry.get(k) != v for k, v in expected.items()) if addition else _differences(entry, expected)):
            raise ValueError("Snapshot mismatch")
    except (PublicationError, StopIteration, ValueError):
        reasons.append("UNVERIFIED_ACCRUAL")
    source = store.find_one("orders", {"_id": parent.get("source_order_id")})
    final = store.find_one("order_confirmations", {"_id": parent.get("final_oc_id")})
    if (not source or not final or source.get("final_oc_id") != final["_id"] or final.get("source_order_id") != source["_id"]
            or any(row.get("commission_publication_id") != parent.get("commission_publication_id") or row.get("commission_ledger_version") != 1 for row in (source, final))):
        reasons.append("INVALID_SOURCE_REFERENCE")
    if final and entry.get("source_product_line_id") is not None:
        lines = final.get("products_snapshot") or final.get("lines") or []
        line_ids = {str(line.get("_id") or line.get("line_id") or line.get("item_id") or index) for index, line in enumerate(lines) if isinstance(line, dict)}
        if entry["source_product_line_id"] not in line_ids:
            reasons.append("INVALID_SOURCE_REFERENCE")
    for row in (parent, source, final):
        if row and (str(row.get("status", "")).upper() in {"CANCELLED", "DELETED", "VOIDED"} or row.get("deleted_at") or row.get("is_deleted")):
            reasons.append("CANCELLED_SOURCE")
    if parent.get("quote_allocation_revision") is not None:
        quote_state = store.find_one(STATES, {"_id": parent.get("quotation_id")}) or {}
        if not quote_state.get("locked_at"):
            reasons.append("QUOTE_ALLOCATION_UNLOCKED")
        if quote_state.get("voided_at"):
            reasons.extend(["CANCELLED_SOURCE", "QUOTE_ALLOCATION_VOIDED"])
    try:
        if any(str(row.get("status", "")).upper() == "PAID"
                or any(decimal_value(row.get(k, 0), k) != 0 for k in ("paid_amount", "credit_note_deduction"))
                or any(row.get(k) for k in ("payout_id", "payout_batch_id", "payout_reference", "payout_transaction_id"))
                for row in (parent, *allocations)):
            reasons.append("UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY")
        if store.count("credit_notes", {"order_id": parent.get("order_id"), "status": {"$ne": "VOID"}}) or store.count("incentive_adjustments", {"incentive_id": parent["_id"]}):
            reasons.append("UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY")
    except CalculationError:
        reasons.append("UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY")
    if entry.get("recipient_category") == "CUSTOMER_INCENTIVE":
        reasons.extend(["CUSTOMER_BENEFICIARY_UNVERIFIED", "CUSTOMER_ELIGIBILITY_POLICY_UNAPPROVED"])
    elif entry.get("recipient_category") not in ("EMPLOYEE_COMMISSION", "MANAGER_COMMISSION"):
        reasons.append("UNKNOWN_RECIPIENT_CATEGORY")
    elif not store.find_one("users", {"_id": entry.get("recipient_id"), "active": {"$ne": False}}):
        reasons.append("RECIPIENT_UNAVAILABLE")
    from app.finance.review import beneficiary_reasons
    for line in parent.get("incentive_lines") or []:
        if isinstance(line, dict) and line.get("oc_line_id") == entry.get("allocation_line_id"):
            reasons.extend(beneficiary_reasons(line))
    from app.finance.receipt_policy import invoice_eur, receipt_eur
    try:
        invoice_eur(source or {}, strict_currency=True)
    except PublicationError:
        reasons.append("INVOICE_EVIDENCE_UNVERIFIED")
    receipt = store.find_one("payments", {"_id": parent.get("activation_payment_id")})
    try:
        receipt_eur(receipt or {}, strict_currency=True)
        refs = {parent["source_order_id"], parent["final_oc_id"]}
        if (not receipt or receipt.get("status") != "CONFIRMED" or receipt.get("currency", "EUR") != entry.get("currency")
                or receipt.get("customer_id") != parent.get("customer_id")
                or not any(receipt.get(k) in refs for k in ("order_id", "oc_id"))
                or any(receipt.get(k) and receipt[k] not in refs for k in ("order_id", "oc_id"))
                or rounded(decimal_value(receipt.get("amount", receipt.get("payment_amount")), "receipt"), entry.get("currency")) <= 0
                or (receipt.get("amount") is not None and receipt.get("payment_amount") is not None and decimal_value(receipt["amount"], "receipt") != decimal_value(receipt["payment_amount"], "receipt"))):
            raise ValueError("Receipt not verified")
        confirmed = _date(receipt.get("confirmed_at"))
        due = confirmed + timedelta(days=30)
        if _date(parent.get("incentive_due_date")) != due or _date(parent.get("payment_confirmation_date")) != confirmed:
            raise ValueError("Activation mismatch")
        evidence = {"payment_id": receipt["_id"], "confirmed_at": confirmed, "due_at": due}
        if _date(utcnow()) < due:
            reasons.append("NOT_DUE")
    except (ValueError, KeyError, CalculationError, PublicationError):
        reasons.append("VERIFIED_RECEIPT_EVIDENCE_MISSING")
    return sorted(set(reasons)), evidence


def project(store):
    """Read-only projection within the caller's snapshot. No balance cache or repair."""
    rows = list(_all(store, COLLECTION))
    accruals = {r["_id"]: r for r in rows if r.get("entry_type") in ACCRUAL_TYPES}
    expected, issues, records, reversals = _specifications(store, accruals)
    quote_additions = {}
    for parent in _all(store, "incentives"):
        if parent.get("quote_allocation_revision") is None:
            continue
        try:
            additions, adjustments = financial_history(store, parent)
            quote_additions.update(additions)
            expected.update(adjustments)
        except (PublicationError, CalculationError, TypeError, KeyError, ValueError):
            issues.append({"code": "INVALID_QUOTE_ALLOCATION_HISTORY", "source_incentive_id": parent["_id"]})
    actual_additions = {k: r for k, r in accruals.items() if r.get("entry_type") == ADDITION}
    for key in actual_additions.keys() | quote_additions.keys():
        actual, spec = actual_additions.get(key), quote_additions.get(key)
        if not actual or not spec or any(actual.get(k) != v for k, v in spec.items()):
            issues.append({"code": "QUOTE_ADDITION_MISMATCH", "entry_id": key})
        elif not store.find_one("audit_logs", {"_id": actual.get("audit_log_id"), "entity_id": key,
                       "user_id": actual["created_by_user_id"], "action": "commission.quote_accrual_addition"}):
            issues.append({"code": "FINANCIAL_AUDIT_MISSING", "entry_id": key})
    movements = {r["_id"]: r for r in rows if r.get("entry_type") not in ACCRUAL_TYPES}
    for key in expected.keys() | movements.keys():
        actual, spec = movements.get(key), expected.get(key)
        if not actual or not spec or any(actual.get(k) != v for k, v in spec.items()) or not actual.get("audit_log_id"):
            issues.append({"code": "FINANCIAL_MOVEMENT_MISMATCH", "entry_id": key})
        elif not store.find_one("audit_logs", {"_id": actual["audit_log_id"], "entity_id": key,
                    "user_id": actual["created_by"], "action": "commission." + actual["entry_type"].lower()}):
            issues.append({"code": "FINANCIAL_AUDIT_MISSING", "entry_id": key})
    recorded = {r["_id"]: r for r in records}
    for reference in _all(store, "commission_payment_references"):
        owner = recorded.get(reference.get("settlement_id"))
        if not owner or owner.get("status") != "SETTLED" or reference.get("reference") != owner.get("payment_reference"):
            issues.append({"code": "ORPHANED_PAYMENT_REFERENCE", "record_id": reference["_id"]})
    entries = []
    for key, entry in sorted(accruals.items()):
        reasons, evidence = _eligibility(store, entry, quote_additions.get(key))
        try:
            accrued = amount(entry["amount_decimal"], entry["currency"])
            own = [r for r in movements.values() if r.get("source_accrual_id") == key]
            def total(kind):
                return sum_amounts(amount(r["amount_decimal"], entry["currency"]) for r in own if r.get("entry_type") in kind)
            accrued = sum_amounts([accrued, total({ADJUSTMENT})])
            pending = total({"RESERVATION", "RESERVATION_RELEASE"}).copy_negate()
            settled = total({"SETTLEMENT_DEBIT"}).copy_negate()
            reversed_amount = total({"ACCRUAL_REVERSAL"}).copy_negate()
            recovery = total({"RECOVERY_OBLIGATION"})
            remaining = sum_amounts([accrued, reversed_amount.copy_negate()])
            free = max(ZERO, sum_amounts([remaining, settled.copy_negate(), pending.copy_negate()]))
            if min(pending, settled, reversed_amount, recovery) < 0 or reversed_amount > max(accrued, ZERO) or recovery != max(ZERO, sum_amounts([settled, remaining.copy_negate()])) or pending > max(ZERO, sum_amounts([remaining, settled.copy_negate()])):
                issues.append({"code": "FINANCIAL_BALANCE_INVALID", "entry_id": key})
            if accrued <= 0:
                reasons.append("NONPOSITIVE_ACCRUAL")
        except (PublicationError, KeyError):
            accrued = pending = settled = reversed_amount = recovery = remaining = free = ZERO
            reasons.append("INVALID_ACCRUAL_AMOUNT")
        if issues:
            reasons.append("FINANCIAL_RECONCILIATION_REQUIRED")
        eligible = max(ZERO, remaining) if not reasons else ZERO
        available = free if not reasons else ZERO
        state = ("REVERSED" if accrued > 0 and reversed_amount == accrued else "PENDING_SETTLEMENT" if pending else
                 "PARTIALLY_SETTLED" if settled and free else "SETTLED" if settled else
                 "ELIGIBLE_FOR_SETTLEMENT" if available else "ACCRUED")
        if "QUOTE_ALLOCATION_VOIDED" in reasons:
            state = "VOIDED"
        entries.append({"accrual_entry_id": key, "recipient_id": entry.get("recipient_id"), "recipient_category": entry.get("recipient_category"),
            "currency": entry.get("currency"), "state": state, "reasons": sorted(set(reasons)), "evidence": evidence,
            **{name + "_decimal": str(value) for name, value in (("accrued", accrued), ("eligible", eligible), ("pending", pending),
                ("settled", settled), ("reversed", reversed_amount), ("recovery", recovery),
                ("effective_settled", sum_amounts([settled, recovery.copy_negate()])), ("available", available))}})
        if "INVALID_ACCRUAL_AMOUNT" in reasons:
            for field in ("accrued", "pending", "settled", "reversed", "recovery", "effective_settled"):
                entries[-1][field + "_decimal"] = None
            entries[-1]["state"] = "REVIEW_REQUIRED"
        normal_reasons = {"NOT_DUE", "NONPOSITIVE_ACCRUAL", "CANCELLED_SOURCE", "QUOTE_ALLOCATION_UNLOCKED", "QUOTE_ALLOCATION_VOIDED"}
        entries[-1]["review_status"] = "REVIEW_REQUIRED" if set(reasons) - normal_reasons else "VERIFIED_RECORD"
        entries[-1]["payment_evidence"] = "UNVERIFIED" if "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY" in reasons or "INVALID_ACCRUAL_AMOUNT" in reasons else "RECORDED_LEDGER_ONLY"
    # An issue discovered on a later entry must also quarantine earlier balances.
    if issues:
        for row in entries:
            row.update(available_decimal="0", eligible_decimal="0")
            row["reasons"] = sorted(set(row["reasons"] + ["FINANCIAL_RECONCILIATION_REQUIRED"]))
            if row["state"] == "ELIGIBLE_FOR_SETTLEMENT":
                row["state"] = "ACCRUED"
    groups = defaultdict(list)
    for row in entries:
        if all(isinstance(row[field], str) and row[field] for field in ("recipient_category", "recipient_id", "currency")):
            groups[(row["recipient_category"], row["recipient_id"], row["currency"])].append(row)
    accounts = [{"recipient_category": k[0], "recipient_id": k[1], "currency": k[2],
        **{field + "_decimal": known_total([r[field + "_decimal"] for r in values]) for field in ("accrued", "eligible", "pending", "settled", "reversed", "recovery", "effective_settled", "available")}} for k, values in sorted(groups.items())]
    return {"entries": entries, "balances": accounts, "discrepancies": issues,
            "balance_token": digest({"entries": entries, "movements": sorted(movements.values(), key=lambda r: r["_id"]),
                "records": sorted(records, key=lambda r: r["_id"]), "reversals": sorted(reversals, key=lambda r: r["_id"])})}


def balances(store):
    return atomic(store, project)


def _lock(tx, ids):
    if not isinstance(ids, list) or not ids or len(ids) > 100 or any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
        reject("Provide 1–100 distinct accrual_entry_ids", "INVALID_SETTLEMENT", 422)
    entries = []
    for key in ids:
        row = tx.find_one(COLLECTION, {"_id": key, "entry_type": {"$in": list(ACCRUAL_TYPES)}})
        if not row:
            reject("Accrual entry not found", "ACCRUAL_NOT_FOUND", 404)
        entries.append(row)
    for source in sorted({r["source_order_id"] for r in entries}):
        lock_source(tx, source)
    return entries


def _retry(tx, collection, key, payload, actor):
    existing = tx.find_one(collection, {"_id": key})
    if existing:
        if existing.get("request_hash") != digest(payload) or existing.get("requested_by") != actor["_id"]:
            reject("Idempotency key was already used for a different request", "IDEMPOTENCY_CONFLICT")
        return existing


def _append(tx, row, actor, operation):
    log = audit_event(tx, actor, "commission." + row["entry_type"].lower(), "commission_ledger", row["_id"],
        {"operation_id": operation, "source_accrual_id": row["source_accrual_id"], "amount_decimal": row["amount_decimal"], "currency": row["currency"], "recipient_id": row["recipient_id"]})
    tx.insert_one(COLLECTION, {**row, "audit_log_id": log["_id"]})


def _fresh(tx, token):
    report = project(tx)
    if token != report["balance_token"]:
        reject("Balance changed; refresh before continuing", "STALE_SETTLEMENT")
    if report["discrepancies"]:
        reject("Financial records require reconciliation", "FINANCIAL_RECONCILIATION_REQUIRED")
    return report


def _signer():
    from app.config import Config
    secret = current_app.config.get("SECRET_KEY") if has_app_context() else Config.SECRET_KEY
    if not secret or secret == "development-only-change-me":
        reject("Settlement authorization is unavailable", "AUTHORIZATION_UNAVAILABLE", 503)
    return URLSafeTimedSerializer(secret, salt="moneda-settlement-action-v1")


def _authorization_facts(tx, actor, action, payload, key):
    body = {k: v for k, v in payload.items() if k != "authorization_token"}
    report = project(tx)
    row = tx.find_one("commission_settlements", {"_id": key}) if key else None
    recipient = row.get("recipient_id") if row else body.get("recipient_id")
    authorize(tx, actor, recipient)
    # Bind current beneficiary evidence without returning bank details or inventing
    # a customer beneficiary mapping. Existing recipient identity remains policy.
    beneficiary = list(_all(tx, "user_bank_details"))
    return {"action": action, "actor": actor["_id"], "request": digest(body),
        "settlement_id": key or identity("approval", body["idempotency_key"]),
        "state": report["balance_token"], "record": digest(row),
        "authority": digest(tx.find_one("users", {"_id": actor["_id"]})),
        "recipient": digest(tx.find_one("users", {"_id": recipient})),
        "beneficiary": digest(sorted(beneficiary, key=lambda r: str(r["_id"])))}


def action_authorization(store, actor, action, payload, key=None):
    """Issue a short-lived signature for one actor, action, request and snapshot."""
    if action not in {"approval", "payment", "cancel"} or not isinstance(payload, dict):
        reject("Invalid authorization action", "INVALID_SETTLEMENT", 422)
    required = ("idempotency_key", "accrual_entry_ids", "recipient_id", "recipient_category", "currency", "amount_decimal", "balance_token") if action == "approval" else (
        ("idempotency_key", "state_token", "reason") if action == "cancel" else
        ("idempotency_key", "state_token", "payment_reference", "payment_method", "payment_date"))
    strict(payload, required)
    def run(tx):
        authorize(tx, actor)
        report = _fresh(tx, payload["balance_token" if action == "approval" else "state_token"])
        row = tx.find_one("commission_settlements", {"_id": key}) if key else None
        if action != "approval" and (not row or row.get("status") != "PENDING_SETTLEMENT"):
            reject("Only a pending settlement can be authorized")
        if action == "approval":
            ids = payload["accrual_entry_ids"]
            if not isinstance(ids, list) or not ids or len(ids) > 100 or any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
                reject("Provide 1-100 distinct accrual_entry_ids", "INVALID_SETTLEMENT", 422)
            entries = {r["accrual_entry_id"]: r for r in report["entries"]}
            selected = [entries.get(i) for i in payload["accrual_entry_ids"]] if isinstance(payload["accrual_entry_ids"], list) else []
            if not selected or any(not r or r["reasons"] for r in selected):
                reject("Selected accrual is not eligible", "ACCRUAL_NOT_ELIGIBLE")
            if key is not None or any(any(r[k] != payload[k] for k in ("recipient_id", "recipient_category", "currency")) for r in selected):
                reject("Recipient, category or currency does not match the accrual", "SETTLEMENT_IDENTITY_MISMATCH")
            requested = amount(payload["amount_decimal"], payload["currency"], positive=True)
            if requested > sum_amounts(Decimal(r["available_decimal"]) for r in selected):
                reject("Settlement exceeds available balance", "INSUFFICIENT_COMMISSION_BALANCE")
        facts = _authorization_facts(tx, actor, action, payload, key)
        display = row or payload
        return {"authorization_token": _signer().dumps(facts), "expires_in": 300,
            "facts": {"settlement_id": facts["settlement_id"], "status": display.get("status", "AWAITING_APPROVAL"),
                "recipient_id": display.get("recipient_id"), "beneficiary_reference": display.get("recipient_id"),
                "currency": display.get("currency"), "amount_decimal": display.get("amount_decimal"),
                "lifecycle_version": display.get("lifecycle_version", 0)}}
    return atomic(store, run)


def _verify_authorization(tx, actor, action, payload, key=None):
    try:
        signed = _signer().loads(payload.get("authorization_token"), max_age=300)
    except (BadSignature, SignatureExpired, TypeError):
        reject("Authorization expired or invalid; refresh and confirm again", "STALE_SETTLEMENT_AUTHORIZATION")
    if signed != _authorization_facts(tx, actor, action, payload, key):
        reject("Authorization facts changed; refresh and confirm again", "STALE_SETTLEMENT_AUTHORIZATION")


def approve(store, actor, payload):
    strict(payload, ("idempotency_key", "accrual_entry_ids", "recipient_id", "recipient_category", "currency", "amount_decimal", "balance_token", "authorization_token"))
    def run(tx):
        authorize(tx, actor, payload["recipient_id"])
        key = identity("approval", text(payload["idempotency_key"], "idempotency_key"))
        entries = _lock(tx, payload["accrual_entry_ids"])
        repeated = _retry(tx, "commission_settlements", key, payload, actor)
        if repeated:
            return repeated
        _verify_authorization(tx, actor, "approval", payload)
        if any(any(r[k] != payload[k] for k in ("recipient_id", "recipient_category", "currency")) for r in entries):
            reject("Recipient, category or currency does not match the accrual", "SETTLEMENT_IDENTITY_MISMATCH")
        requested = amount(payload["amount_decimal"], payload["currency"], positive=True)
        report = _fresh(tx, payload["balance_token"])
        projected = {r["accrual_entry_id"]: r for r in report["entries"]}
        if any(projected[r["_id"]]["reasons"] for r in entries):
            reject("Selected accrual is not eligible: " + ", ".join(sorted({reason for r in entries for reason in projected[r["_id"]]["reasons"]})), "ACCRUAL_NOT_ELIGIBLE")
        available = sum_amounts(Decimal(projected[r["_id"]]["available_decimal"]) for r in entries)
        if requested > available:
            reject("Settlement exceeds available balance", "INSUFFICIENT_COMMISSION_BALANCE")
        allocations, remaining, now = [], requested, utcnow()
        for entry in sorted(entries, key=lambda r: (str(r.get("created_at")), r["_id"])):
            value = min(remaining, Decimal(projected[entry["_id"]]["available_decimal"]))
            if value:
                allocations.append({"accrual_entry_id": entry["_id"], "amount_decimal": str(value)})
                _append(tx, _movement(entry, "RESERVATION", key, value.copy_negate(), actor["_id"], now), actor, key)
                remaining = sum_amounts([remaining, value.copy_negate()])
        return tx.insert_one("commission_settlements", {"_id": key, "request_hash": digest(payload), "requested_by": actor["_id"],
            **{k: payload[k] for k in ("recipient_id", "recipient_category", "currency")}, "amount_decimal": str(requested),
            "allocations": allocations, "status": "PENDING_SETTLEMENT", "lifecycle_version": 1, "approved_by": actor["_id"], "approved_at": now})
    return atomic(store, run)


def settlement(store, key):
    def run(tx):
        row = tx.find_one("commission_settlements", {"_id": key})
        if not row:
            reject("Settlement not found", "SETTLEMENT_NOT_FOUND", 404)
        return {**row, "state_token": project(tx)["balance_token"]}
    return atomic(store, run)


def finish(store, actor, key, payload, *, cancel=False):
    strict(payload, ("idempotency_key", "state_token", "reason", "authorization_token") if cancel else
           ("idempotency_key", "state_token", "payment_reference", "payment_method", "payment_date", "authorization_token"))
    action = "cancel" if cancel else "payment"
    def run(tx):
        authorize(tx, actor)
        row = tx.find_one("commission_settlements", {"_id": key})
        if not row:
            reject("Settlement not found", "SETTLEMENT_NOT_FOUND", 404)
        authorize(tx, actor, row["recipient_id"])
        entries = _lock(tx, [r["accrual_entry_id"] for r in row["allocations"]])
        if row.get(action + "_key") == payload["idempotency_key"]:
            if row.get(action + "_hash") != digest(payload) or row.get(action + "_by") != actor["_id"]:
                reject("Idempotency key already used", "IDEMPOTENCY_CONFLICT")
            return row
        if row["status"] != "PENDING_SETTLEMENT":
            reject("Only a pending settlement can be completed or cancelled")
        _verify_authorization(tx, actor, action, payload, key)
        report = _fresh(tx, payload["state_token"])
        projected = {r["accrual_entry_id"]: r for r in report["entries"]}
        if not cancel and any(projected[e["_id"]]["reasons"] for e in entries):
            reject("Settlement eligibility changed; payment recording is blocked", "ACCRUAL_NOT_ELIGIBLE")
        now = utcnow()
        changes = {"status": "CANCELLED" if cancel else "SETTLED", action + "_key": payload["idempotency_key"],
                   action + "_hash": digest(payload), action + "_by": actor["_id"], action + "_at": now}
        if cancel:
            changes["cancel_reason"] = text(payload["reason"], "reason")
        else:
            reference = text(payload["payment_reference"], "payment_reference")
            method = text(payload["payment_method"], "payment_method")
            try:
                payment_date = datetime.fromisoformat(payload["payment_date"].replace("Z", "+00:00"))
                if _date(payment_date) > _date(now):
                    raise ValueError("Future payment")
            except (ValueError, TypeError, AttributeError):
                reject("Provide a valid nonfuture payment_date", "INVALID_SETTLEMENT", 422)
            ref_id = identity("payment-reference", reference.casefold())
            if tx.find_one("commission_payment_references", {"_id": ref_id}):
                reject("Payment reference has already been recorded", "DUPLICATE_PAYMENT_REFERENCE")
            tx.insert_one("commission_payment_references", {"_id": ref_id, "settlement_id": key, "reference": reference})
            changes.update(payment_reference=reference, payment_method=method, payment_date=_date(payment_date))
        by_id = {r["_id"]: r for r in entries}
        for allocation in row["allocations"]:
            entry = by_id[allocation["accrual_entry_id"]]
            value = amount(allocation["amount_decimal"], row["currency"], positive=True)
            _append(tx, _movement(entry, "RESERVATION_RELEASE", key, value, actor["_id"], now), actor, key)
            if not cancel:
                _append(tx, _movement(entry, "SETTLEMENT_DEBIT", key, value.copy_negate(), actor["_id"], now), actor, key)
        changes["lifecycle_version"] = row.get("lifecycle_version", 0) + 1
        result = tx.update_one("commission_settlements", {"_id": key, "status": row["status"],
            "lifecycle_version": row.get("lifecycle_version"), "updated_at": row.get("updated_at")}, changes)
        if not result:
            reject("Settlement changed during transition", "STALE_SETTLEMENT")
        return result
    return atomic(store, run)


def reverse(store, actor, payload):
    strict(payload, ("idempotency_key", "accrual_entry_id", "amount_decimal", "balance_token", "reason"))
    def run(tx):
        authorize(tx, actor)
        entry = _lock(tx, [payload["accrual_entry_id"]])[0]
        key = identity("reversal", text(payload["idempotency_key"], "idempotency_key"))
        repeated = _retry(tx, "commission_reversals", key, payload, actor)
        if repeated:
            return repeated
        parent = tx.find_one("incentives", {"_id": entry.get("source_incentive_id")}) or {}
        if parent.get("quote_allocation_revision") is not None:
            state = tx.find_one(STATES, {"_id": parent.get("quotation_id")}) or {}
            if not state.get("locked_at") or state.get("voided_at"):
                reject("Edit the quote allocation or cancel the Order before it locks", "QUOTE_ALLOCATION_UNLOCKED")
        report = _fresh(tx, payload["balance_token"])
        projected = next(r for r in report["entries"] if r["accrual_entry_id"] == entry["_id"])
        if set(projected["reasons"]) & {"UNVERIFIED_ACCRUAL", "INVALID_SOURCE_REFERENCE", "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY", "INVALID_ACCRUAL_AMOUNT"}:
            reject("Source facts require review before reversal")
        value = amount(payload["amount_decimal"], entry["currency"], positive=True)
        remaining = sum_amounts([Decimal(projected["accrued_decimal"]), Decimal(projected["reversed_decimal"]).copy_negate()])
        if value > remaining:
            reject("Reversal exceeds remaining reversible amount", "EXCESSIVE_REVERSAL")
        if Decimal(projected["pending_decimal"]) and value > Decimal(projected["available_decimal"]):
            reject("Cancel pending settlements before reversing reserved money", "PENDING_SETTLEMENT_CONFLICT")
        new_remaining = sum_amounts([remaining, value.copy_negate()])
        recovery = max(ZERO, sum_amounts([Decimal(projected["settled_decimal"]), new_remaining.copy_negate()]))
        delta = sum_amounts([recovery, Decimal(projected["recovery_decimal"]).copy_negate()])
        now = utcnow()
        record = {"_id": key, "request_hash": digest(payload), "requested_by": actor["_id"], "accrual_entry_id": entry["_id"],
            "amount_decimal": str(value), "recovery_decimal": str(delta), "reason": text(payload["reason"], "reason"),
            "created_by": actor["_id"], "created_at": now,
            "related_settlement_ids": [r["_id"] for r in _all(tx, "commission_settlements") if r.get("status") == "SETTLED" and any(a["accrual_entry_id"] == entry["_id"] for a in r["allocations"])]}
        _append(tx, _movement(entry, "ACCRUAL_REVERSAL", key, value.copy_negate(), actor["_id"], now), actor, key)
        if delta:
            _append(tx, _movement(entry, "RECOVERY_OBLIGATION", key, delta, actor["_id"], now), actor, key)
        return tx.insert_one("commission_reversals", record)
    return atomic(store, run)


def require_reversed(store, parents, *, order_id=None):
    """Cancellation/refund never erases economic liability or pending reservations."""
    parent_ids = {p["_id"] for p in parents}
    references = {str(p.get("order_id") or p.get("oc_id")) for p in parents if p.get("order_id") or p.get("oc_id")}
    if order_id:
        references.add(str(order_id))
    if references:
        rows, total = store.list("incentive_allocations", {"$or": [{field: ref} for field in ("order_id", "oc_id") for ref in references]}, limit=100_000)
        if total > len(rows) or any(r.get("incentive_id") not in parent_ids for r in rows):
            reject("Orphan or incomplete allocation history requires review before archive", "FINANCIAL_RECORD_REVIEW_REQUIRED")
    if any(p.get("commission_ledger_version") != 1 for p in parents):
        reject("Historical liability and payment evidence require review before archive", "FINANCIAL_RECORD_REVIEW_REQUIRED")
    managed = {p["_id"] for p in parents if p.get("commission_ledger_version") == 1}
    if not managed:
        return
    for parent in parents:
        if parent["_id"] in managed:
            allocations = validate_allocations(store, parent)
            if not expected_entries(parent):
                # Empty is safe only when the authoritative calculation,
                # allocation set AND ledger publication are verified empty.
                source = store.find_one("orders", {"_id": parent.get("source_order_id")})
                final = store.find_one("order_confirmations", {"_id": parent.get("final_oc_id")})
                if (not source or not final or source.get("final_oc_id") != final["_id"]
                        or final.get("source_order_id") != source["_id"]
                        or parent.get("order_id") != final["_id"]
                        or any(row.get("commission_publication_id") != parent.get("commission_publication_id")
                            or row.get("commission_ledger_version") != 1
                            or row.get("commission_publication_state") != "PUBLISHED" for row in (parent, source, final))):
                    reject("Empty publication source references require review", "COMMISSION_ADJUSTMENT_REQUIRED")
                try:
                    unknown = (parent.get("customer_incentive_enabled_snapshot") is not False
                        or decimal_value(parent.get("customer_incentive_amount_snapshot"), "Customer liability") != 0
                        or decimal_value(parent.get("gross_incentive_amount"), "Internal liability mirror") != 0
                        or any(str(row.get("status", "")).upper() == "PAID"
                        or any(decimal_value(row.get(k), k) != 0 for k in ("paid_amount", "credit_note_deduction"))
                        or any(row.get(k) for k in ("payout_id", "payout_batch_id", "payout_reference", "payout_transaction_id"))
                        for row in (parent, *allocations)))
                except CalculationError:
                    unknown = True
                if (unknown or store.count("credit_notes", {"order_id": parent.get("order_id"), "status": {"$ne": "VOID"}})
                        or store.count("incentive_adjustments", {"incentive_id": parent["_id"]})):
                    reject("Empty publication has unrepresented financial activity", "COMMISSION_ADJUSTMENT_REQUIRED")
    report = project(store)
    ids = {r["_id"] for r in _all(store, COLLECTION) if r.get("source_incentive_id") in managed and r.get("entry_type") in ACCRUAL_TYPES}
    if report["discrepancies"] or any(r["pending_decimal"] is None or r["accrued_decimal"] is None or r["reversed_decimal"] is None or Decimal(r["pending_decimal"]) != 0 or Decimal(r["accrued_decimal"]) != Decimal(r["reversed_decimal"])
            or set(r["reasons"]) & {"UNVERIFIED_ACCRUAL", "INVALID_SOURCE_REFERENCE", "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY"}
            for r in report["entries"] if r["accrual_entry_id"] in ids):
        reject("Explicitly reverse all source accruals and cancel pending settlements first", "COMMISSION_ADJUSTMENT_REQUIRED")
