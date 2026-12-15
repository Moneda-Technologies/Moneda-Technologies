"""Commission transaction boundary and idempotent receipt/publication coordination.

Mongo requires snapshot transactions; unsupported topologies fail closed. Memory
transactions provide rollback/serialization solely for isolated tests/demo mode.
"""
from __future__ import annotations

import copy
from contextvars import ContextVar
from functools import wraps
from uuid import uuid4, uuid5, NAMESPACE_URL

from pymongo import ReturnDocument, ReadPreference
from pymongo.errors import PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from app.repositories.store import MemoryStore, utcnow


class PublicationError(RuntimeError):
    def __init__(self, message, status=409, code="COMMISSION_LIFECYCLE_CONFLICT", details=None):
        super().__init__(message)
        self.status, self.code = status, code
        self.details = details


_transaction = ContextVar("commission_transaction", default=None)


def current_store(base):
    return _transaction.get() or base


class TransactionStore:
    """Scoped Store API: every Mongo read/write uses the same driver session."""
    def __init__(self, base, session=None):
        self.base, self.session = base, session

    def find_one(self, collection, query):
        if self.session is None:
            return self.base.find_one(collection, query)
        return self.base.db[collection].find_one(query, session=self.session)

    def list(self, collection, query=None, *, page=1, limit=50, sort="created_at", direction=-1):
        if self.session is None:
            return self.base.list(collection, query, page=page, limit=limit, sort=sort, direction=direction)
        coll = self.base.db[collection]
        rows = list(coll.find(query or {}, session=self.session).sort(sort, direction).skip(max(page-1, 0)*limit).limit(limit))
        return rows, coll.count_documents(query or {}, session=self.session)

    def count(self, collection, query=None):
        if self.session is None:
            return self.base.count(collection, query)
        return self.base.db[collection].count_documents(query or {}, session=self.session)

    def insert_one(self, collection, document):
        if self.session is None:
            return self.base.insert_one(collection, document)
        row = copy.deepcopy(document)
        row.setdefault("_id", str(uuid4()))
        row.setdefault("created_at", utcnow())
        row["updated_at"] = utcnow()
        self.base.db[collection].insert_one(row, session=self.session)
        return row

    def update_one(self, collection, query, changes, *, upsert=False, unset_fields=None):
        if self.session is None:
            return self.base.update_one(collection, query, changes, upsert=upsert, unset_fields=unset_fields)
        update = {"$set": {**changes, "updated_at": utcnow()}}
        if unset_fields:
            update["$unset"] = {key: "" for key in unset_fields}
        return self.base.db[collection].find_one_and_update(query, update, upsert=upsert,
            return_document=ReturnDocument.AFTER, session=self.session)

    def upsert_one(self, collection, query, document):
        if self.session is None:
            return self.base.upsert_one(collection, query, document)
        row = {**query, **copy.deepcopy(document)}
        row.setdefault("_id", str(uuid4()))
        row.setdefault("created_at", utcnow())
        row.setdefault("updated_at", utcnow())
        return self.base.db[collection].find_one_and_update(query, {"$setOnInsert": row}, upsert=True,
            return_document=ReturnDocument.AFTER, session=self.session)

    def delete_one(self, collection, query):
        if self.session is None:
            return self.base.delete_one(collection, query)
        return self.base.db[collection].delete_one(query, session=self.session).deleted_count == 1

    def unset_many(self, collection, query, fields):
        if self.session is None:
            return self.base.unset_many(collection, query, fields)
        result = self.base.db[collection].update_many(query,
            {"$unset": {field: "" for field in fields}, "$set": {"updated_at": utcnow()}},
            session=self.session)
        return result.modified_count

    def next_counter(self, name):
        if self.session is None:
            return self.base.next_counter(name)
        row = self.base.db.quotation_counters.find_one_and_update({"_id": name}, {"$inc": {"sequence": 1}},
            upsert=True, return_document=ReturnDocument.AFTER, session=self.session)
        return int(row["sequence"])

    def ensure_counter_at_least(self, name, value):
        if self.session is None:
            return self.base.ensure_counter_at_least(name, value)
        self.base.db.quotation_counters.update_one({"_id": name}, {"$max": {"sequence": int(value)}},
            upsert=True, session=self.session)


