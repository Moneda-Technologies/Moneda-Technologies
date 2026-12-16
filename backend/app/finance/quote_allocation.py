"""Private quote allocation calculations using the canonical commission engine."""

import hashlib
from decimal import Decimal
from uuid import uuid4

from app.finance.calculation import CalculationError, customer_base, decimal_value, line_base, percentage, rounded, sum_amounts
from app.finance.publication import PublicationError, atomic, audit_event, lock_source, validate_allocations
from app.finance.receipt_policy import receipt_eur, terminal_order
from app.finance.service import INCENTIVE_CATEGORIES, IncentiveConfigurationError, build_incentive_lines, build_internal_incentive_lines
from app.repositories.store import ensure_utc, utcnow


ELIGIBLE_ROLES = {"user", "manager", "manager_sales_admin", "admin"}
MANAGER_ROLES = {"manager", "manager_sales_admin"}
MAX_RECIPIENTS = 25


def eligible_recipient(user):
    return bool(user and user.get("active", True) is not False and user.get("role_id") in ELIGIBLE_ROLES)


def parse_recipients(value):
    if not isinstance(value, list) or len(value) > MAX_RECIPIENTS:
        raise CalculationError(f"Provide up to {MAX_RECIPIENTS} recipients")
    recipients = []
    seen = set()
    for row in value:
        if not isinstance(row, dict) or set(row) != {"user_id", "rates"}:
            raise CalculationError("Each recipient requires a user ID and category rates")
        user_id, rates = row["user_id"], row["rates"]
        if not isinstance(user_id, str) or not user_id or len(user_id) > 128 or user_id in seen:
            raise CalculationError("Recipient IDs must be valid and unique")
        if not isinstance(rates, dict) or rates.keys() - INCENTIVE_CATEGORIES.keys():
            raise CalculationError("Invalid incentive category rates")
        recipients.append({"user_id": user_id, "rates": {key: str(percentage(rate)) for key, rate in rates.items()}})
        seen.add(user_id)
    return recipients


def recipient_allocation_type(document, user_id):
    if user_id == document.get("manager_id_at_creation"):
        return "manager_override"
    if user_id == document.get("second_manager_id_at_creation"):
        return "second_manager_override"
    return "creator"


def selected_lines(store, document, recipients):
    """Replacement internal recipients. Empty selection intentionally awards nobody."""
    lines = []
    for selection in recipients:
        user = store.find_one("users", {"_id": selection["user_id"]})
        if not eligible_recipient(user):
            raise CalculationError("A selected employee is no longer eligible")
        allocation_type = recipient_allocation_type(document, user["_id"])
        if allocation_type == "second_manager_override" and user.get("role_id") not in MANAGER_ROLES:
            raise CalculationError("Second commission manager is ineligible")
        recipient_lines = build_incentive_lines(
            store, document, user,
            allocation_type=allocation_type,
            recipient_type="MANAGER" if user.get("role_id") in MANAGER_ROLES else "USER",
            quote_rates=selection["rates"],
        )
        for line in recipient_lines:
            line["oc_line_id"] = f"{line['source_oc_line_id']}:quote:{user['_id']}"
        lines.extend(recipient_lines)
    return lines


def summarize(document, lines):
    groups = {}
    for line in lines:
        user_id = line["recipient_user_id"]
        group = groups.setdefault(user_id, {"user_id": user_id, "lines": []})
        group["lines"].append({"category": line["category_id"], "product": line["product_name"],
                               "rate": line["incentive_rate_decimal"], "amount": line["incentive_amount_decimal"]})
    for group in groups.values():
        group["amount"] = str(sum_amounts(line["amount"] for line in group["lines"]))
    return {"currency": "EUR", "quote_value": str(customer_base(document)[0]),
            "total": str(rounded(sum_amounts(line["incentive_amount_decimal"] for line in lines))),
            "recipients": list(groups.values())}


def preview(store, document, recipients=None):
    if recipients is not None:
        return summarize(document, selected_lines(store, document, recipients))
    lines, creator, manager = build_internal_incentive_lines(store, document)
    second_id = document.get("second_manager_id_at_creation")
    second = store.find_one("users", {"_id": second_id}) if second_id else None
    eligible_ids = {user["_id"] for user in (creator, manager, second) if eligible_recipient(user)}
    return summarize(document, [line for line in lines if line["recipient_user_id"] in eligible_ids])


