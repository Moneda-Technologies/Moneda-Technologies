"""Durable, bounded login-alert delivery outside the authentication response.

OTP and approval-link emails deliberately keep their existing synchronous path.
"""
from datetime import timedelta
import secrets
import threading

from flask import current_app

from app.repositories.store import utcnow


def queue_login_email(*, recipients, subject, html, request_id, device):
    store = current_app.extensions["store"]
    event_id = device.get("latest_login_event_id")
    job_id = f"login-alert:{event_id or request_id}"
    now = utcnow()
    # No credentials or approval bearer links are ever queued here. Precise
    # email content is removed on success; its one-day TTL schedules eventual
    # cleanup (MongoDB TTL deletion is asynchronous).
    store.upsert_one("security_email_outbox", {"_id": job_id}, {
        "user_id": device.get("user_id"), "login_event_id": event_id,
        "state": "pending", "attempts": 0, "next_attempt_at": now,
        "expires_at": now + timedelta(days=1),
        "payload": {"to": recipients, "subject": subject, "html": html, "request_id": request_id},
    })
    worker = current_app.extensions.get("security_email_worker")
    if worker:
        worker.wake.set()
    current_app.logger.info("login_security_email queued=true")


class SecurityEmailWorker:
    def __init__(self, app):
        self.app = app
        self.wake = threading.Event()
        self.stop = threading.Event()

    def deliver_one(self):
        with self.app.app_context():
            store = self.app.extensions["store"]
            now = utcnow()
            query = {"expires_at": {"$gt": now}, "$or": [
                {"state": "pending", "next_attempt_at": {"$lte": now}},
                {"state": "sending", "lease_until": {"$lte": now}},
            ]}
            rows, _ = store.list("security_email_outbox", query, limit=1, direction=1)
            if not rows:
                return False
            row = rows[0]
            claim = secrets.token_hex(16)
            job = store.update_one("security_email_outbox", {"_id": row["_id"], **query}, {
                "state": "sending", "claim": claim, "lease_until": now + timedelta(minutes=5),
                "attempts": int(row.get("attempts", 0)) + 1,
            })
            if not job:
                return True
            try:
                self.app.extensions["email_service"].send(purpose="general", **job["payload"])
            except Exception as exc:
                attempts = int(job["attempts"])
                state = "failed" if attempts >= 5 else "pending"
                changes = {"state": state, "next_attempt_at": now + timedelta(seconds=min(300, 5 * 2 ** attempts))}
                if state == "failed":
                    changes["payload"] = None
                store.update_one("security_email_outbox", {"_id": row["_id"], "claim": claim}, changes)
                # Provider errors may contain content or credentials. Record
                # only the class; the existing mail service owns diagnostics.
                self.app.logger.warning("login_security_email delivered=false retry_pending=%s error_class=%s", state == "pending", type(exc).__name__)
            else:
                store.update_one("security_email_outbox", {"_id": row["_id"], "claim": claim},
                                 {"state": "sent", "sent_at": utcnow(), "payload": None})
                self.app.logger.info("login_security_email delivered=true")
            return True

    def run(self):
        while not self.stop.is_set():
            try:
                while not self.stop.is_set() and self.deliver_one():
                    pass
            except Exception as exc:
                self.app.logger.warning("login_security_email worker_error=%s", type(exc).__name__)
            self.wake.wait(5)
            self.wake.clear()


def initialize_security_email_worker(app):
    if not app.config.get("LOGIN_SECURITY_EMAIL_ASYNC") or app.testing:
        return
    worker = SecurityEmailWorker(app)
    app.extensions["security_email_worker"] = worker
    threading.Thread(target=worker.run, name="moneda-login-email", daemon=True).start()
