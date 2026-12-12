"""Durable derived work. Financial commands enqueue; recovery never replays them."""
from datetime import timedelta
from uuid import uuid4
import base64
from html import escape

from flask import current_app
from app.repositories.store import utcnow

COLLECTION = "commission_effects"


class TerminalEffectError(RuntimeError):
    pass


def enqueue(tx, kind, source_id, reference, actor_id, version=1, intent=None):
    key = f"{kind}:{reference}:{version}" + (f":{intent}" if intent else "")
    return tx.upsert_one(COLLECTION, {"_id": key}, {
        "effect_type": kind, "source_id": source_id, "financial_reference": reference,
        "source_version": version, "actor_id": actor_id, "idempotency_key": key,
        "correlation_id": key, "status": "pending", "attempts": 0,
        "next_retry_at": utcnow(), "last_error": None,
    })


def _source(store, job):
    collection = "payments" if job["effect_type"] == "receipt_notification" else "order_confirmations"
    row = store.find_one(collection, {"_id": job["source_id"]})
    if not row:
        raise TerminalEffectError("source missing")
    if collection == "order_confirmations" and (row.get("commission_publication_id") != job["financial_reference"] or int(row.get("version") or 1) != job["source_version"]):
        raise TerminalEffectError("source reference changed")
    if collection == "payments" and (row.get("status") != "CONFIRMED" or
            job["financial_reference"] != f"payment-confirmed:{row['_id']}"):
        raise TerminalEffectError("receipt confirmation changed")
    return row


def perform(store, job):
    row = _source(store, job)
    kind = job["effect_type"]
    if kind in {"oc_pdf", "oc_archive"}:
        from app.orders.routes import _record_order_version, render_order_confirmation_pdf
        from app.services.document_archive import archive_version
        version_id = f"{row['_id']}-v{job['source_version']:02d}"
        if kind == "oc_pdf":
            version = _record_order_version(store, row,
                actor=store.find_one("users", {"_id": job["actor_id"]}) or {"_id": job["actor_id"]},
                reason="Final order confirmation")
            if not version.get("pdf"):
                # Older helpers can persist a version with no PDF on render failure.
                content = render_order_confirmation_pdf({**row, "signature_snapshot": version.get("signature_snapshot")})
                if not content:
                    raise RuntimeError("PDF unavailable")
                version = store.update_one("order_versions", {"_id": version_id}, {"pdf": content})
            content = version["pdf"]
            # Use the existing canonical identity/contract (see _ensure_order_pdf).
            from app.orders.routes import _order_pdf_id
            document_id = _order_pdf_id(str(row["_id"]))
            store.upsert_one("order_documents", {"_id": document_id}, {
                "order_id": row["_id"], "document_type": "order_confirmation",
                "filename": f"{row.get('order_number') or row['_id']}.pdf", "content_type": "application/pdf",
                "content_base64": base64.b64encode(content).decode("ascii"),
            })
            store.update_one("order_confirmations", {"_id": row["_id"]}, {
                "oc_pdf_document_id": document_id, "oc_pdf_filename": f"{row.get('order_number') or row['_id']}.pdf",
                "oc_pdf_status": "Generated", "document_status": "Generated",
                "oc_pdf_generated_at": version.get("created_at"),
            })
            store.upsert_one("audit_logs", {"_id": f"pdf-generated:{document_id}"}, {
                "user_id": job["actor_id"], "action": "order.pdf_generated", "entity": "order",
                "entity_id": row["_id"], "timestamp": utcnow(), "metadata": {"document_id": document_id},
            })
        else:
            version = store.find_one("order_versions", {"_id": version_id})
            if not version or not version.get("pdf"):
                raise RuntimeError("PDF dependency pending")
            owner_id = row.get("source_quotation_owner_id") or row.get("created_by_user_id") or row.get("salesperson_id") or job["actor_id"]
            owner = store.find_one("users", {"_id": owner_id}) or {"_id": owner_id}
            customer_id = row.get("customer_id") or row.get("customer_company_id") or row.get("company_id")
            result = archive_version(store, current_app.extensions["workdrive"], collection="order_versions",
                version=version, owner_user=owner, document_type="order", document_id=row["_id"],
                document_number=str(row.get("order_number") or row["_id"]),
                customer=store.find_one("customers", {"_id": customer_id}) if customer_id else None)
            if result.get("workdrive_sync_status") != "SYNCED":
                raise RuntimeError("Archive not synchronized")
    elif kind in {"oc_notification", "oc_status_notification"}:
        from app.orders.routes import _deliver_order_email, _order_to_recipients
        if not _order_to_recipients(row):
            raise TerminalEffectError("recipient missing")
        content = None
        if kind == "oc_notification":
            version = store.find_one("order_versions", {"_id": f"{row['_id']}-v{job['source_version']:02d}"})
            if not version or not version.get("pdf"):
                raise RuntimeError("PDF dependency pending")
            content = version["pdf"]
        return _deliver_order_email(row, "order_confirmation" if kind == "oc_notification" else "order_status", content,
            recovery_id=job["_id"], actor_id=job["actor_id"])
    elif kind == "receipt_notification":
        from app.finance.publication import source_order
        from app.finance.routes import _payment_recipients, _configured_payment_cc_bcc
        from app.finance.service import money
        order, final = source_order(store, str(row.get("order_id") or row.get("oc_id") or ""))
        order = order or final
        if not order:
            raise TerminalEffectError("order missing")
        recipients = _payment_recipients(order, row)
        if not recipients:
            raise TerminalEffectError("recipient missing")
        current_app.extensions["email_service"].send(purpose="order", to=recipients,
            subject=f"Payment confirmation {order.get('order_number', order['_id'])} - Moneda Technologies",
            html=f"<p>Payment of <strong>EUR {money(row.get('amount')):.2f}</strong> has been confirmed for Order Confirmation <strong>{escape(str(order.get('order_number') or order['_id']))}</strong>.</p><p>Payment date: {escape(str(row.get('payment_date') or ''))}<br>UTR/reference: {escape(str(row.get('utr') or row.get('reference_number') or 'Not provided'))}</p>",
            cc=_configured_payment_cc_bcc(order)[0], bcc=_configured_payment_cc_bcc(order)[1],
            customer_facing=True, request_id=f"payment-confirmed-{row['_id']}")
        store.upsert_one("email_logs", {"_id": job["_id"]}, {"payment_id": row["_id"],
            "order_id": row.get("order_id"), "message_type": "payment_confirmation", "status": "sent"})
    else:
        raise TerminalEffectError("unsupported effect")


