from datetime import timedelta
import threading

from werkzeug.security import generate_password_hash

from app.communication.security_outbox import SecurityEmailWorker, queue_login_email
from app.repositories.store import utcnow


def queued_login(app):
    app.config["LOGIN_SECURITY_EMAIL_ASYNC"] = True
    store = app.extensions["store"]
    store.insert_one("users", {"_id": "outbox-user", "username": "outbox-user", "role_id": "admin", "active": True,
                               "password_hash": generate_password_hash("Synthetic-Password-123")})
    client = app.test_client()
    response = client.post("/api/v1/auth/login", json={"identifier": "outbox-user", "password": "Synthetic-Password-123"})
    assert response.status_code == 200
    assert client.get("/api/v1/me").status_code == 200
    return store, store.find_one("security_email_outbox", {"user_id": "outbox-user"})


def test_login_response_never_waits_for_email_provider(app, monkeypatch):
    original = app.extensions["email_service"].send
    def unexpected(**kwargs):
        raise AssertionError("Mail provider must not run on the login response path")
    monkeypatch.setattr(app.extensions["email_service"], "send", unexpected)
    store, job = queued_login(app)
    assert job["state"] == "pending" and job["attempts"] == 0
    assert not app.extensions["email_provider"].messages
    event = store.find_one("login_events", {"_id": job["login_event_id"]})
    assert f"{event['latitude']}, {event['longitude']}" in job["payload"]["html"]
    monkeypatch.setattr(app.extensions["email_service"], "send", original)
    assert SecurityEmailWorker(app).deliver_one()
    assert len(app.extensions["email_provider"].messages) == 1
    sent = store.find_one("security_email_outbox", {"_id": job["_id"]})
    assert sent["state"] == "sent" and sent["payload"] is None


def test_failed_delivery_survives_and_retries(app, monkeypatch):
    store, job = queued_login(app)
    original = app.extensions["email_service"].send
    def unavailable(**kwargs):
        raise RuntimeError("Synthetic outage")
    monkeypatch.setattr(app.extensions["email_service"], "send", unavailable)
    worker = SecurityEmailWorker(app)
    assert worker.deliver_one()
    assert store.find_one("security_email_outbox", {"_id": job["_id"]})["state"] == "pending"
    assert not worker.deliver_one()
    store.update_one("security_email_outbox", {"_id": job["_id"]}, {"next_attempt_at": utcnow() - timedelta(seconds=1)})
    monkeypatch.setattr(app.extensions["email_service"], "send", original)
    assert SecurityEmailWorker(app).deliver_one()
    assert store.find_one("security_email_outbox", {"_id": job["_id"]})["attempts"] == 2


def test_multiple_workers_do_not_send_same_claim(app, monkeypatch):
    store, job = queued_login(app)
    started, release = threading.Event(), threading.Event()
    calls = []
    def slow_mail(**kwargs):
        calls.append(True)
        started.set()
        assert release.wait(3)
        return {"id": "synthetic-message"}
    monkeypatch.setattr(app.extensions["email_service"], "send", slow_mail)
    first = threading.Thread(target=SecurityEmailWorker(app).deliver_one)
    first.start()
    try:
        assert started.wait(3)
        assert not SecurityEmailWorker(app).deliver_one()
        assert len(calls) == 1
    finally:
        release.set()
        first.join(3)
    assert store.find_one("security_email_outbox", {"_id": job["_id"]})["state"] == "sent"


def test_expired_job_is_not_delivered(app):
    store, job = queued_login(app)
    store.update_one("security_email_outbox", {"_id": job["_id"]}, {"expires_at": utcnow() - timedelta(seconds=1)})
    assert not SecurityEmailWorker(app).deliver_one()
    assert not app.extensions["email_provider"].messages


def test_retry_enqueue_is_idempotent_per_event(app):
    store, job = queued_login(app)
    assert SecurityEmailWorker(app).deliver_one()
    with app.app_context():
        queue_login_email(recipients=job["payload"]["to"], subject=job["payload"]["subject"], html=job["payload"]["html"],
                          request_id="different-trace", device={"user_id": "outbox-user", "latest_login_event_id": job["login_event_id"]})
    assert store.count("security_email_outbox", {}) == 1
    assert store.find_one("security_email_outbox", {"_id": job["_id"]})["state"] == "sent"
    assert not SecurityEmailWorker(app).deliver_one()


def test_exhausted_retry_scrubs_email_payload(app, monkeypatch):
    store, job = queued_login(app)
    store.update_one("security_email_outbox", {"_id": job["_id"]}, {"attempts": 4})
    def unavailable(**kwargs):
        raise RuntimeError("Synthetic outage")
    monkeypatch.setattr(app.extensions["email_service"], "send", unavailable)
    assert SecurityEmailWorker(app).deliver_one()
    failed = store.find_one("security_email_outbox", {"_id": job["_id"]})
    assert failed["state"] == "failed" and failed["payload"] is None
    assert not SecurityEmailWorker(app).deliver_one()


def test_abandoned_claim_is_recovered_after_lease(app):
    store, job = queued_login(app)
    store.update_one("security_email_outbox", {"_id": job["_id"]}, {
        "state": "sending", "attempts": 1, "lease_until": utcnow() - timedelta(seconds=1),
    })
    assert SecurityEmailWorker(app).deliver_one()
    sent = store.find_one("security_email_outbox", {"_id": job["_id"]})
    assert sent["state"] == "sent" and sent["attempts"] == 2