def atomic(store, operation):
    if isinstance(store, TransactionStore):
        return operation(store)

    def invoke(tx):
        token = _transaction.set(tx)
        try:
            return operation(tx)
        finally:
            _transaction.reset(token)

    if isinstance(store, MemoryStore):
        with store._lock:
            data, counters = copy.deepcopy(store._data), copy.deepcopy(store._counters)
            try:
                return invoke(TransactionStore(store))
            except BaseException:
                store._data, store._counters = data, counters
                raise
    try:
        with store.client.start_session() as session:
            return session.with_transaction(lambda s: invoke(TransactionStore(store, s)),
                read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"),
                read_preference=ReadPreference.PRIMARY)
    except PyMongoError as exc:
        # No sequential-write fallback, compensating financial deletes or
        # success response after a failed/uncertain transaction.
        raise PublicationError("Financial transaction could not be completed. Retry with the same source reference; MongoDB transaction support is required.",
                               503, "COMMISSION_TRANSACTION_FAILED") from exc


def atomic_creation(function):
    @wraps(function)
    def wrapped(store, *args, **kwargs):
        return atomic(store, lambda tx: function(tx, *args, **kwargs))
    return wrapped


def source_order(store, reference):
    final = store.find_one("order_confirmations", {"_id": reference})
    source_id = str((final or {}).get("source_order_id") or reference)
    source = store.find_one("orders", {"_id": source_id})
    return source, final


def lock_source(store, reference):
    source, final = source_order(store, reference)
    target, collection = (source, "orders") if source else (final, "order_confirmations")
    if not target:
        raise PublicationError("Source Order not found", 404)
    store.update_one(collection, {"_id": target["_id"]}, {"commission_lifecycle_revision": str(uuid4())})
    return source or final


def require_receipt_source_live(store, reference):
    from app.finance.receipt_policy import terminal_order
    source, final = source_order(store, reference)
    if source and source.get("final_oc_id") and not final:
        final = store.find_one("order_confirmations", {"_id": source["final_oc_id"]})
    if not source and not final:
        raise PublicationError("Receipt source not found", 404, "ORDER_NOT_FOUND")
    if any(terminal_order(row) for row in (source, final)):
        raise PublicationError("Cancelled or deleted orders cannot receive, resubmit or confirm receipts; no reopening was performed", 409, "ORDER_TERMINAL")
    return source or final


def audit_event(store, actor, action, entity, entity_id, metadata=None):
    values = {"user_id": actor.get("_id"), "role": actor.get("role_id"), "action": action,
              "entity": entity, "entity_id": entity_id, "timestamp": utcnow(), "metadata": metadata or {}}
    from flask import has_request_context, request
    if has_request_context():
        from app.middleware.client_ip import get_client_ip
        ip = get_client_ip()
        values.update(ip=ip, ip_address=ip, user_agent=request.user_agent.string[:300])
    return store.insert_one("audit_logs", values)


class _AbortResponse(Exception):
    def __init__(self, response):
        self.response = response