def run_job(app, key, handler=None):
    """Claim via conditional write; never put external I/O in a retrying transaction."""
    with app.app_context():
        store = app.extensions["store"]
        now = utcnow()
        row = store.find_one(COLLECTION, {"_id": key})
        if not row:
            return None
        query = {"_id": key, "$or": [
            {"status": {"$in": ["pending", "retryable_failure"]}, "next_retry_at": {"$lte": now}},
            {"status": "processing", "lease_until": {"$lte": now}},
        ]}
        claim = str(uuid4())
        job = store.update_one(COLLECTION, query, {"status": "processing", "claim": claim,
            "lease_until": now + timedelta(minutes=15), "attempts": row["attempts"] + 1})
        if not job:
            return row
        try:
            delivery = (handler or perform)(store, job)
        except Exception as exc:
            terminal = isinstance(exc, TerminalEffectError)
            changes = {"status": "terminal_failure" if terminal else "retryable_failure",
                # Fixed codes only: exceptions/provider text may contain secrets.
                "last_error": "SOURCE_REVIEW_REQUIRED" if terminal else "DELIVERY_RETRY_REQUIRED",
                "next_retry_at": now + timedelta(seconds=min(3600, 10 * 2 ** min(job["attempts"], 8)))}
        else:
            changes = {"status": "completed", "last_error": None, "completed_at": utcnow(), "next_retry_at": None}
            if isinstance(delivery, dict):
                changes["delivery_id"] = delivery.get("id")
                changes["diagnostic_id"] = delivery.get("diagnostic_id")
        return store.update_one(COLLECTION, {"_id": key, "status": "processing", "claim": claim}, changes)


def drain(app, limit=50):
    with app.app_context():
        store = app.extensions["store"]
        now = utcnow()
        rows, _ = store.list(COLLECTION, {"$or": [
            {"status": {"$in": ["pending", "retryable_failure"]}, "next_retry_at": {"$lte": now}},
            {"status": "processing", "lease_until": {"$lte": now}}]}, limit=limit, direction=1)
        return [run_job(app, row["_id"]) for row in rows]


def register_recovery_cli(app):
    import click
    @app.cli.command("recover-commission-effects")
    @click.option("--limit", type=click.IntRange(1, 1000), default=50)
    def recover(limit):
        """Drain due derived work only; never replay financial commands."""
        results = drain(app, limit)
        counts = {state: sum(bool(row and row.get("status") == state) for row in results)
            for state in ("completed", "retryable_failure", "terminal_failure", "processing")}
        click.echo(f"Processed {len(results)} recovery records: {counts}")


def attempt_job(app, key):
    try:
        return run_job(app, key)
    except Exception:
        # Claim/ack storage failures leave the original durable pending/leased row.
        app.logger.warning("commission_effect recovery_required=true")
        return {"status": "retryable_failure"}
