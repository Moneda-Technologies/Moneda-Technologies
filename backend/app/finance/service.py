from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps
import hashlib
import json
import logging
from typing import Any

from app.repositories.store import utcnow
from app.finance.calculation import (
    CalculationError, ENGINE_VERSION, calculate_lines, customer_base,
    decimal_value, line_base, percentage, rounded, sum_amounts,
)
from app.finance.publication import atomic_creation
from app.services.business_logic import (
    customer_account_type,
    manager_snapshot,
    normalize_client_type,
    normalize_price_list_account_type,
    resolve_incentive_configuration, valid_manager,
    resolve_incentive_maximum,
    resolve_incentive_rate,
    IncentiveConfigurationValidationError,
    validate_customer_incentive_config,
)


INCENTIVE_ELIGIBLE_ROLES = frozenset({"admin", "manager_sales_admin", "user"})
INCENTIVE_PERCENTAGES = frozenset(index / 2 for index in range(0, 201))
# Incentives are configured against the product family/category, never against
# an individual product.  These IDs match the authoritative catalogue family
# IDs used by the products collection.
INCENTIVE_CATEGORIES = {
    "blankets": "Blanket",
    "mpacks": "Underpacking",
    "chemicals": "Chemical",
}
DEFAULT_INCENTIVE_PERCENTAGE = 0.0

PAYMENT_STATUS_AWAITING = "AWAITING SUPERADMIN CONFIRMATION"
PAYMENT_STATUS_CONFIRMED = "CONFIRMED"
PAYMENT_STATUS_REJECTED = "REJECTED"
PAYMENT_STATUS_VOIDED = "VOIDED"
PAYMENT_STATUS_DELETED = "DELETED"
PENDING_PAYMENT_STATUSES = frozenset({
    "PAYMENT RECORDED",
    "PENDING CONFIRMATION",
    "PENDING_CONFIRMATION",
    "AWAITING BANK CONFIRMATION",
    PAYMENT_STATUS_AWAITING,
})

def is_voided_or_deleted_payment(payment: dict[str, Any]) -> bool:
    return normalized_payment_status(payment.get("status")) in {PAYMENT_STATUS_VOIDED, PAYMENT_STATUS_DELETED}


class IncentiveConfigurationError(ValueError):
    """Raised when a salesperson has no valid rate for an OC category."""

    def __init__(self, category_id: str, category_name: str | None = None, product_name: str | None = None, *, message: str | None = None):
        self.category_id = category_id
        self.category_name = category_name or INCENTIVE_CATEGORIES.get(category_id, category_id)
        # Keep product_id/product_name aliases for older API clients and audit
        # consumers, while the validation message is category-specific.
        self.product_id = category_id
        self.product_name = product_name or self.category_name
        super().__init__(message or f"Configure an incentive percentage for the {self.category_name} category before creating the Order Confirmation")