def employee_projection(store, document, user, configured_rates):
    """Read-only quote-stage estimate using the same recipient engine as allocation preview.

    An unknown category is never treated as zero. A total is available only
    when every category on the quotation can be calculated.
    """
    source_lines = document.get("products_snapshot") or document.get("lines") or []
    categories = {key: {"eligible_value": Decimal(0), "rate": configured_rates.get(key),
                        "amount": None, "status": "NO_QUOTATION_VALUE"}
                  for key in INCENTIVE_CATEGORIES}
    grouped = {key: [] for key in INCENTIVE_CATEGORIES}
    for line in source_lines:
        product_id = str(line.get("product_id") or line.get("sku") or "").strip()
        product = store.find_one("products", {"_id": product_id}) if product_id else None
        category = str(line.get("category_id") or line.get("category") or (product or {}).get("category_id") or "").lower()
        category = {"blanket": "blankets", "underpacking": "mpacks", "chemical": "chemicals"}.get(category, category)
        if category not in grouped:
            raise CalculationError("Unknown commission product category")
        value, _ = line_base(document, line)
        categories[category]["eligible_value"] += value
        grouped[category].append(line)
    selection = {"user_id": user["_id"], "rates": {key: value for key, value in configured_rates.items() if value is not None}}
    complete = True
    for category, lines in grouped.items():
        if not lines:
            continue
        row = categories[category]
        if row["rate"] is None:
            row["status"] = "NOT_CONFIGURED"
            complete = False
            continue
        # The canonical builder enforces configuration status and ceilings,
        # takes the authoritative EUR line base and applies recipient rounding.
        try:
            calculated = selected_lines(store, {**document, "lines": lines, "products_snapshot": lines}, [selection])
            row["amount"] = sum_amounts(item["incentive_amount_decimal"] for item in calculated)
            row["status"] = "ESTIMATED"
        except (CalculationError, IncentiveConfigurationError, ValueError) as exc:
            row["status"] = "UNAVAILABLE"
            row["reason"] = str(exc)
            complete = False
    total = None
    if complete and source_lines:
        # Recalculate all product lines together: the canonical engine rounds
        # once per recipient, so category subtotals must come from this pass.
        try:
            calculated = selected_lines(store, document, [selection])
            total = sum_amounts(item["incentive_amount_decimal"] for item in calculated)
            for category in grouped:
                if grouped[category]:
                    categories[category]["amount"] = sum_amounts(
                        item["incentive_amount_decimal"] for item in calculated if item["category_id"] == category)
        except (CalculationError, IncentiveConfigurationError, ValueError):
            for category in grouped:
                if grouped[category]:
                    categories[category]["amount"] = None
                    categories[category]["status"] = "UNAVAILABLE"
    elif not source_lines:
        complete = False
    return {"user_id": user["_id"], "total": str(total) if total is not None else None,
            "categories": {key: {**row, "eligible_value": str(row["eligible_value"]),
                                  "amount": str(row["amount"]) if row["amount"] is not None else None}
                           for key, row in categories.items()}}


STATES = "quote_incentive_allocations"
REVISIONS = "quote_incentive_revisions"
RATE_STATES = "quote_incentive_rate_overrides"
RATE_REVISIONS = "quote_incentive_rate_revisions"
ADDITION = "QUOTE_ACCRUAL_ADDITION"
ADJUSTMENT = "QUOTE_ACCRUAL_ADJUSTMENT"