def atomic_request(function):
    """DB-only request commands; never wrap email/PDF/WorkDrive side effects."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        from flask import current_app, request
        from app.api.responses import failure
        from app.middleware.access import current_user
        base = current_app.extensions["store"]

        def run(tx):
            actor = current_user() or {}
            fresh = tx.find_one("users", {"_id": actor.get("_id"), "active": {"$ne": False}})
            if not fresh or fresh.get("role_id") != actor.get("role_id"):
                raise PublicationError("Account authority changed; authenticate again", 403)
            reference = kwargs.get("order_id")
            for key, collection in (("payment_id", "payments"), ("incentive_id", "incentives")):
                if kwargs.get(key):
                    row = tx.find_one(collection, {"_id": kwargs[key]}) or {}
                    reference = row.get("order_id") or row.get("oc_id")
            if not reference:
                payload = request.get_json(silent=True) or {}
                reference = payload.get("order_id") or payload.get("oc_id")
            if reference:
                source, final = source_order(tx, str(reference))
                if not source and not final and function.__name__ == "cancel_incentive":
                    # Existing explicit orphan-cancellation remains available;
                    # there is no source to publish or reactivate. Serialize
                    # against the orphan itself, preserving its audit history.
                    tx.update_one("incentives", {"_id": kwargs.get("incentive_id")}, {"commission_lifecycle_revision": str(uuid4())})
                else:
                    lock_source(tx, str(reference))
            response = function(*args, **kwargs)
            status = response[1] if isinstance(response, tuple) else response.status_code
            if status >= 400:
                raise _AbortResponse(response)
            return response
        try:
            return atomic(base, run)
        except _AbortResponse as exc:
            return exc.response
        except PublicationError as exc:
            return failure(str(exc), status=exc.status, error=exc.code)
    return wrapped


def validate_allocations(store, incentive):
    from app.finance.calculation import CalculationError, decimal_value, sum_amounts
    def amount(value):
        try:
            return decimal_value(value, "Commission publication amount")
        except CalculationError as exc:
            raise PublicationError("Invalid stored commission amount requires explicit review", 409, "COMMISSION_PUBLICATION_INCOMPLETE") from exc
    lines = incentive.get("incentive_lines") or []
    rows = store.list("incentive_allocations", {"incentive_id": incentive["_id"]}, limit=100_000)[0]
    expected = {":".join(str(value or "-") for value in (incentive["_id"], line.get("oc_line_id"),
        line.get("recipient_type"), line.get("recipient_user_id") or line.get("customer_id"))) for line in lines}
    if len(expected) != len(lines) or len(rows) != len(expected) or {row.get("allocation_key") for row in rows} != expected:
        raise PublicationError("Existing commission allocation set is incomplete; explicit review is required", 409, "COMMISSION_PUBLICATION_INCOMPLETE")
    keyed = {":".join(str(value or "-") for value in (incentive["_id"], line.get("oc_line_id"),
        line.get("recipient_type"), line.get("recipient_user_id") or line.get("customer_id"))): line for line in lines}
    for row in rows:
        line = keyed[row["allocation_key"]]
        if (row.get("order_id") != incentive.get("order_id") or row.get("oc_id") != incentive.get("oc_id")
                or row.get("recipient_type") != line.get("recipient_type")
                or row.get("recipient_user_id") != line.get("recipient_user_id")
                or amount(row.get("incentive_amount_decimal", row.get("incentive_amount")))
                   != amount(line.get("incentive_amount_decimal", line.get("incentive_amount")))):
            raise PublicationError("Commission allocation differs from its calculation snapshot; explicit review is required", 409, "COMMISSION_PUBLICATION_INCOMPLETE")
    if incentive.get("gross_incentive_amount_decimal") is not None:
        internal = [amount(line.get("incentive_amount_decimal", line.get("incentive_amount"))) for line in lines if line.get("recipient_type") != "CUSTOMER"]
        if sum_amounts(internal) != amount(incentive["gross_incentive_amount_decimal"]):
            raise PublicationError("Internal commission total does not reconcile", 409, "COMMISSION_PUBLICATION_INCOMPLETE")
    if incentive.get("commission_ledger_version") == 1:
        from app.finance.ledger import validate_ledger
        validate_ledger(store, incentive)
    return rows


def reconcile_activation(store, reference, *, actor=None):
    """Use persisted confirmed receipts; do not recalculate commission money."""
    from app.finance.service import PAYMENT_STATUS_CONFIRMED
    require_receipt_source_live(store, reference)
    source, final = source_order(store, reference)
    if source and source.get("final_oc_id"):
        final = store.find_one("order_confirmations", {"_id": source["final_oc_id"]}) or final
    transaction = final or source
    if not transaction:
        raise PublicationError("Source transaction not found", 404)
    if str(transaction.get("status") or "").upper() in {"CANCELLED", "DELETED"}:
        raise PublicationError("Cancelled or deleted source requires an explicit adjustment workflow")
    references = {str(reference), str(transaction["_id"])}
    if source:
        references.add(str(source["_id"]))
    incentives = store.list("incentives", {"$or": [{key: value} for key in ("order_id", "oc_id") for value in references]}, limit=100_000)[0]
    if len(incentives) > 1:
        raise PublicationError("Multiple historical commission snapshots reference this source; explicit review is required")
    if not incentives:
        return None
    incentive = incentives[0]
    if str(incentive.get("status") or "").upper() == "CANCELLED":
        raise PublicationError("Cancelled commission cannot be activated")
    # Existing activation/paid history is never overwritten by retries.
    if incentive.get("incentive_activation_date") or incentive.get("payment_confirmation_date") or str(incentive.get("status") or "").upper() == "PAID":
        return incentive
    receipts = store.list("payments", {"$or": [{key: value} for key in ("order_id", "oc_id") for value in references]}, limit=100_000)[0]
    from app.finance.receipt_policy import is_legacy_zero_confirmed_receipt, receipt_eur
    confirmed = [row for row in receipts if str(row.get("status") or "").upper() == PAYMENT_STATUS_CONFIRMED
                 and not is_legacy_zero_confirmed_receipt(row)]
    if not confirmed:
        return incentive
    for row in confirmed:
        receipt_eur(row)
        if row.get("currency", "EUR") != "EUR" or any(str(row[key]) not in references for key in ("order_id", "oc_id") if row.get(key)):
            raise PublicationError("Confirmed receipt currency or source references require review")
        customer_id = transaction.get("customer_id") or transaction.get("customer_company_id") or transaction.get("company_id")
        if row.get("customer_id") and row["customer_id"] != customer_id:
            raise PublicationError("Confirmed receipt and commission customer do not match")
    from app.repositories.store import ensure_utc
    from datetime import timedelta
    if any(ensure_utc(row.get("confirmed_at")) is None for row in confirmed):
        raise PublicationError("Confirmed receipt has no valid confirmation timestamp; explicit review is required")
    payment = min(confirmed, key=lambda row: (ensure_utc(row["confirmed_at"]), str(row["_id"])))
    confirmed_at = ensure_utc(payment["confirmed_at"])
    changes = {"status": "ACTIVE", "payment_confirmation_date": confirmed_at,
        "incentive_activation_date": confirmed_at, "incentive_due_date": confirmed_at + timedelta(days=30),
        "financial_locked": True, "activation_payment_id": payment["_id"]}
    if incentive.get("commission_publication_state") == "PUBLISHED":
        rows = validate_allocations(store, incentive)
        if any(str(row.get("status") or "").upper() in {"CANCELLED", "PAID"} for row in rows):
            raise PublicationError("Terminal commission allocation requires review")
        for row in rows:
            store.update_one("incentive_allocations", {"_id": row["_id"]}, changes)
    result = store.update_one("incentives", {"_id": incentive["_id"]}, changes)
    if actor:
        audit_event(store, actor, "incentive.activated", "incentive", incentive["_id"], {"order_id": incentive.get("order_id"), "payment_id": payment["_id"]})
    return result


def confirm_receipt(store, payment_id, actor):
    from app.finance.service import PAYMENT_STATUS_AWAITING, PAYMENT_STATUS_CONFIRMED, sync_order_payment_state

    def run(tx):
        fresh = tx.find_one("users", {"_id": actor.get("_id"), "active": {"$ne": False}})
        if not fresh or fresh.get("role_id") != "superadmin":
            raise PublicationError("Only a Superadmin can confirm bank receipt", 403, "superadmin_required")
        payment = tx.find_one("payments", {"_id": payment_id})
        if not payment:
            raise PublicationError("Payment not found", 404)
        reference = str(payment.get("order_id") or payment.get("oc_id") or "")
        source = lock_source(tx, reference)
        require_receipt_source_live(tx, reference)
        from app.finance.receipt_policy import invoice_eur
        invoice_eur(source, strict_currency=True)
        if payment.get("status") == PAYMENT_STATUS_CONFIRMED:
            from app.finance.quote_allocation import maybe_lock
            maybe_lock(tx, source, actor=actor)
            return {"payment": payment, "order": source, "incentive": None, "repeated": True}
        if payment.get("status") not in {PAYMENT_STATUS_AWAITING, "AWAITING BANK CONFIRMATION"}:
            raise PublicationError("Payment is not awaiting confirmation")
        from app.finance.receipt_policy import receipt_eur
        receipt_eur(payment, strict_currency=True)
        if payment.get("customer_id") and payment["customer_id"] != (source.get("customer_id") or source.get("customer_company_id") or source.get("company_id")):
            raise PublicationError("Receipt and source customer do not match")
        for field in ("order_id", "oc_id"):
            if payment.get(field):
                linked, linked_final = source_order(tx, str(payment[field]))
                linked = linked or linked_final
                if not linked or linked["_id"] != source["_id"]:
                    raise PublicationError("Receipt source references are inconsistent")
        now = utcnow()
        row = tx.update_one("payments", {"_id": payment_id}, {"status": PAYMENT_STATUS_CONFIRMED,
            "confirmed_by_user_id": actor["_id"], "confirmed_at": now, "financial_locked": True,
            "audit": [*(payment.get("audit") or []), {"action": "confirmed", "by": actor["_id"], "at": now}]})
        order = sync_order_payment_state(tx, reference) or source
        incentive = reconcile_activation(tx, reference, actor=actor)
        from app.finance.quote_allocation import maybe_lock
        maybe_lock(tx, source, actor=actor)
        audit_event(tx, actor, "payment.confirm", "payment", payment_id, {"order_id": reference, "incentive_id": (incentive or {}).get("_id")})
        from app.finance.effects import enqueue
        enqueue(tx, "receipt_notification", payment_id, f"payment-confirmed:{payment_id}", actor["_id"])
        return {"payment": row, "order": order, "incentive": incentive, "repeated": False}
    return atomic(store, run)


def publish_final(store, order_id, actor, prepare):
    """Commit source + final OC + Step 2 snapshots + every allocation together."""
    from app.finance.service import create_incentive_for_order, payment_rollup

    def run(tx):
        fresh = tx.find_one("users", {"_id": actor.get("_id"), "active": {"$ne": False}})
        if not fresh or fresh.get("role_id") != "superadmin":
            raise PublicationError("Only a Superadmin can finalize an Order", 403, "superadmin_required")
        source = lock_source(tx, order_id)
        require_receipt_source_live(tx, order_id)
        if source["_id"] != order_id or not tx.find_one("orders", {"_id": order_id}):
            raise PublicationError("Working Order not found", 404)
        if str(source.get("record_type") or "").upper() == "ORDER_CONFIRMATION":
            raise PublicationError("Historical OC cannot be republished as a working Order")
        existing = tx.find_one("order_confirmations", {"source_order_id": source["_id"]})
        if existing:
            if existing.get("commission_publication_state") not in {None, "PUBLISHED"}:
                raise PublicationError("Incomplete stored publication state requires explicit review", 409, "COMMISSION_PUBLICATION_INCOMPLETE")
            if str(existing.get("status") or "").upper() in {"CANCELLED", "DELETED"}:
                raise PublicationError("Cancelled or deleted OC cannot be republished")
            incentive = tx.find_one("incentives", {"order_id": existing["_id"]})
            if not incentive:
                raise PublicationError("Existing final OC has no commission snapshot; explicit review is required", 409, "COMMISSION_PUBLICATION_INCOMPLETE")
            ledger_versions = [row.get("commission_ledger_version") for row in (source, existing, incentive)]
            if any(version is not None for version in ledger_versions) and ledger_versions != [1, 1, 1]:
                raise PublicationError("Ledger publication versions are incomplete or unsupported; explicit review is required", 409, "LEDGER_PUBLICATION_INCOMPLETE")
            if existing.get("commission_publication_state") == "PUBLISHED":
                if incentive.get("commission_publication_state") != "PUBLISHED" or incentive.get("commission_publication_id") != existing.get("commission_publication_id"):
                    raise PublicationError("Publication references differ; explicit review is required", 409, "COMMISSION_PUBLICATION_INCOMPLETE")
                validate_allocations(tx, incentive)
            if str(incentive.get("status") or "").upper() == "CANCELLED":
                raise PublicationError("Cancelled commission cannot be republished")
            return {"final": existing, "created": False}
        if source.get("finalized") or source.get("final_oc_id"):
            raise PublicationError("Finalized source has inconsistent publication references; explicit review is required")
        if str(source.get("status") or "").upper() in {"CANCELLED", "DELETED"}:
            raise PublicationError("Cancelled or deleted Order cannot be finalized")
        if tx.find_one("incentives", {"$or": [{"order_id": source["_id"]}, {"oc_id": source["_id"]}]}):
            raise PublicationError("Existing historical commission must be reviewed; no recalculation was performed")
        if not (source.get("lines") or source.get("products_snapshot")):
            raise PublicationError("A working Order must contain at least one item", 422, "ORDER_REQUIRES_ITEM")
        receipts = tx.list("payments", {"$or": [{"order_id": source["_id"]}, {"oc_id": source["_id"]}]}, limit=100_000)[0]
        rollup = payment_rollup(source, receipts, strict_currency=True)
        terms = str(source.get("payment_terms") or "Advance").strip()
        if terms == "Advance" and rollup["invoice_status"] != "PAID":
            raise PublicationError("Advance orders require a confirmed payment before finalization", 409, "PAYMENT_CONFIRMATION_REQUIRED", rollup)
        if terms != "Advance" and not source.get("materials_ready_for_dispatch"):
            raise PublicationError("Materials must be marked ready for dispatch before finalization", 409, "MATERIALS_READY_REQUIRED")
        final_record = prepare(tx, source)
        final_record["_id"] = str(uuid5(NAMESPACE_URL, f"moneda-final-oc:{source['_id']}"))
        operation_id = f"commission-publication:{source['_id']}"
        final_record.update(commission_publication_id=operation_id, commission_publication_state="PUBLISHING")
        final = tx.insert_one("order_confirmations", final_record)
        salesperson = tx.find_one("users", {"_id": source.get("salesperson_id") or source.get("created_by_user_id")})
        from app.finance.quote_allocation import bind_initial, bind_publication
        allocation = bind_initial(tx, source, final)
        incentive = (create_incentive_for_order(tx, final, salesperson, quote_allocation=allocation) if allocation is not None
                     else create_incentive_for_order(tx, final, salesperson))
        rows = validate_allocations(tx, incentive)
        metadata = {"commission_publication_id": operation_id, "commission_publication_state": "PUBLISHED", "commission_ledger_version": 1,
                    "source_order_id": source["_id"], "final_oc_id": final["_id"]}
        for row in rows:
            tx.update_one("incentive_allocations", {"_id": row["_id"]}, metadata)
        incentive = tx.update_one("incentives", {"_id": incentive["_id"]}, metadata)
        from app.finance.ledger import append_accruals
        append_accruals(tx, incentive, actor)
        incentive = reconcile_activation(tx, final["_id"], actor=actor) or incentive
        now = final["finalized_at"]
        final = tx.update_one("order_confirmations", {"_id": final["_id"]}, {
            **metadata, "finalization_state": "FINALIZED", "incentive_id": incentive["_id"],
            "incentive_status": incentive.get("status", "PENDING PAYMENT"),
            "incentive_amount": incentive.get("gross_incentive_amount", 0)})
        tx.update_one("orders", {"_id": source["_id"]}, {**metadata, "finalized": True, "locked": True,
            "lifecycle_state": "FINALIZED", "order_status": "FINALIZED", "finalized_at": now,
            "finalized_by": actor["_id"], "finalization_id": final["_id"]})
        quotation_id = str(source.get("quotation_id") or source.get("source_quotation_id") or "")
        if quotation_id:
            tx.update_one("quotations", {"_id": quotation_id}, {"converted_oc_id": final["_id"],
                "converted_oc_number": final.get("oc_number"), "final_oc_id": final["_id"], "finalized_at": now})
        if allocation is not None:
            bind_publication(tx, incentive)
        audit_event(tx, actor, "order.finalized", "order_confirmation", final["_id"],
                    {"source_order_id": source["_id"], "commission_publication_id": operation_id})
        from app.finance.effects import enqueue
        for kind in ("oc_pdf", "oc_archive"):
            enqueue(tx, kind, final["_id"], operation_id, actor["_id"], int(final.get("version") or 1))
        return {"final": final, "created": True}
    return atomic(store, run)