def _calculation_errors(function):
    """Expose calculation failures through the existing OC preflight error contract."""
    @wraps(function)
    def checked(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except (CalculationError, IncentiveConfigurationValidationError) as exc:
            raise IncentiveConfigurationError("calculation", message=str(exc)) from exc
    return checked


class CustomerIncentiveConfigurationError(IncentiveConfigurationError):
    """Raised when an enabled customer's incentive snapshot is incomplete."""

    def __init__(self, message: str):
        self.category_id = "customer"
        self.category_name = "Customer incentive"
        self.product_id = "customer"
        self.product_name = "Customer incentive"
        ValueError.__init__(self, message)


def money(value: Any) -> float:
    try:
        return float(Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError):
        return 0.0


def normalized_payment_status(value: Any) -> str:
    return " ".join(str(value or "").strip().upper().replace("_", " ").split())


def is_confirmed_payment(payment: dict[str, Any]) -> bool:
    return normalized_payment_status(payment.get("status")) == PAYMENT_STATUS_CONFIRMED


def payment_amount(payment: dict[str, Any]) -> float:
    return money(payment.get("amount", payment.get("payment_amount")))


def incentive_transaction_id(incentive: dict[str, Any] | None) -> str:
    """Return the immutable OC/order reference used by an incentive snapshot."""
    row = incentive or {}
    return str(row.get("order_id") or row.get("oc_id") or "").strip()


PAYOUT_REFERENCE_FIELDS = ("payout_id", "payout_batch_id", "payout_reference", "payout_transaction_id")


def has_payout_link(row: dict[str, Any]) -> bool:
    """Return whether a financial row is attached to a payout/audit batch."""
    return any(row.get(field) for field in PAYOUT_REFERENCE_FIELDS)


def linked_records_for_order(store: Any, collection: str, order_id: str) -> list[dict[str, Any]]:
    """Load all records linked through either the modern or legacy OC field."""
    order_id = str(order_id or "").strip()
    if not order_id:
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for field in ("order_id", "oc_id"):
        linked, _ = store.list(collection, {field: order_id}, limit=100_000)
        for row in linked:
            key = str(row.get("_id") or "")
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            rows.append(row)
    return rows


def _safe_due_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except (TypeError, ValueError):
        return None


def payment_rollup(order: dict[str, Any], payments: list[dict[str, Any]], *, strict_currency: bool = False) -> dict[str, Any]:
    """Calculate invoice state from confirmed bank receipts only.

    Recorded, awaiting, and rejected payments are deliberately excluded from
    paid totals and customer credit. This is the authoritative payment state
    machine used by both Banking and Order Confirmation views.
    """
    from app.finance.receipt_policy import invoice_eur, is_legacy_zero_confirmed_receipt, receipt_eur
    confirmed = [row for row in payments if is_confirmed_payment(row) and not is_legacy_zero_confirmed_receipt(row)]
    invoice_amount = invoice_eur(order, strict_currency=strict_currency)
    confirmed_received = sum_amounts(receipt_eur(row, strict_currency=strict_currency) for row in confirmed)
    remaining_balance = max(sum_amounts([invoice_amount, confirmed_received.copy_negate()]), Decimal(0))
    customer_credit = max(sum_amounts([confirmed_received, invoice_amount.copy_negate()]), Decimal(0))
    pending_count = sum(1 for row in payments if normalized_payment_status(row.get("status")) in {
        normalized_payment_status(status) for status in PENDING_PAYMENT_STATUSES
    })
    due_date = _safe_due_date(order.get("due_date"))
    overdue = bool(due_date and due_date < datetime.now(timezone.utc).date() and remaining_balance > 0)

    if invoice_amount > 0 and confirmed_received >= invoice_amount:
        invoice_status = "PAID"
    elif confirmed_received > 0:
        invoice_status = "OVERDUE" if overdue else "PARTIALLY_PAID"
    elif pending_count:
        # An OC with a payment under review remains pending until a privileged
        # confirmation changes the confirmed receipt total.
        invoice_status = "PENDING"
    else:
        invoice_status = "OVERDUE" if overdue else "PENDING"

    return {
        "invoice_amount": float(invoice_amount),
        "confirmed_received": float(confirmed_received),
        "total_confirmed_payments": float(confirmed_received),
        "remaining_balance": float(remaining_balance),
        "balance": float(remaining_balance),
        "customer_credit": float(customer_credit),
        "comparison_currency": "EUR",
        "invoice_amount_decimal": str(invoice_amount), "confirmed_received_decimal": str(confirmed_received),
        "remaining_balance_decimal": str(remaining_balance), "customer_credit_decimal": str(customer_credit),
        "pending_payment_count": pending_count,
        "invoice_status": invoice_status,
        "payment_status": invoice_status,
    }


def payment_read_summary(order: dict[str, Any], payments: list[dict[str, Any]], *, strict_currency: bool = False) -> dict[str, Any]:
    """Non-authoritative display projection; command validation stays strict.

    Historical invoice/receipt evidence can require review without making the
    commercial record unreadable. Never substitute zero or persisted rollup
    mirrors for unavailable authoritative amounts.
    """
    from app.finance.publication import PublicationError
    try:
        result = payment_rollup(order, payments, strict_currency=strict_currency)
        result["payment_review"] = None
        return result
    except PublicationError as exc:
        if exc.code not in {"INVOICE_CURRENCY_REVIEW_REQUIRED", "RECEIPT_CURRENCY_OR_AMOUNT_INVALID"}:
            raise
        return {
            **{key: None for key in (
                "invoice_amount", "confirmed_received", "total_confirmed_payments",
                "remaining_balance", "balance", "customer_credit", "comparison_currency",
                "invoice_amount_decimal", "confirmed_received_decimal",
                "remaining_balance_decimal", "customer_credit_decimal")},
            "pending_payment_count": sum(normalized_payment_status(row.get("status")) in {
                normalized_payment_status(status) for status in PENDING_PAYMENT_STATUSES
            } for row in payments),
            "invoice_status": "REVIEW_REQUIRED", "payment_status": "REVIEW_REQUIRED",
            "payment_review": {"code": exc.code, "reason": str(exc)},
        }


def sync_order_payment_state(store: Any, order_id: str, *, allow_unverified_cleanup: bool = False) -> dict[str, Any] | None:
    order = store.find_one("orders", {"_id": order_id})
    if not order:
        order = store.find_one("order_confirmations", {"_id": order_id})
    if not order:
        return None
    from app.finance.receipt_policy import terminal_order
    if terminal_order(order):
        return order  # A rollup is never an implicit terminal-state reopening.
    ids = {str(order_id)}
    if order.get("source_order_id"):
        ids.add(str(order.get("source_order_id")))
    payments, _ = store.list("payments", {"$or": [{"order_id": value} for value in ids] + [{"oc_id": value} for value in ids]}, limit=100_000)
    from app.finance.publication import PublicationError
    try:
        rollup = payment_rollup(order, payments, strict_currency=True)
    except PublicationError:
        if not allow_unverified_cleanup:
            raise
        # Voiding/deleting historical receipts is not a payment/finalization
        # decision. Preserve unknown order facts instead of assigning units or
        # promoting its state; confirmation and publication remain strict.
        return order
    order_changes = {
        "payment_status": rollup["payment_status"],
        "confirmed_received": rollup["confirmed_received"],
        "total_confirmed_payments": rollup["total_confirmed_payments"],
        "remaining_balance": rollup["remaining_balance"],
        "customer_credit": rollup["customer_credit"],
        "pending_payment_count": rollup["pending_payment_count"],
        "financial_locked": rollup["payment_status"] == "PAID",
    }
    # Working Orders remain editable after a receipt is confirmed; only the
    # final OC is immutable. Payment state is derived here rather than from a
    # client status field so every payment path follows the same transitions.
    if str(order.get("record_type") or "").upper() == "ORDER" and not order.get("finalized"):
        terms = str(order.get("payment_terms") or "Advance").strip()
        if terms == "Advance":
            if rollup["invoice_status"] == "PAID":
                order_changes.update({
                    "payment_workflow_state": "PAYMENT_CONFIRMED",
                    "lifecycle_state": "READY_TO_FINALIZE",
                    "order_status": "READY_TO_FINALIZE",
                    "status": "Ready to Finalize",
                })
            elif rollup["pending_payment_count"]:
                order_changes.update({
                    "payment_workflow_state": "PAYMENT_RECORDED",
                    "lifecycle_state": "PAYMENT_RECORDED",
                    "order_status": "PAYMENT_RECORDED",
                    "status": "Payment Recorded",
                })
            else:
                order_changes.update({
                    "payment_workflow_state": "AWAITING_PAYMENT",
                    "lifecycle_state": "AWAITING_PAYMENT",
                    "order_status": "AWAITING_PAYMENT",
                    "status": "Awaiting Payment",
                })
        elif order.get("materials_ready_for_dispatch"):
            order_changes.update({
                "lifecycle_state": "READY_FOR_DISPATCH",
                "order_status": "READY_FOR_DISPATCH",
                "status": "Ready for Dispatch",
            })
        else:
            order_changes.update({
                "lifecycle_state": "WORKING",
                "order_status": "WORKING",
                "status": "Working",
            })
    target_collection = "orders" if store.find_one("orders", {"_id": order_id}) else "order_confirmations"
    updated = store.update_one(target_collection, {"_id": order_id}, order_changes) or {**order, **order_changes}
    # A final OC owns an immutable snapshot, but its live payment rollup must
    # stay in sync with the working Order that carries post-finalization bank
    # receipts.  Never rewrite its commercial lines or incentive snapshots.
    final_id = str(order.get("final_oc_id") or "")
    if final_id:
        store.update_one("order_confirmations", {"_id": final_id}, order_changes)
    final_rows, _ = store.list("order_confirmations", {"source_order_id": order_id}, limit=10)
    for final_row in final_rows:
        store.update_one("order_confirmations", {"_id": final_row.get("_id")}, order_changes)
    # Converted working Orders and final OCs must not mutate their source
    # quotation. Keep the mirror only for legacy order records.
    if order.get("quotation_id") and str(order.get("record_type") or "").upper() not in {"ORDER", "ORDER_CONFIRMATION"}:
        store.update_one("quotations", {"_id": order.get("quotation_id")}, {
            "payment_status": rollup["payment_status"],
            "confirmed_received": rollup["confirmed_received"],
            "remaining_balance": rollup["remaining_balance"],
            "customer_credit": rollup["customer_credit"],
            "financial_locked": rollup["payment_status"] == "PAID",
        })
    return updated


@atomic_creation
def cancel_unpaid_incentives_for_order(store: Any, order_id: str, *, actor_id: str | None = None, reason: str = "Order Confirmation deleted") -> dict[str, int]:
    """Invalidate unpaid incentive snapshots when their OC is deleted.

    The financial snapshot and allocation rows are retained for audit.  Paid
    rows are deliberately not rewritten; callers must decide whether a paid
    incentive makes the OC irreversible under their business policy.
    """
    now = utcnow()
    incentives = linked_records_for_order(store, "incentives", order_id)
    managed_sources = store.list("incentives", {"source_order_id": order_id, "commission_ledger_version": 1}, limit=100_000)[0]
    incentives = list({row["_id"]: row for row in [*incentives, *managed_sources]}.values())
    from app.finance.settlements import require_reversed
    require_reversed(store, incentives, order_id=order_id)
    if any(row.get("commission_ledger_version") == 1 for row in incentives):
        from app.finance.publication import lock_source
        lock_source(store, order_id)
    cancelled = 0
    paid = 0
    allocations_cancelled = 0
    for incentive in incentives:
        status = normalized_payment_status(incentive.get("status"))
        if status == "PAID" or money(incentive.get("paid_amount")) > 0 or has_payout_link(incentive):
            paid += 1
            continue
        if status == "CANCELLED":
            continue
        store.update_one("incentives", {"_id": incentive.get("_id")}, {
            "status": "CANCELLED", "cancelled_at": now, "cancelled_by": actor_id,
            "cancelled_reason": reason, "updated_at": now,
            "financial_locked": True,
        })
        allocations, _ = store.list("incentive_allocations", {"incentive_id": incentive.get("_id")}, limit=100_000)
        for allocation in allocations:
            if (
                normalized_payment_status(allocation.get("status")) not in {"PAID", "CANCELLED"}
                and money(allocation.get("paid_amount")) <= 0
                and not has_payout_link(allocation)
            ):
                store.update_one("incentive_allocations", {"_id": allocation.get("_id")}, {
                    "status": "CANCELLED", "cancelled_at": now, "cancelled_by": actor_id,
                    "cancelled_reason": reason,
                })
                allocations_cancelled += 1
        cancelled += 1
    # Older records may have an allocation without a parent incentive, or an
    # allocation that only retained the legacy OC field.  Cancel those unpaid
    # rows too so deleting an OC cannot leave a live payable allocation behind.
    linked_allocations = linked_records_for_order(store, "incentive_allocations", order_id)
    for allocation in linked_allocations:
        status = normalized_payment_status(allocation.get("status"))
        has_paid_amount = money(allocation.get("paid_amount")) > 0
        if status in {"PAID", "CANCELLED"} or has_paid_amount or has_payout_link(allocation):
            continue
        store.update_one("incentive_allocations", {"_id": allocation.get("_id")}, {
            "status": "CANCELLED", "cancelled_at": now, "cancelled_by": actor_id,
            "cancelled_reason": reason,
        })
        allocations_cancelled += 1
    return {"cancelled": cancelled, "paid": paid, "allocations_cancelled": allocations_cancelled}


class _StartupPaymentPlan:
    """Private write capture for receipt repair; never writes through to storage.

    Planned fields do not change the identity/reference queries used by sync.
    Reusing sync here keeps its existing rollup and mirror rules authoritative.
    """
    def __init__(self, store):
        self.store = store
        self.updates = {}

    def _project(self, collection, row):
        return {**row, **self.updates.get((collection, row["_id"]), {})} if row else None

    def find_one(self, collection, query):
        return self._project(collection, self.store.find_one(collection, query))

    def list(self, collection, query=None, **kwargs):
        from app.finance.publication import PublicationError
        rows, total = self.store.list(collection, query, **kwargs)
        if query and total > len(rows):
            raise PublicationError("Startup receipt repair cannot use a truncated relationship set; review required",
                                   409, "STARTUP_PAYMENT_REPAIR_REVIEW_REQUIRED")
        return [self._project(collection, row) for row in rows], total

    def update_one(self, collection, query, changes):
        from app.finance.publication import PublicationError
        row = self.find_one(collection, query)
        if set(query) != {"_id"} or not row:
            raise PublicationError("Startup receipt repair target is missing; review required",
                                   409, "STARTUP_PAYMENT_REPAIR_REVIEW_REQUIRED")
        changed = {key: value for key, value in changes.items() if key not in row or row[key] != value}
        if changed:
            previous = self.updates.get((collection, row["_id"]), {})
            if any(key in previous and previous[key] != value for key, value in changed.items()):
                raise PublicationError("Startup receipt repair has conflicting mirror values; review required",
                                       409, "STARTUP_PAYMENT_REPAIR_REVIEW_REQUIRED")
            self.updates.setdefault((collection, row["_id"]), {}).update(changed)
        return {**row, **changes}


def _preflight_payment_repair(store):
    """Validate the complete proposed batch without changing receipt/history data."""
    from app.finance.publication import PublicationError, source_order
    from app.finance.receipt_policy import is_legacy_zero_confirmed_receipt, receipt_eur, terminal_order
    from app.repositories.store import ensure_utc

    def invalid():
        raise PublicationError("Startup receipt repair has ambiguous source or confirmation evidence; review required",
                               409, "STARTUP_PAYMENT_REPAIR_REVIEW_REQUIRED")

    plan = _StartupPaymentPlan(store)
    repaired, page = 0, 1
    order_ids, sources = set(), set()
    now = utcnow()
    while True:
        rows, total = store.list("payments", page=page, limit=1000, sort="_id", direction=1)
        for row in rows:
            references = [str(row[k]) for k in ("order_id", "oc_id") if row.get(k)]
            if not references:
                invalid()
            resolved = [source_order(store, reference) for reference in references]
            roots = [source or final for source, final in resolved]
            if any(root is None for root in roots) or len({root["_id"] for root in roots}) != 1:
                invalid()
            parents = [parent for pair in resolved for parent in pair if parent]
            for parent in list(parents):
                if parent.get("final_oc_id"):
                    final = store.find_one("order_confirmations", {"_id": parent["final_oc_id"]})
                    if not final or final.get("source_order_id") != parent["_id"]:
                        invalid()
                    parents.append(final)
            if any(row.get("customer_id") and row["customer_id"] != (
                    parent.get("customer_id") or parent.get("customer_company_id") or parent.get("company_id")) for parent in parents):
                invalid()
            order_ids.add(references[0])
            sources.add(roots[0]["_id"])
            if is_legacy_zero_confirmed_receipt(row):
                logging.getLogger(__name__).warning(
                    "receipt_repair legacy_zero_confirmed_ignored payment_id=%s source_order_id=%s",
                    row["_id"], roots[0]["_id"],
                )
            if normalized_payment_status(row.get("status")) != "PAID":
                continue
            if any(terminal_order(parent) for parent in parents):
                invalid()
            if not isinstance(row.get("audit", []), list) or any(not isinstance(entry, dict) for entry in row.get("audit", [])):
                invalid()
            confirmed_at, actor = row.get("confirmed_at"), row.get("confirmed_by_user_id")
            confirmed = confirmed_at is not None or actor is not None
            if confirmed and (ensure_utc(confirmed_at) is None or not isinstance(actor, str) or not actor.strip()):
                invalid()
            # An unconfirmed legacy receipt may retain unknown currency while
            # returning to review. It never contributes to confirmed money.
            receipt_eur(row, strict_currency=confirmed)
            plan.update_one("payments", {"_id": row["_id"]}, {
                "status": PAYMENT_STATUS_CONFIRMED if confirmed else PAYMENT_STATUS_AWAITING,
                "submitted_at": row.get("submitted_at") or row.get("created_at") or now,
                "audit": [*(row.get("audit") or []), {
                    "action": "payment_state_repaired", "from": "PAID",
                    "to": PAYMENT_STATUS_CONFIRMED if confirmed else PAYMENT_STATUS_AWAITING, "at": now,
                }],
            })
            repaired += 1
        if page * 1000 >= total:
            break
        if not rows:
            invalid()
        page += 1
    for order_id in sorted(order_ids):
        sync_order_payment_state(plan, order_id)
    return plan, sources, {"payments": repaired, "orders": len(order_ids)}


def repair_payment_states(store: Any, *, progress=None) -> dict[str, int]:
    """Preflight all receipt/rollup repairs, then commit the complete batch once.

    No source lock or financial write precedes validation. Unsupported atomic
    storage and any validation/write failure abort rather than partly repair.
    """
    from app.finance.publication import PublicationError, atomic, lock_source

    # A read-only/no-op startup needs no mutation transaction. A real repair
    # must rebuild/validate its plan inside the atomic snapshot before writes.
    notify = progress or (lambda *a, **kw: None)
    notify("preflight", mutation_began=False, mutation_confirmed=False, outcome_uncertain=False)
    preview, _, result = _preflight_payment_repair(store)
    if not preview.updates:
        notify("noop", mutation_began=False, mutation_confirmed=False, outcome_uncertain=False)
        return result

    mutated = [False]
    def run(tx):
        mutated[0] = False
        notify("transaction_preflight", mutation_began=False, mutation_confirmed=False, outcome_uncertain=False)
        plan, sources, result = _preflight_payment_repair(tx)
        if plan.updates:
            mutated[0] = True
            notify("apply", mutation_began=True, mutation_confirmed=None, outcome_uncertain=True)
            for source_id in sorted(sources):
                lock_source(tx, source_id)
            for (collection, key), changes in plan.updates.items():
                if not tx.update_one(collection, {"_id": key}, changes):
                    raise PublicationError("Startup receipt repair target changed; no repair committed",
                                           409, "STARTUP_PAYMENT_REPAIR_REVIEW_REQUIRED")
        return result

    result = atomic(store, run)
    notify("committed" if mutated[0] else "noop", mutation_began=mutated[0], mutation_confirmed=mutated[0], outcome_uncertain=False)
    return result


def incentive_rate_for_user(user: dict[str, Any] | None) -> float:
    """Return the configured salesperson rate, constrained to the business range."""
    if str((user or {}).get("role_id") or "") not in INCENTIVE_ELIGIBLE_ROLES:
        return 0.0
    try:
        rate = float((user or {}).get("incentive_percentage") or 0)
    except (TypeError, ValueError):
        return 0.0
    return rate if rate in INCENTIVE_PERCENTAGES else 0.0


def incentive_rate_for_category(user: dict[str, Any] | None, category_id: str, *, allow_legacy: bool = True) -> float | None:
    """Resolve the configured rate for a user's product category."""
    user = user or {}
    if str(user.get("role_id") or "") not in INCENTIVE_ELIGIBLE_ROLES:
        return 0.0
    rates = user.get("incentive_rates")
    if isinstance(rates, dict) and category_id in rates:
        try:
            rate = float(rates[category_id])
        except (TypeError, ValueError):
            return None
        return rate if rate in INCENTIVE_PERCENTAGES else None
    if allow_legacy and "incentive_rates" not in user and "incentive_percentage" in user:
        # Compatibility for accounts created before the product matrix was
        # introduced. A zero/invalid legacy value means no configuration, not
        # an implicit zero-rate incentive.
        legacy_rate = incentive_rate_for_user(user)
        return legacy_rate if legacy_rate in INCENTIVE_PERCENTAGES else None
    return None


def incentive_rate_for_product(user: dict[str, Any] | None, product_id: str, *, allow_legacy: bool = True) -> float | None:
    """Compatibility wrapper; callers should resolve a product's category first."""
    return incentive_rate_for_category(user, product_id, allow_legacy=allow_legacy)


def _recipient_snapshot(recipient: dict[str, Any] | None) -> dict[str, Any]:
    recipient = recipient or {}
    return {
        "_id": recipient.get("_id"),
        "name": recipient.get("name"),
        "email": recipient.get("email"),
        "role_id": recipient.get("role_id"),
    }


@_calculation_errors
def build_incentive_lines(
    store: Any,
    order: dict[str, Any],
    recipient: dict[str, Any] | None,
    *,
    allocation_type: str = "creator",
    recipient_type: str | None = None,
    quote_rates: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Create immutable category/rate snapshots for one incentive recipient."""
    if not recipient or not recipient.get("_id"):
        raise CalculationError("Missing commission recipient")
    lines = order.get("products_snapshot") or order.get("lines") or []
    if not isinstance(lines, list) or not lines:
        raise CalculationError("Missing commission product lines")
    snapshots: list[dict[str, Any]] = []
    inputs: list[dict[str, Any]] = []
    calculated_at = utcnow()
    for index, line in enumerate(lines):
        if not isinstance(line, dict):
            raise CalculationError("Invalid commission product line")
        product_id = str(line.get("product_id") or line.get("sku") or "").strip()
        product = store.find_one("products", {"_id": product_id}) if product_id else None
        product_name = str(line.get("product_name") or (product or {}).get("name") or product_id or f"Product {index + 1}")
        category_id = str(line.get("category_id") or line.get("category") or (product or {}).get("category_id") or "").strip().lower()
        category_id = {"blanket": "blankets", "underpacking": "mpacks", "chemical": "chemicals"}.get(category_id, category_id)
        # Historical snapshots are returned unchanged before this calculation
        # path. New calculations must identify every commissioned category.
        if not category_id:
            if product:
                raise IncentiveConfigurationError("unknown", "product category", product_name)
            raise CalculationError("Missing commission product category")
        if category_id not in INCENTIVE_CATEGORIES:
            raise IncentiveConfigurationError(category_id, category_id, product_name)
        resolved = resolve_incentive_configuration(
            store, recipient=recipient, client_type=order.get("client_type_at_creation"),
            category_id=category_id, customer_id=order.get("customer_id"),
            product_id=product_id, allocation_type=allocation_type, strict=True,
            commission_employee_id=order.get("created_by_user_id"),
            include_explicit_maximum=quote_rates is not None and category_id in quote_rates,
        )
        status = str(resolved.get("status") or "NOT_CONFIGURED").upper()
        configured_rate = resolved.get("rate")
        if quote_rates is not None and category_id in quote_rates:
            override = percentage(quote_rates[category_id])
            ceiling = resolved.get("explicit_maximum_rate")
            if ceiling is None and status == "NOT_CONFIGURED":
                ceiling = resolve_incentive_maximum(
                    store, recipient=recipient, client_type=order.get("client_type_at_creation"),
                    category_id=category_id, customer_id=order.get("customer_id"),
                    product_id=product_id, allocation_type=allocation_type, strict=True,
                )
            if override and (status == "DISABLED" or not resolved.get("eligible")):
                raise CalculationError(f"Commission is disabled for recipient {recipient['_id']} / {category_id}")
            if ceiling is not None and override > percentage(ceiling):
                raise CalculationError(f"Quote rate exceeds the configured maximum for {category_id}")
            status = "ENABLED" if override else "DISABLED"
            configured_rate = str(override)
            resolved = {**resolved, "status": status, "rate": configured_rate,
                        "source": "QUOTE_ALLOCATION", "maximum_rate": ceiling}
        if status == "NOT_CONFIGURED" and allocation_type == "second_manager_override":
            continue
        if status not in {"ENABLED", "DISABLED"} or configured_rate is None:
            raise CalculationError(f"Missing commission configuration for recipient {recipient['_id']} / {category_id}")
        rate = percentage(configured_rate)
        eligible = status == "ENABLED" and rate > 0
        amount, base_source = line_base(order, line)
        base_type = resolved.get("incentive_base_type") or "OC_NET_AMOUNT"
        if base_type != "OC_NET_AMOUNT":
            raise CalculationError("Unsupported commission calculation basis; policy approval required")
        line_id = str(line.get("_id") or line.get("line_id") or line.get("item_id") or index)
        inputs.append({"line_id": line_id, "base": amount, "rate": rate})
        snapshots.append({
            "oc_line_id": line_id,
            "source_oc_line_id": line_id,
            "product_id": product_id or None,
            "product_name": product_name,
            "category_id": category_id,
            "category_name": INCENTIVE_CATEGORIES[category_id],
            "product_amount": float(amount),
            "product_amount_decimal": str(amount),
            "incentive_rate_snapshot": float(rate),
            "incentive_rate_decimal": str(rate),
            "incentive_currency_snapshot": "EUR",
            "incentive_base_source": base_source,
            "incentive_calculated_at": calculated_at,
            "calculation_engine_version": ENGINE_VERSION,
            "configuration_version_snapshot": hashlib.sha256(json.dumps(resolved, sort_keys=True, default=str).encode()).hexdigest(),
            "configuration_updated_at_snapshot": resolved.get("configuration_updated_at"),
            "incentive_eligible_snapshot": eligible,
            # These fields are immutable OC-time metadata.  They make the
            # source/ceiling explicit without ever recalculating history when
            # an administrator changes future configuration.
            "incentive_config_status": status,
            "incentive_config_source": resolved.get("source"),
            "incentive_rule_id": resolved.get("rule_id"),
            "maximum_rate_snapshot": resolved.get("maximum_rate"),
            "incentive_base_type_snapshot": resolved.get("incentive_base_type") or "OC_NET_AMOUNT",
            "effective_from_snapshot": resolved.get("effective_from"),
            "effective_to_snapshot": resolved.get("effective_to"),
            "allocation_type": allocation_type,
            "recipient_user_id": (recipient or {}).get("_id"),
            "recipient_role": str((recipient or {}).get("role_id") or "user"),
            "recipient_type": recipient_type or ("MANAGER" if str((recipient or {}).get("role_id") or "user") in {"manager", "manager_sales_admin"} else "USER"),
            "recipient_snapshot": _recipient_snapshot(recipient),
        })
    if not inputs and allocation_type == "second_manager_override":
        return []
    result = calculate_lines(inputs, "EUR")
    for snapshot, computed in zip(snapshots, result["lines"]):
        snapshot.update({"incentive_amount": float(computed["amount"]),
                         "incentive_amount_decimal": str(computed["amount"]),
                         "incentive_unrounded_amount_decimal": str(computed["unrounded_amount"]),
                         "incentive_rounding_snapshot": result["rounding_allocation"]})
    return snapshots


def manager_rate_for_category(store: Any, manager: dict[str, Any], client_type: str, category_id: str, customer_id: Any = None) -> float:
    value = resolve_incentive_rate(
        store, recipient=manager, client_type=client_type, category_id=category_id,
        customer_id=customer_id, allocation_type="manager_override", prefer_persisted_rules=True,
    )
    return float(value or 0.0)


@_calculation_errors
def build_internal_incentive_lines(
    store: Any,
    order: dict[str, Any],
    salesperson: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any] | None]:
    """Resolve creator and manager-team allocations from the OC creator snapshot.

    A salesperson assignment is commercial context, not proof of who created
    the OC.  Incentive ownership therefore starts with ``created_by_user_id``.
    """
    creator_id = order.get("created_by_user_id")
    creator = store.find_one("users", {"_id": creator_id}) if creator_id else salesperson
    if not creator or not creator.get("_id"):
        raise CalculationError("Missing commission creator; salesperson cannot replace a different creator")
    creator_role = str(order.get("created_by_role") or creator.get("role_id") or "").strip()
    creator_role = "manager_sales_admin" if creator_role == "manager" else creator_role
    if creator_role not in {"user", "manager_sales_admin", "admin", "superadmin"}:
        raise CalculationError("Unsupported commission creator role")
    manager = store.find_one("users", {"_id": order.get("manager_id_at_creation")}) if order.get("manager_id_at_creation") else None
    if order.get("manager_id_at_creation") and not manager:
        raise CalculationError("Connected commission manager no longer resolves")
    if manager and manager.get("_id") == creator.get("_id"):
        raise CalculationError("Duplicate creator/manager commission recipient")
    current_role = str(creator.get("role_id") or "").strip()
    current_role = "manager_sales_admin" if current_role == "manager" else current_role
    if creator_role != current_role:
        raise CalculationError("Creator role changed since the Order snapshot; rate policy approval required")

    if creator_role == "user":
        lines = build_incentive_lines(store, order, creator, allocation_type="creator", recipient_type="USER")
        if manager:
            manager_lines = build_incentive_lines(
                store, order, manager, allocation_type="manager_override", recipient_type="MANAGER",
            )
            for line in manager_lines:
                line["oc_line_id"] = f"{line.get('oc_line_id')}:manager-team"
            lines.extend(manager_lines)
        second_id = order.get("second_manager_id_at_creation")
        if second_id:
            second = valid_manager(store, second_id)
            if not second or second_id in {creator["_id"], (manager or {}).get("_id")}:
                raise CalculationError("Second commission manager is ineligible or duplicates another recipient")
            second_lines = build_incentive_lines(
                store, order, second, allocation_type="second_manager_override", recipient_type="MANAGER",
            )
            for line in second_lines:
                line["oc_line_id"] = f"{line['oc_line_id']}:second-manager-team"
            lines.extend(second_lines)
        return lines, creator, manager

    if creator_role == "manager_sales_admin":
        return (
            build_incentive_lines(store, order, creator, allocation_type="creator", recipient_type="MANAGER"),
            creator,
            manager,
        )

    # Admin/Superadmin conversions retain the OC and customer snapshot but do
    # not silently award an internal salesperson incentive to someone else.
    return [], creator, manager


@_calculation_errors
def freeze_customer_incentive(store: Any, order: dict[str, Any]) -> None:
    """Store the conversion defaults separately from client-facing order data."""
    from app.services.business_logic import customer_category_rates

    customer = store.find_one("customers", {"_id": order.get("customer_id")}) or {}
    values = {key: customer.get(key) for key in (
        "have_to_give_incentive", "incentive_bearer_name", "incentive_designation",
        "customer_incentive_percentage",
    )}
    values["customer_incentive_rates"] = customer_category_rates(customer)
    store.insert_one("order_customer_incentive_configs", {"_id": order["_id"], **values})


def customer_incentive_snapshot(store: Any, order: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve and validate the customer configuration at OC creation time."""
    customer_id = order.get("customer_id") or order.get("customer_company_id") or order.get("company_id")
    customer = store.find_one("customers", {"_id": customer_id}) if customer_id else None
    from app.services.business_logic import customer_category_rates

    customer = customer or {}
    source_id = order.get("source_order_id") or (order.get("_id") if order.get("quotation_id") else None)
    frozen = store.find_one("order_customer_incentive_configs", {"_id": source_id}) if source_id else None
    settings = frozen if frozen is not None else customer
    enabled = settings.get("have_to_give_incentive", False)
    if not enabled:
        return None
    lines = order.get("lines") or order.get("products_snapshot") or []
    rates = customer_category_rates(settings)
    category_mode = bool(lines) or "customer_incentive_rates" in settings
    config, error = validate_customer_incentive_config(
        enabled, settings.get("incentive_bearer_name"), settings.get("incentive_designation"),
        settings.get("customer_incentive_percentage"), rates if category_mode else None,
    )
    if error or not config:
        raise CustomerIncentiveConfigurationError(error or "Customer incentive configuration is invalid")
    breakdown = []
    if category_mode:
        bases = dict.fromkeys(INCENTIVE_CATEGORIES, Decimal(0))
        for line in lines:
            product = store.find_one("products", {"_id": line["product_id"]}) if line.get("product_id") else None
            category = str(line.get("category_id") or line.get("category") or (product or {}).get("category_id") or "").strip().lower()
            category = {"blanket": "blankets", "underpacking": "mpacks", "chemical": "chemicals"}.get(category, category)
            if category in bases:
                bases[category] += line_base(order, line)[0]
        for category, base in bases.items():
            rate = config["customer_incentive_rates"].get(category)
            if base and rate is None:
                raise CustomerIncentiveConfigurationError(f"Customer incentive rate missing for {INCENTIVE_CATEGORIES[category]}")
            amount = calculate_lines([{"line_id": category, "base": base, "rate": rate}], "EUR")["total"] if rate is not None else None
            breakdown.append({"category_id": category, "category": INCENTIVE_CATEGORIES[category],
                              "base": str(base), "rate": str(rate) if rate is not None else None,
                              "amount": str(amount) if amount is not None else None})
        base = sum(bases.values(), Decimal(0))
        total = sum_amounts(row["amount"] for row in breakdown if row["amount"] is not None)
        rate, base_source = None, "eligible_product_categories"
    else:
        rate = percentage(settings.get("customer_incentive_percentage"))
        base, base_source = customer_base(order)
        total = calculate_lines([{"line_id": "customer-incentive", "base": base, "rate": rate}], "EUR")["total"]
    customer_snapshot = order.get("customer_snapshot") or order.get("customer_company_snapshot") or order.get("company_snapshot") or {}
    explicit_account_type = order.get("account_type_at_creation") or customer.get("account_type")
    if explicit_account_type:
        customer_type_snapshot = normalize_price_list_account_type(explicit_account_type, fallback="DISTRIBUTOR") or "DISTRIBUTOR"
    else:
        # Legacy records used client_type directly and may contain CUSTOMER;
        # preserve that historical vocabulary when no canonical account_type
        # snapshot exists instead of silently converting it to Distributor.
        raw_client_type = str(order.get("client_type_at_creation") or customer.get("client_type") or "").strip().upper()
        customer_type_snapshot = "CUSTOMER" if raw_client_type == "CUSTOMER" else (customer_account_type(customer) or "DISTRIBUTOR")
    return {
        "customer_id": customer_id,
        "customer_name_snapshot": customer_snapshot.get("company_name") or customer_snapshot.get("name") or customer.get("company_name") or customer.get("name"),
        "customer_type_snapshot": customer_type_snapshot,
        "enabled_snapshot": True,
        "bearer_name_snapshot": config["incentive_bearer_name"],
        "designation_snapshot": config["incentive_designation"],
        "percentage_snapshot": float(rate) if rate is not None else None,
        "category_breakdown": breakdown,
        "base_amount_eur": float(base),
        "base_amount_decimal": str(base),
        "amount_eur": float(total),
        "amount_decimal": str(total),
        "base_source": base_source,
        "calculated_at": utcnow(),
        "configuration_version": hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest(),
    }


@_calculation_errors
@atomic_creation
def create_incentive_for_order(store: Any, order: dict[str, Any], salesperson: dict[str, Any] | None, *, quote_allocation=None) -> dict[str, Any]:
    """Create the one immutable rate snapshot associated with an OC."""
    # Conversion requests can be retried after a network timeout.  The order
    # identifier is the natural idempotency key for its incentive snapshot;
    # never create a second incentive for the same Order Confirmation.
    order_id = order.get("_id")
    existing = store.find_one(
        "incentives",
        {"$or": [{"order_id": order_id}, {"oc_id": order_id}]},
    ) if order_id else None
    if existing:
        if existing.get("commission_publication_state") == "PUBLISHED":
            from app.finance.publication import validate_allocations
            validate_allocations(store, existing)
        return existing
    if not order_id:
        raise CalculationError("Missing Order Confirmation identity")
    amount = float(rounded(decimal_value(order.get("order_amount", (order.get("totals") or {}).get("grand_total")), "Order amount")))
    if quote_allocation is None:
        incentive_lines, creator, manager = build_internal_incentive_lines(store, order, salesperson)
    else:
        revision, incentive_lines = quote_allocation
        incentive_lines = list(incentive_lines)
        creator = store.find_one("users", {"_id": order.get("created_by_user_id")}) or salesperson or {}
        manager = store.find_one("users", {"_id": order.get("manager_id_at_creation")}) if order.get("manager_id_at_creation") else None
    client_type = normalize_client_type(order.get("client_type_at_creation"))
    internal_lines = list(incentive_lines)
    customer_snapshot = customer_incentive_snapshot(store, order)
    customer_rows = [
        row for row in (customer_snapshot or {}).get("category_breakdown", []) if Decimal(row["base"]) and row["rate"] is not None
    ]
    if customer_snapshot and not customer_snapshot["category_breakdown"]:
        customer_rows = [{"category_id": None, "category": "Customer Incentive", "base": customer_snapshot["base_amount_decimal"],
                          "rate": customer_snapshot["percentage_snapshot"], "amount": customer_snapshot["amount_decimal"]}]
    for row in customer_rows:
        line_id = "customer-incentive" if row["category_id"] is None else f"customer-incentive:{row['category_id']}"
        incentive_lines.append({
            "oc_line_id": line_id,
            "product_id": None,
            "product_name": "Customer Incentive",
            "category_id": "customer_incentive",
            "category_name": row["category"],
            "customer_product_category_id": row["category_id"],
            "product_amount": float(row["base"]),
            "incentive_rate_snapshot": float(row["rate"]),
            "incentive_amount": float(row["amount"]),
            "product_amount_decimal": row["base"],
            "incentive_rate_decimal": str(percentage(row["rate"])),
            "incentive_amount_decimal": row["amount"],
            "incentive_currency_snapshot": "EUR",
            "incentive_calculated_at": customer_snapshot["calculated_at"],
            "incentive_base_source": customer_snapshot["base_source"],
            "calculation_engine_version": ENGINE_VERSION,
            "configuration_version_snapshot": customer_snapshot["configuration_version"],
            "source_oc_line_id": line_id,
            "recipient_type": "CUSTOMER",
            "recipient_user_id": None,
            "recipient_role": "customer",
            "customer_id": customer_snapshot["customer_id"],
            "customer_name_snapshot": customer_snapshot["customer_name_snapshot"],
            "customer_type_snapshot": customer_snapshot["customer_type_snapshot"],
            "bearer_name_snapshot": customer_snapshot["bearer_name_snapshot"],
            "designation_snapshot": customer_snapshot["designation_snapshot"],
            # Keep the explicit bearer-prefixed alias used by the customer
            # incentive schema while retaining the legacy designation key.
            "bearer_designation_snapshot": customer_snapshot["designation_snapshot"],
        })
    # Internal and customer incentives are distinct liabilities.  The parent
    # payable totals represent employees/managers only; customer incentive is
    # retained as its own immutable line for the Customer Incentive module.
    gross_decimal = sum_amounts(line["incentive_amount_decimal"] for line in internal_lines)
    gross = float(gross_decimal)  # Legacy JSON/BSON mirror, never used for new arithmetic.
    # Keep the legacy scalar for existing reports, while the line snapshots
    # are now the authoritative calculation.
    rates = {float(line.get("incentive_rate_snapshot") or 0) for line in internal_lines}
    rate = next(iter(rates)) if len(rates) == 1 else None
    now = utcnow()
    pricing_snapshot_at = order.get("finalized_at") or now
    incentive_source_context = {
        "source": "working_order_finalization",
        "order_id": order.get("source_order_id") or order.get("_id"),
        "oc_id": order.get("_id"),
        "quotation_id": order.get("quotation_id"),
        "pricing_snapshot_at": pricing_snapshot_at,
        "master_currency": order.get("master_currency") or "EUR",
    }
    document = {
        **({"quote_allocation_revision": revision["revision"]} if quote_allocation is not None else {}),
        "order_id": order.get("_id"),
        "oc_id": order.get("_id"),
        "quotation_id": order.get("quotation_id"),
        "customer_id": order.get("customer_id"),
        "customer_snapshot": order.get("customer_snapshot") or order.get("customer_company_snapshot") or order.get("company_snapshot") or {},
        "customer_name_snapshot": customer_snapshot.get("customer_name_snapshot") if customer_snapshot else None,
        "salesperson_id": order.get("salesperson_id"),
        "salesperson_snapshot": order.get("salesperson_snapshot") or {},
        "creator_user_id": creator.get("_id") or order.get("created_by_user_id"),
        "creator_role_snapshot": creator.get("role_id") or order.get("created_by_role"),
        "creator_snapshot": _recipient_snapshot(creator),
        "second_manager_user_id": order.get("second_manager_id_at_creation"),
        "manager_user_id": manager.get("_id") if manager else order.get("manager_id_at_creation"),
        "manager_snapshot": order.get("manager_at_creation") or (manager_snapshot(store, creator) if manager else None),
        "client_type_snapshot": client_type,
        "customer_type_snapshot": customer_snapshot.get("customer_type_snapshot") if customer_snapshot else None,
        "bearer_name_snapshot": customer_snapshot.get("bearer_name_snapshot") if customer_snapshot else None,
        "bearer_designation_snapshot": customer_snapshot.get("designation_snapshot") if customer_snapshot else None,
        "incentive_base": "OC_NET_AMOUNT",
        "incentive_calculated_at": now,
        "incentive_source_context": incentive_source_context,
        "pricing_snapshot_at": pricing_snapshot_at,
        "pricing_snapshot_source": "server_recalculated_at_finalization",
        "order_number": order.get("order_number"),
        "oc_number": order.get("order_number"),
        "order_amount": amount,
        "incentive_percentage_snapshot": rate,
        "customer_incentive_enabled_snapshot": bool(customer_snapshot),
        "customer_incentive_category_breakdown": customer_snapshot["category_breakdown"] if customer_snapshot else [],
        "customer_incentive_bearer_name_snapshot": customer_snapshot.get("bearer_name_snapshot") if customer_snapshot else None,
        "customer_incentive_designation_snapshot": customer_snapshot.get("designation_snapshot") if customer_snapshot else None,
        "customer_incentive_bearer_designation_snapshot": customer_snapshot.get("designation_snapshot") if customer_snapshot else None,
        "customer_incentive_percentage_snapshot": customer_snapshot.get("percentage_snapshot") if customer_snapshot else None,
        "customer_incentive_base_amount_eur": customer_snapshot.get("base_amount_eur") if customer_snapshot else 0.0,
        "customer_incentive_amount_snapshot": customer_snapshot.get("amount_eur") if customer_snapshot else 0.0,
        "customer_incentive_currency_snapshot": "EUR" if customer_snapshot else None,
        "payment_status": order.get("payment_status") or "PENDING",
        "incentive_lines": incentive_lines,
        "gross_incentive_amount": gross,
        "gross_incentive_amount_decimal": str(gross_decimal),
        "incentive_currency_snapshot": "EUR",
        "calculation_engine_version": ENGINE_VERSION,
        "payment_confirmation_date": None,
        "incentive_activation_date": None,
        "incentive_due_date": None,
        "paid_amount": 0.0,
        "credit_note_deduction": 0.0,
        "net_payable_incentive": gross,
        "status": "PENDING PAYMENT",
        "created_at": now,
        "updated_at": now,
    }
    created = store.insert_one("incentives", document)
    allocations = []
    for line in incentive_lines:
        allocation_key = ":".join(str(value or "-") for value in (
            created.get("_id"), line.get("oc_line_id"), line.get("recipient_type"),
            line.get("recipient_user_id") or line.get("customer_id"),
        ))
        allocation = store.upsert_one("incentive_allocations", {"allocation_key": allocation_key}, {
            "allocation_key": allocation_key,
            "incentive_id": created.get("_id"), "order_id": order.get("_id"),
            "oc_id": order.get("_id"),
            "quotation_id": order.get("quotation_id"), "invoice_id": order.get("invoice_id"),
            "creator_user_id": created.get("creator_user_id"), "manager_user_id": created.get("manager_user_id"),
            "client_id": order.get("customer_id"),
            "recipient_user_id": line.get("recipient_user_id"), "recipient_role": line.get("recipient_role"),
            "recipient_snapshot": line.get("recipient_snapshot"),
            "recipient_type": line.get("recipient_type") or ("CUSTOMER" if line.get("customer_id") else ("MANAGER" if line.get("recipient_role") in {"manager", "manager_sales_admin"} else "USER")),
            "allocation_type": line.get("allocation_type") or ("customer" if line.get("customer_id") else "creator"),
            "oc_line_id": line.get("oc_line_id"),
            "product_id": line.get("product_id"), "product_name": line.get("product_name"),
            "category_id": line.get("category_id"), "category_name": line.get("category_name"),
            "product_amount": line.get("product_amount"),
            "customer_id": line.get("customer_id") or order.get("customer_id"),
            "customer_name_snapshot": line.get("customer_name_snapshot"),
            "customer_type_snapshot": line.get("customer_type_snapshot") or client_type,
            "bearer_name_snapshot": line.get("bearer_name_snapshot"),
            "designation_snapshot": line.get("designation_snapshot"),
            "bearer_designation_snapshot": line.get("bearer_designation_snapshot") or line.get("designation_snapshot"),
            "client_type_snapshot": client_type, "base": "OC_NET_AMOUNT",
            "incentive_base": "OC_NET_AMOUNT", "rate": line.get("incentive_rate_snapshot"),
            "incentive_rate": line.get("incentive_rate_snapshot"), "amount": line.get("incentive_amount"),
            "incentive_amount": line.get("incentive_amount"),
            **{key: line.get(key) for key in (
                "product_amount_decimal", "incentive_amount_decimal", "incentive_rate_decimal",
                "incentive_currency_snapshot", "incentive_calculated_at", "incentive_base_source",
                "calculation_engine_version", "configuration_version_snapshot", "source_oc_line_id",
                "incentive_rounding_snapshot", "incentive_unrounded_amount_decimal",
            )},
            "status": "PENDING", "created_at": now,
        })
        allocations.append(allocation)
    return {**created, "allocations": allocations}


def validate_incentive_configuration(store: Any, order: dict[str, Any], salesperson: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Run the category-wise preflight before an OC is inserted."""
    customer_incentive_snapshot(store, order)
    lines, _, _ = build_internal_incentive_lines(store, order, salesperson)
    return lines


def activate_incentive(store: Any, order_id: str, confirmed_at) -> dict[str, Any] | None:
    """Compatibility entry: activate only from persisted verified receipt state."""
    from app.finance.publication import atomic, lock_source, reconcile_activation, source_order

    def run(tx):
        source, final = source_order(tx, order_id)
        if not source and not final:
            return None
        lock_source(tx, order_id)
        return reconcile_activation(tx, order_id)
    return atomic(store, run)


def read_incentive_totals(store: Any, incentive_id: str) -> dict[str, Any] | None:
    """Compatibility presentation only; never persist read-derived financial facts."""
    return recompute_incentive_totals(store, incentive_id, persist=False)


def recompute_incentive_totals(store: Any, incentive_id: str, *, persist=True) -> dict[str, Any] | None:
    incentive = store.find_one("incentives", {"_id": incentive_id})
    if not incentive:
        return None
    from app.finance.dates import finance_date
    dates = {key: finance_date(incentive.get(key)) for key in (
        "created_at", "payment_confirmation_date", "incentive_due_date", "incentive_activation_date")}
    date_issues = [key for key, value in dates.items() if value is None and (
        incentive.get(key) is not None or key == "incentive_due_date" and incentive.get("payment_confirmation_date"))]
    gross = money(incentive.get("gross_incentive_amount"))
    deductions = money(incentive.get("credit_note_deduction"))
    paid = money(incentive.get("paid_amount"))
    net = money(gross - deductions)
    remaining = money(net - paid)
    status = str(incentive.get("status") or "PENDING PAYMENT")
    if incentive.get("commission_ledger_version") == 1:
        # Recipient ledger facts, including customer-only liabilities, cannot
        # be inferred from the legacy internal-parent gross/remaining mirror.
        pass
    elif date_issues or status.upper() in {"CANCELLED", "CANCELED", "DELETED", "ARCHIVED"}:
        pass
    elif status not in {"PENDING PAYMENT", "ACTIVE", "DUE", "OVERDUE"}:
        status = "PAID" if remaining <= 0 else status
    elif remaining <= 0 and incentive.get("payment_confirmation_date"):
        status = "PAID"
    elif dates["payment_confirmation_date"]:
        due = dates["incentive_due_date"]
        now = utcnow()
        if due and now >= due:
            status = "DUE" if now.date() == due.date() else "OVERDUE"
        elif due is None:
            pass  # Unknown due evidence must not imply ACTIVE or an invented due date.
        else:
            status = "ACTIVE"
    changes = {
        "credit_note_deduction": deductions,
        "net_payable_incentive": net,
        "paid_amount": paid,
        "remaining_amount": remaining,
        "status": status,
    }
    if not persist:
        if incentive.get("commission_ledger_version") != 1 and changes["status"] == "PAID":
            # Zero/missing legacy mirrors cannot prove a historical payment.
            changes["status"] = incentive.get("status")
        if incentive.get("quote_allocation_revision") is not None:
            from app.finance.quote_allocation import effective_lines
            lines = effective_lines(store, incentive)
            total = float(sum_amounts(line["incentive_amount_decimal"] for line in lines if line.get("recipient_type") != "CUSTOMER"))
            changes.update(incentive_lines=lines, gross_incentive_amount=total,
                           net_payable_incentive=total, remaining_amount=None)
        return {**incentive, **changes, **dates, "date_review_required": bool(date_issues), "date_review_fields": date_issues}
    return store.update_one("incentives", {"_id": incentive_id}, changes)