def parse_rate_changes(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_RECIPIENTS:
        raise CalculationError(f"Provide 1 to {MAX_RECIPIENTS} employee rate changes")
    changes, seen = [], set()
    for row in value:
        if not isinstance(row, dict) or set(row) != {"user_id", "rates"}:
            raise CalculationError("Each change requires an employee ID and category rates")
        user_id, rates = row["user_id"], row["rates"]
        if (not isinstance(user_id, str) or not user_id or len(user_id) > 128 or
                any(character in user_id for character in (".", "$", "\x00")) or user_id in seen):
            raise CalculationError("Employee IDs must be valid and unique")
        if rates is not None and (not isinstance(rates, dict) or rates.keys() - INCENTIVE_CATEGORIES.keys()):
            raise CalculationError("Invalid quotation-specific category rates")
        changes.append({"user_id": user_id, "rates": None if rates is None else
                        {key: str(percentage(rate)) for key, rate in rates.items()}})
        seen.add(user_id)
    return changes


def save_order_rates(store, quote_id, actor_id, payload, authorize):
    """Persist hypothetical quote-scoped rates, separate from actual allocation revisions."""
    if not isinstance(payload, dict) or set(payload) != {"revision", "request_id", "changes"}:
        raise CalculationError("Provide the expected rate revision, request ID and changes")
    expected, request_id = payload["revision"], payload["request_id"]
    if type(expected) is not int or expected < 0 or not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 100:
        raise CalculationError("Invalid rate revision or request ID")
    requested_changes = None if payload["changes"] is None else parse_rate_changes(payload["changes"])

    def run(tx):
        actor, quote = _authority(tx, quote_id, actor_id, authorize)
        state = tx.find_one(RATE_STATES, {"_id": quote_id}) or {"revision": 0, "overrides": {}}
        duplicate = tx.find_one(RATE_REVISIONS, {"quotation_id": quote_id, "request_id": request_id})
        if duplicate:
            if duplicate["actor_id"] != actor_id or duplicate["changes"] != requested_changes or duplicate["revision"] != expected + 1:
                raise PublicationError("Request identifier has already been used", 409)
            return duplicate["result"]
        allocation_state = tx.find_one(STATES, {"_id": quote_id}) or {}
        order = tx.find_one("orders", {"quotation_id": quote_id})
        if (allocation_state.get("locked_at") or allocation_state.get("voided_at") or
                any(terminal_order(row) for row in (quote, order))):
            raise PublicationError("Quotation incentive rates are locked or voided", 423)
        if allocation_state.get("incentive_id") or quote.get("final_oc_id") or (order and order.get("finalized")):
            raise PublicationError("Finalized incentives must be edited through the allocation revision", 423)
        if expected != state.get("revision", 0):
            raise PublicationError("Quotation rates changed; reload the latest revision", 409)
        changes = requested_changes if requested_changes is not None else [
            {"user_id": user_id, "rates": None} for user_id in (state.get("overrides") or {})
        ]
        for change in changes:
            if change["rates"] is not None and not eligible_recipient(tx.find_one("users", {"_id": change["user_id"]})):
                raise CalculationError("A selected employee is no longer eligible")
        _quote_guard(tx, quote_id)
        overrides = dict(state.get("overrides") or {})
        for change in changes:
            if change["rates"] is None:
                overrides.pop(change["user_id"], None)
            else:
                overrides[change["user_id"]] = change["rates"]
        current_allocation = tx.find_one(REVISIONS, {"_id": revision_id(quote_id, allocation_state["revision"])}) if allocation_state.get("revision") else None
        selected = [dict(row) for row in (current_allocation or {}).get("recipients", [])]
        by_id = {change["user_id"]: change for change in changes}
        selection_changed = False
        for recipient in selected:
            change = by_id.get(recipient["user_id"])
            if change is not None:
                revised = change["rates"] or {}
                if recipient["rates"] != revised:
                    recipient["rates"] = revised
                    selection_changed = True
        revision = expected + 1
        response = {"revision": revision, "overrides": overrides}
        tx.insert_one(RATE_REVISIONS, {"_id": revision_id(quote_id, revision), "quotation_id": quote_id,
            "revision": revision, "request_id": request_id, "actor_id": actor_id,
            "changes": requested_changes, "result": response, "created_at": utcnow()})
        tx.update_one(RATE_STATES, {"_id": quote_id}, {"revision": revision, "overrides": overrides,
            "updated_at": utcnow(), "updated_by": actor_id}, upsert=True)
        if order and not order.get("finalized"):
            tx.update_one("orders", {"_id": order["_id"]}, {"quote_incentive_rate_revision": revision,
                "quote_incentive_rate_overrides": overrides})
        if selection_changed:
            linked_request = hashlib.sha256(f"order-rates:{request_id}".encode()).hexdigest()
            save(tx, quote_id, actor_id, {"revision": allocation_state["revision"],
                "request_id": linked_request, "recipients": selected}, authorize)
        audit_event(tx, actor, "quotation.order_rates_changed", "quotation", quote_id, {"revision": revision,
            "employee_ids": [change["user_id"] for change in changes]})
        return response

    return atomic(store, run)


def revision_id(quote_id, number):
    return f"{quote_id}:{number}"


def _identity(entry):
    return (entry["recipient_id"], entry["recipient_category"], entry["source_product_line_id"])


def financial_history(store, parent):
    """Derive expected additions/deltas from immutable revisions, not ledger values."""
    from app.finance.ledger import expected_entries
    from app.finance.settlements import _movement

    initial = parent.get("quote_allocation_revision")
    if initial is None:
        return {}, {}
    quote_id = parent["quotation_id"]
    state = store.find_one(STATES, {"_id": quote_id}) or {}
    number = state.get("revision")
    if (state.get("incentive_id") != parent["_id"] or not isinstance(number, int) or number < initial
            or state.get("source_order_id") != parent.get("source_order_id")
            or state.get("final_oc_id") != parent.get("final_oc_id")):
        raise PublicationError("Quote allocation is missing its publication reference")
    first = store.find_one(REVISIONS, {"_id": revision_id(quote_id, initial)})
    if not first or first.get("revision") != initial or first.get("quotation_id") != quote_id:
        raise PublicationError("Initial quote allocation revision is missing")
    anchors = {_identity(e): e for e in expected_entries(parent) if e["recipient_category"] != "CUSTOMER_INCENTIVE"}
    previous = {key: decimal_value(e["amount_decimal"], "Accrual") for key, e in anchors.items()}
    additions, movements = {}, {}
    for seq in range(initial + 1, number + 1):
        revision = store.find_one(REVISIONS, {"_id": revision_id(quote_id, seq)})
        if (not revision or revision.get("revision") != seq or revision.get("quotation_id") != quote_id
                or revision.get("source_order_id") != parent["source_order_id"]
                or revision.get("final_oc_id") != parent["final_oc_id"]):
            raise PublicationError("Quote allocation revision history is incomplete")
        lines = revision["lines"]
        desired = expected_entries({**parent, "incentive_lines": lines,
            "gross_incentive_amount_decimal": revision["preview"]["total"],
            "commission_publication_id": revision["_id"]})
        by_key = {_identity(e): e for e in desired}
        if len(by_key) != len(desired) or any(e["recipient_category"] == "CUSTOMER_INCENTIVE" for e in desired):
            raise PublicationError("Invalid quote allocation recipient history")
        current = {key: decimal_value(e["amount_decimal"], "Allocation") for key, e in by_key.items()}
        for key in sorted(previous.keys() | current.keys()):
            delta = sum_amounts([current.get(key, Decimal(0)), previous.get(key, Decimal(0)).copy_negate()])
            if not delta:
                continue
            if key not in anchors:
                entry = {**by_key[key], "entry_type": ADDITION, "quote_revision_id": revision["_id"],
                         "original_publication_id": parent["commission_publication_id"],
                         "created_at": revision["created_at"], "created_by_user_id": revision["actor_id"],
                         "calculation_snapshot_reference": {**by_key[key]["calculation_snapshot_reference"],
                                                            "collection": REVISIONS, "document_id": revision["_id"]}}
                anchors[key] = entry
                additions[entry["_id"]] = entry
            else:
                entry = _movement(anchors[key], ADJUSTMENT, revision["_id"], delta,
                                  revision["actor_id"], revision["created_at"])
                entry.update(quote_revision_id=revision["_id"], original_publication_id=parent["commission_publication_id"])
                movements[entry["_id"]] = entry
        previous = current
    return additions, movements


def effective_lines(store, parent):
    """Read the current allocation without replacing the original OC snapshot."""
    lines = parent.get("incentive_lines") or []
    initial = parent.get("quote_allocation_revision")
    if initial is None:
        return lines
    state = store.find_one(STATES, {"_id": parent.get("quotation_id")}) or {}
    if state.get("voided_at") or parent.get("status") == "VOIDED":
        return []
    if state.get("incentive_id") != parent["_id"]:
        return []  # Missing managed state cannot be presented as payable.
    if state.get("revision") == initial:
        return lines
    revised = store.find_one(REVISIONS, {"_id": revision_id(parent["quotation_id"], state.get("revision"))})
    if not revised or revised.get("final_oc_id") != parent.get("final_oc_id"):
        return []
    return [*revised["lines"], *(line for line in lines if line.get("recipient_type") == "CUSTOMER")]


def _quote_guard(tx, quote_id):
    # Also written by finalization. MongoDB retries competing snapshots.
    if not tx.update_one("quotations", {"_id": quote_id}, {"incentive_revision_guard": str(uuid4())}):
        raise PublicationError("Quotation not found", 404)


def bind_initial(tx, source, final):
    quote_id = source.get("quotation_id")
    if not quote_id or not tx.find_one("quotations", {"_id": quote_id}):
        return None
    state = tx.find_one(STATES, {"_id": quote_id})
    if not state:
        return None
    if state.get("voided_at") or state.get("incentive_id"):
        raise PublicationError("Quote allocation cannot be published again")
    revision = tx.find_one(REVISIONS, {"_id": revision_id(quote_id, state["revision"])})
    if not revision or revision.get("source_order_id") not in (None, source["_id"]):
        raise PublicationError("Quote allocation has a conflicting source order")
    lines = selected_lines(tx, final, revision["recipients"])
    # Amounts may change with supported order edits, but never silently change
    # the saved commercial rate or give a newly added category an implicit rate.
    def rates(items):
        return {(line["recipient_user_id"], line["recipient_role"], line["category_id"],
                 line["product_id"], line["incentive_rate_decimal"],
                 line.get("allocation_type") == "second_manager_override") for line in items}
    if rates(lines) != rates(revision["lines"]):
        raise PublicationError("Quote allocation rates or products changed; save a fresh revision before finalizing")
    return revision, lines


def bind_publication(tx, parent):
    tx.update_one(STATES, {"_id": parent["quotation_id"]}, {"incentive_id": parent["_id"],
                  "source_order_id": parent["source_order_id"], "final_oc_id": parent["final_oc_id"]})


def _authority(tx, quote_id, actor_id, authorize):
    actor = tx.find_one("users", {"_id": actor_id})
    quote = tx.find_one("quotations", {"_id": quote_id})
    if not actor or actor.get("active") is False or not authorize(actor, quote):
        raise PublicationError("Quotation allocation access denied", 403)
    return actor, quote


def save(store, quote_id, actor_id, payload, authorize):
    if not isinstance(payload, dict) or set(payload) != {"revision", "request_id", "recipients"}:
        raise CalculationError("Provide the expected revision, request ID and recipients")
    request_id, expected = payload["request_id"], payload["revision"]
    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 100 or type(expected) is not int or expected < 0:
        raise CalculationError("Invalid revision or request ID")
    recipients = parse_recipients(payload["recipients"])

    def run(tx):
        actor, quote = _authority(tx, quote_id, actor_id, authorize)
        state = tx.find_one(STATES, {"_id": quote_id}) or {}
        duplicate = tx.find_one(REVISIONS, {"quotation_id": quote_id, "request_id": request_id})
        if duplicate:
            if (duplicate["recipients"] != recipients or duplicate["actor_id"] != actor_id
                    or duplicate["revision"] != expected + 1):
                raise PublicationError("Request identifier has already been used")
            return duplicate
        order = tx.find_one("orders", {"quotation_id": quote_id})
        if order:
            lock_source(tx, order["_id"])
        if state.get("source_order_id") and state["source_order_id"] != (order or {}).get("_id"):
            raise PublicationError("Allocation is already linked to a different source Order")
        _quote_guard(tx, quote_id)
        final = tx.find_one("order_confirmations", {"source_order_id": order["_id"]}) if order else None
        if state.get("locked_at") or state.get("voided_at") or any(terminal_order(row) for row in (quote, order, final)):
            raise PublicationError("Quotation incentive allocation is locked or voided", 423)
        if (final or quote.get("final_oc_id") or quote.get("converted_oc_id")) and not state.get("incentive_id"):
            raise PublicationError("Existing finalized orders without a saved allocation are historical", 409)
        if expected != state.get("revision", 0):
            raise PublicationError("Allocation changed; reload the latest revision")
        if expected and not tx.find_one(REVISIONS, {"_id": revision_id(quote_id, expected), "quotation_id": quote_id}):
            raise PublicationError("The current quote allocation revision is missing")
        basis = final or order or quote
        lines = selected_lines(tx, basis, recipients)
        revision = tx.insert_one(REVISIONS, {"_id": revision_id(quote_id, expected + 1),
            "quotation_id": quote_id, "source_order_id": (order or {}).get("_id"), "final_oc_id": (final or {}).get("_id"),
            "revision": expected + 1, "request_id": request_id, "actor_id": actor_id, "recipients": recipients,
            "lines": lines, "preview": summarize(basis, lines)})
        tx.update_one(STATES, {"_id": quote_id}, {"revision": revision["revision"], "confirmed_revision": None,
                      "confirmed_at": None, "confirmed_by": None, "source_order_id": (order or {}).get("_id")}, upsert=True)
        if state.get("incentive_id"):
            if not final or final["_id"] != state.get("final_oc_id"):
                raise PublicationError("Quote allocation publication references disagree")
            _append_adjustments(tx, state["incentive_id"], revision, actor)
        audit_event(tx, actor, "quotation.incentive_revision", "quotation", quote_id, {"revision": revision["revision"]})
        return revision
    return atomic(store, run)


def _append_adjustments(tx, parent_id, revision, actor):
    from app.finance.ledger import COLLECTION
    from app.finance.settlements import _append, project
    parent = tx.find_one("incentives", {"_id": parent_id})
    if not parent or parent.get("status") in {"VOIDED", "CANCELLED", "PAID"}:
        raise PublicationError("Original commission is unavailable")
    validate_allocations(tx, parent)
    additions, movements = financial_history(tx, parent)
    for row in additions.values():
        if row["quote_revision_id"] == revision["_id"]:
            log = audit_event(tx, actor, "commission.quote_accrual_addition", "commission_ledger", row["_id"],
                              {"revision_id": revision["_id"], "original_publication_id": row["original_publication_id"]})
            tx.insert_one(COLLECTION, {**row, "audit_log_id": log["_id"]})
    for row in movements.values():
        if row["quote_revision_id"] == revision["_id"]:
            _append(tx, row, actor, revision["_id"])
    # Reject stale reservations, unrepresented history or over-reversals.
    if project(tx)["discrepancies"]:
        raise PublicationError("The adjustment does not reconcile with the existing financial ledger")


def confirm(store, quote_id, actor_id, expected, authorize):
    def run(tx):
        actor, _ = _authority(tx, quote_id, actor_id, authorize)
        state = tx.find_one(STATES, {"_id": quote_id}) or {}
        if state.get("source_order_id"):
            lock_source(tx, state["source_order_id"])
        _quote_guard(tx, quote_id)
        if state.get("locked_at") or state.get("voided_at"):
            raise PublicationError("Quotation incentive allocation is locked or voided", 423)
        if type(expected) is not int or not expected or expected != state.get("revision"):
            raise PublicationError("Only the current saved revision can be confirmed")
        if state.get("confirmed_revision") == expected:
            return state
        result = tx.update_one(STATES, {"_id": quote_id}, {"confirmed_revision": expected, "confirmed_by": actor_id,
                                                          "confirmed_at": utcnow()})
        audit_event(tx, actor, "quotation.incentive_confirmed", "quotation", quote_id, {"revision": expected})
        return result
    return atomic(store, run)


def maybe_lock(tx, source, *, actor, send=None):
    state = tx.find_one(STATES, {"_id": source.get("quotation_id")})
    if not state or state.get("source_order_id") != source["_id"] or state.get("voided_at") or state.get("locked_at"):
        return

    if send and (send.get("client_send") is not True or send.get("status") != "sent" or send.get("message_type") != "order_confirmation"
                 or send.get("order_id") != state["final_oc_id"]):
        raise PublicationError("Invalid Order Confirmation send evidence")
    if send and not state.get("first_send_id"):
        state = tx.update_one(STATES, {"_id": state["_id"]}, {"first_send_id": send["_id"], "first_sent_at": send["created_at"]})
    if not state.get("first_send_id"):
        return
    if not tx.find_one("email_logs", {"_id": state["first_send_id"], "status": "sent", "client_send": True,
                                      "message_type": "order_confirmation", "order_id": state["final_oc_id"]}):
        raise PublicationError("Order Confirmation send evidence is missing")
    refs = [source["_id"], state["final_oc_id"]]
    rows, count = tx.list("payments", {"status": "CONFIRMED", "$or": [{"order_id": {"$in": refs}}, {"oc_id": {"$in": refs}}]},
                          limit=100_000, sort="confirmed_at", direction=1)
    if count != len(rows):
        raise PublicationError("Receipt history is incomplete")
    for receipt in rows:
        confirmer = receipt.get("confirmed_by_user_id")
        customer = source.get("customer_id") or source.get("customer_company_id") or source.get("company_id")
        if (not ensure_utc(receipt.get("confirmed_at")) or not isinstance(confirmer, str) or not confirmer.strip()
                or not customer or receipt.get("customer_id") != customer
                or any(receipt.get(key) and receipt[key] not in refs for key in ("order_id", "oc_id"))):
            continue
        try:
            amount = receipt_eur(receipt, strict_currency=True)
            if any(rounded(decimal_value(receipt[key], key)) != amount for key in ("amount", "payment_amount")
                   if receipt.get(key) is not None):
                continue
        except (PublicationError, CalculationError):
            continue
        tx.update_one(STATES, {"_id": state["_id"]}, {"locked_at": utcnow(), "locked_revision": state["revision"],
                                                      "lock_receipt_id": receipt["_id"], "lock_send_id": state["first_send_id"]})
        audit_event(tx, actor, "quotation.incentive_locked", "quotation", state["_id"],
                    {"receipt_id": receipt["_id"], "send_id": state["first_send_id"], "revision": state["revision"]})
        return


def void(tx, order, actor):
    """Void a managed order without erasing either accruals or settlement history."""
    from app.finance.ledger import COLLECTION
    from app.finance.settlements import ACCRUAL_TYPES, _append, _movement, identity, project

    state = tx.find_one(STATES, {"_id": order.get("quotation_id")})
    source_id = order.get("source_order_id") or order["_id"]
    if not state or state.get("source_order_id") not in (None, source_id):
        return False
    if state.get("voided_at"):
        return True
    parent_id = state.get("incentive_id")
    now = utcnow()
    if parent_id:
        parent = tx.find_one("incentives", {"_id": parent_id})
        if not parent:
            raise PublicationError("Published quote allocation is missing its original accrual")
        validate_allocations(tx, parent)
        report = project(tx)
        if report["discrepancies"]:
            raise PublicationError("Commission must reconcile before order cancellation")
        rows, count = tx.list(COLLECTION, {"source_incentive_id": parent_id, "entry_type": {"$in": list(ACCRUAL_TYPES)}}, limit=100_000)
        if count != len(rows):
            raise PublicationError("Commission history is incomplete")
        projected = {entry["accrual_entry_id"]: entry for entry in report["entries"]}
        for row in rows:
            balance = projected[row["_id"]]
            remaining = sum_amounts([decimal_value(balance["accrued_decimal"], "Accrued"),
                                     decimal_value(balance["reversed_decimal"], "Reversed").copy_negate()])
            if (decimal_value(balance["pending_decimal"], "Pending") or
                    (remaining > 0 and decimal_value(balance["settled_decimal"], "Settled"))
                    or set(balance["reasons"]) & {"UNVERIFIED_ACCRUAL", "INVALID_SOURCE_REFERENCE",
                                                   "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY", "INVALID_ACCRUAL_AMOUNT"}):
                raise PublicationError("Cancel reservations and explicitly reverse settled commission before voiding")
            if remaining > 0:
                key = identity("quote-order-void", f"{source_id}:{row['_id']}")
                reversal = {"_id": key, "accrual_entry_id": row["_id"], "amount_decimal": str(remaining),
                            "recovery_decimal": "0", "reason": "Order Cancelled", "created_by": actor["_id"],
                            "created_at": now, "related_settlement_ids": []}
                tx.insert_one("commission_reversals", reversal)
                _append(tx, _movement(row, "ACCRUAL_REVERSAL", key, remaining.copy_negate(), actor["_id"], now), actor, key)
        changes = {"status": "VOIDED", "voided_at": now, "voided_by": actor["_id"], "void_reason": "Order Cancelled"}
        tx.update_one("incentives", {"_id": parent_id}, changes)
        for row in validate_allocations(tx, parent):
            tx.update_one("incentive_allocations", {"_id": row["_id"]}, changes)
    tx.update_one(STATES, {"_id": state["_id"]}, {"voided_at": now, "voided_by": actor["_id"],
                  "void_reason": "Order Cancelled", "source_order_id": source_id})
    audit_event(tx, actor, "quotation.incentive_voided", "quotation", state["_id"], {"reason": "Order Cancelled"})
    return True
