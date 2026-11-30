import re

import pytest
from flask import Flask

from app.middleware.client_ip import TrustedProxyFix, get_client_ip, normalize_public_ip
from app.devices.service import safe_device


@pytest.mark.parametrize("value,expected", [
    ("8.8.8.8", "8.8.8.8"), ("2606:4700:4700::1111", "2606:4700:4700::1111"),
    ("::ffff:8.8.8.8", "8.8.8.8"), ("127.0.0.1", None), ("10.1.2.3", None),
    ("172.16.0.1", None), ("192.168.1.1", None), ("100.64.0.1", None),
    ("169.254.1.1", None), ("::1", None), ("fe80::1", None), ("fc00::1", None),
    ("2001:db8::1", None), ("198.51.100.1", None), ("224.0.0.1", None),
    ("ff02::1", None), ("2606:4700::1111%eth0", None), ("8.8.8.8:443", None),
    ("garbage", None), (None, None),
])
def test_public_address_validation(value, expected):
    assert normalize_public_ip(value) == expected


def ip_app(hops=1, networks="127.0.0.1,10.0.0.0/24", real_ip=False, cloudflare=""):
    app = Flask(__name__)
    app.config.update(TRUSTED_PROXY_HOPS=hops, TRUSTED_PROXY_IPS=networks,
                      TRUSTED_PROXY_USE_X_REAL_IP=real_ip, CLOUDFLARE_PROXY_IPS=cloudflare)
    app.wsgi_app = TrustedProxyFix(app.wsgi_app, app.config)

    @app.get("/")
    def address():
        return {"ip_address": get_client_ip()}
    return app.test_client()


@pytest.mark.parametrize("hops,peer,xff,expected", [
    (1, "127.0.0.1", "8.8.8.8", "8.8.8.8"),
    (1, "127.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1111"),
    (1, "127.0.0.1", "1.1.1.1, 8.8.8.8", "8.8.8.8"),
    (2, "127.0.0.1", "1.1.1.1, 8.8.8.8, 10.0.0.2", "8.8.8.8"),
    (2, "127.0.0.1", "8.8.8.8, 9.9.9.9", None),
    (2, "127.0.0.1", "8.8.8.8", None),
    (1, "127.0.0.1", "8.8.8.8, bad", None),
    (1, "127.0.0.1", "", None),
    (1, "127.0.0.1", "10.0.0.2", None),
    (1, "8.8.4.4", "1.1.1.1", "8.8.4.4"),
    (0, "127.0.0.1", "8.8.8.8", None),
])
def test_trusted_proxy_boundary(hops, peer, xff, expected):
    response = ip_app(hops).get("/", environ_overrides={"REMOTE_ADDR": peer},
                                 headers={"X-Forwarded-For": xff, "X-Real-IP": "1.0.0.1"})
    assert response.json["ip_address"] == expected


def test_x_real_ip_requires_explicit_single_proxy_opt_in():
    assert ip_app(real_ip=True).get("/", headers={"X-Real-IP": "8.8.8.8"}).json["ip_address"] == "8.8.8.8"
    assert ip_app().get("/", headers={"X-Real-IP": "8.8.8.8"}).json["ip_address"] is None
    assert ip_app(real_ip=True).get("/", headers={"X-Real-IP": "8.8.8.8", "X-Forwarded-For": "bad"}).json["ip_address"] is None


@pytest.mark.parametrize("networks,hops", [("", 1), ("0.0.0.0/0", 1), ("::/0", 1), ("bad", 1), ("127.0.0.1", -1)])
def test_invalid_proxy_configuration_rejected(networks, hops):
    with pytest.raises(ValueError):
        ip_app(hops, networks)


def test_duplicate_forwarded_headers_and_ipv6_proxy():
    client = ip_app(1, "::1")
    assert client.get("/", environ_overrides={"REMOTE_ADDR": "::1"},
                      headers=[("X-Forwarded-For", "1.1.1.1"), ("X-Forwarded-For", "8.8.8.8")]).json["ip_address"] == "8.8.8.8"


@pytest.mark.parametrize("role", ["user", "admin"])
@pytest.mark.parametrize("ingress", ["nginx", "cloudflare", "production_vps"])
def test_login_ip_consistent_through_storage_history_and_email(app, monkeypatch, role, ingress):
    from werkzeug.security import generate_password_hash
    from app.devices import geolocation
    store = app.extensions["store"]
    app.config.update(TRUSTED_PROXY_IPS="127.0.0.1", TRUSTED_PROXY_HOPS=1,
                      IP_GEO_PROVIDER="none", DEVICE_ACCESS_MODE="approved_devices_only")
    if ingress == "cloudflare":
        app.config.update(TRUSTED_PROXY_HOPS=2, CLOUDFLARE_PROXY_IPS="173.245.48.0/20")
    if ingress == "production_vps":
        app.config.update(TRUSTED_PROXY_HOPS=2, TRUSTED_PROXY_IPS="172.16.5.5,172.16.5.1")
    app.wsgi_app = TrustedProxyFix(app.wsgi_app, app.config)
    store.insert_one("users", {"_id": "ip-user", "username": "ip-user", "role_id": role,
                               "active": True, "name": "IP User", "email": "ip@example.test",
                               "password_hash": generate_password_hash("Secure123")})
    monkeypatch.setattr(geolocation, "_lookup_uncached", lambda ip: geolocation._empty("test_unavailable"))
    client = app.test_client()
    payload = {"identifier": "ip-user", "password": "Secure123"}
    for ip in ("8.8.8.8", "2606:4700:4700::1111"):
        headers = {"X-Forwarded-For": ip} if ingress == "nginx" else {
            "X-Forwarded-For": f"{ip}, 173.245.48.1", "CF-Connecting-IP": ip,
        }
        if ingress == "production_vps":
            headers = {"X-Forwarded-For": f"1.1.1.1, {ip}, 172.16.5.1", "X-Real-IP": "172.16.5.1",
                       "CF-Connecting-IP": "9.9.9.9"}
        peer = {"REMOTE_ADDR": "172.16.5.5"} if ingress == "production_vps" else {}
        response = client.post("/api/v1/auth/login", json=payload, headers=headers, environ_overrides=peer)
        assert response.status_code == 200
        assert not {"token_hash", "login_approval", "approval_token_hash"}.intersection(response.json["data"])
        device = store.find_one("devices", {"user_id": "ip-user"})
        assert device["ip_address"] == device["public_ip"] == device["last_ip"] == ip
        latest_login = [event for event in device["device_history"] if event["action"] == "DEVICE_LOGIN_ATTEMPT"][-1]
        assert latest_login["ip_address"] == ip
        login_event = store.find_one("login_events", {"_id": device["latest_login_event_id"]})
        assert login_event["ip_address"] == ip
        inspector = app.test_client()
        from auth_helpers import seed_authenticated_session, security_headers
        seed_authenticated_session(app, inspector, "user-demo-admin")
        dashboard = inspector.get("/api/v1/admin/users/ip-user/devices")
        assert dashboard.status_code == 200
        assert dashboard.json["data"]["items"][0]["ip_address"] == ip
        assert client.get("/api/v1/me/device-access").json["data"]["ip_address"] == ip
        events = store.list("audit_logs", {"action": "DEVICE_LOGIN_ATTEMPT"}, limit=100)[0]
        assert events[0]["ip_address"] == events[0]["metadata"]["ip_address"] == ip
        notifications = store.list("notifications", {"type": "device_login_attempt"}, limit=100)[0]
        assert notifications[0]["ip_address"] == ip
        email = app.extensions["email_provider"].messages[-1]
        assert f"Public IP:</strong> {ip}" in email["html"]
        assert "UTC" in email["html"]
        if role == "user":
            attempt = store.list("login_approvals", {"user_id": "ip-user"}, limit=100)[0][0]
            assert attempt["ip_address"] == ip
            token = re.search(r"/device-approval/([^?'\"]+)", email["html"]).group(1)
            decision = inspector.post(f"/api/v1/device-approval/{token}", json={"action": "approve"}, headers=security_headers(inspector))
            assert decision.status_code == 200
            role = "approved-user"
    device = store.find_one("devices", {"user_id": "ip-user"})
    attempts = [event for event in device["device_history"] if event["action"] == "DEVICE_LOGIN_ATTEMPT"]
    assert [event["ip_address"] for event in attempts] == ["8.8.8.8", "2606:4700:4700::1111"]
    # A failed IP determination must not reuse the previous login's address.
    assert client.post("/api/v1/auth/login", json=payload, environ_overrides=peer).status_code == 200
    saved = store.find_one("devices", {"user_id": "ip-user"})
    assert saved["ip_address"] == saved["public_ip"] == saved["last_ip"] == "2606:4700:4700::1111"
    assert saved["current_login_ip"] is None
    login_ips = [event.get("ip_address") for event in store.list("login_events", {"user_id": "ip-user"}, limit=100)[0]]
    assert len(login_ips) == 3
    assert set(login_ips) == {"8.8.8.8", "2606:4700:4700::1111", None}
    assert client.get("/api/v1/me/device-access").json["data"]["ip_address"] is None
    assert "Public IP:</strong> Unavailable" in app.extensions["email_provider"].messages[-1]["html"]


@pytest.mark.parametrize("hops,peer,xff,cf,enabled,expected", [
    (1, "173.245.48.1", "", "8.8.8.8", True, "8.8.8.8"),
    (1, "2606:4700::1", "", "8.8.8.8", True, "8.8.8.8"),
    (2, "127.0.0.1", "1.0.0.1, 8.8.8.8, 173.245.48.1", "8.8.8.8", True, "8.8.8.8"),
    (1, "127.0.0.1", "8.8.8.8", "1.1.1.1", True, "8.8.8.8"),
    (1, "8.8.4.4", "1.1.1.1", "1.0.0.1", True, "8.8.4.4"),
    (1, "173.245.48.1", "8.8.8.8", "1.1.1.1", False, "173.245.48.1"),
    (1, "173.245.48.1", "8.8.8.8", "bad", True, None),
    (1, "173.245.48.1", "8.8.8.8", "192.168.1.1", True, None),
    (1, "173.245.48.1", "8.8.8.8", "1.1.1.1, 8.8.8.8", True, None),
    (2, "127.0.0.1", "8.8.8.8, 9.9.9.9", "1.1.1.1", True, None),
])
def test_cloudflare_headers_require_verified_edge(hops, peer, xff, cf, enabled, expected):
    client = ip_app(hops, cloudflare="173.245.48.0/20,2606:4700::/32" if enabled else "")
    response = client.get("/", environ_overrides={"REMOTE_ADDR": peer},
                          headers={"X-Forwarded-For": xff, "CF-Connecting-IP": cf})
    assert response.json["ip_address"] == expected


def test_cloudflare_allowlist_rejects_non_cloudflare_ranges():
    with pytest.raises(ValueError):
        ip_app(cloudflare="10.0.0.0/8")


def test_ip_diagnostics_logs_only_numeric_network_evidence(app, caplog):
    from app.middleware.client_ip import log_ip_capture
    with app.test_request_context("/", environ_overrides={"REMOTE_ADDR": "127.0.0.1"},
                                  headers={"Authorization": "never-log-this", "X-Forwarded-For": "injected-secret"}):
        with caplog.at_level("INFO"):
            log_ip_capture(stored=False, stage="login_event")
    assert '"raw_remote_addr": "127.0.0.1"' in caplog.text
    assert '"stored": false' in caplog.text
    assert '"connection_ip_kind": "loopback"' in caplog.text
    assert '"X-Forwarded-For": true' in caplog.text
    assert '"X-Real-IP": false' in caplog.text
    assert '"CF-Connecting-IP": false' in caplog.text
    assert "never-log-this" not in caplog.text and "injected-secret" not in caplog.text


def test_production_proxy_diagnostics_capture_normalized_chain_without_header_secrets(caplog):
    from app.middleware.client_ip import log_ip_capture
    app = Flask(__name__)
    app.config.update(TRUSTED_PROXY_IPS="172.16.5.5,172.16.5.1", TRUSTED_PROXY_HOPS=2,
                      TRUSTED_PROXY_PROTO_HOPS=1)
    app.wsgi_app = TrustedProxyFix(app.wsgi_app, app.config)

    @app.get("/")
    def inspect():
        log_ip_capture(stored=False, stage="test")
        return {"ip": get_client_ip()}

    with caplog.at_level("INFO"):
        response = app.test_client().get("/", environ_overrides={"REMOTE_ADDR": "172.16.5.5"}, headers={
            "X-Forwarded-For": "secret-in-untrusted-prefix, 8.8.8.8, 172.16.5.1",
            "X-Real-IP": "172.16.5.1", "CF-Connecting-IP": "do-not-log-cf-header",
            "Authorization": "do-not-log-authorization"})
    assert response.json["ip"] == "8.8.8.8"
    assert '"request_remote_addr": "8.8.8.8"' in caplog.text
    assert '"access_route": ["8.8.8.8", "172.16.5.1"]' in caplog.text
    assert '"forwarded_for": [null, "8.8.8.8", "172.16.5.1"]' in caplog.text
    assert '"cf_connecting_ip": null' in caplog.text
    assert not any(secret in caplog.text for secret in
                   ("secret-in-untrusted-prefix", "do-not-log-cf-header", "do-not-log-authorization"))


def test_localhost_login_does_not_invent_a_public_ip(app, caplog):
    with caplog.at_level("INFO"):
        client = app.test_client()
        assert client.post("/api/v1/auth/demo", json={}).status_code == 200
    device = app.extensions["store"].find_one("devices", {"user_id": "user-demo-admin"})
    event = app.extensions["store"].find_one("login_events", {"_id": device["latest_login_event_id"]})
    assert device["current_login_ip"] is None and event["ip_address"] is None
    assert '"reason": "non_public_peer"' in caplog.text
    assert "Public IP:</strong> Unavailable" in app.extensions["email_provider"].messages[-1]["html"]


def test_ip_storage_failure_is_logged_without_credential_data(app, monkeypatch, caplog):
    original = app.extensions["store"].insert_one
    def unavailable(collection, document):
        if collection == "login_events":
            raise RuntimeError("synthetic-write-failure")
        return original(collection, document)
    monkeypatch.setattr(app.extensions["store"], "insert_one", unavailable)
    with caplog.at_level("INFO"), pytest.raises(RuntimeError):
        app.test_client().post("/api/v1/auth/demo", json={}, environ_overrides={"REMOTE_ADDR": "8.8.8.8"})
    assert '"stored": false' in caplog.text and '"resolved_client_ip": "8.8.8.8"' in caplog.text


def test_https_proxy_login_uses_verified_scheme_and_client_ip(app):
    app.config.update(ENVIRONMENT="production", SESSION_COOKIE_SECURE=True,
                      FRONTEND_ORIGIN="https://calculator.example.test", TRUSTED_PROXY_HOPS=1,
                      TRUSTED_PROXY_PROTO_HOPS=1, TRUSTED_PROXY_IPS="127.0.0.1")
    app.wsgi_app = TrustedProxyFix(app.wsgi_app, app.config)
    client = app.test_client()
    response = client.post("/api/v1/auth/demo", json={}, base_url="http://calculator.example.test",
                           headers={"X-Forwarded-For": "8.8.8.8", "X-Forwarded-Proto": "https"})
    assert response.status_code == 200
    assert client.get("/api/v1/me", base_url="https://calculator.example.test").status_code == 200
    device = app.extensions["store"].find_one("devices", {"user_id": "user-demo-admin"})
    assert device["ip_address"] == "8.8.8.8"


def test_device_activity_preserves_login_snapshot_and_valid_activity_ip(app):
    from datetime import timedelta
    from app.repositories.store import utcnow
    from app.devices.service import touch_current_device_activity
    store = app.extensions["store"]
    device = store.insert_one("devices", {"user_id": "user-demo-admin", "device_status": "approved",
        "token_hash": "synthetic-activity-credential",
        "ip_address": "8.8.8.8", "current_login_ip": "8.8.8.8", "last_activity_ip": "8.8.8.8",
        "last_seen_at": utcnow() - timedelta(hours=1)})
    from app.devices.lifecycle import create_session
    from flask import session
    with app.test_request_context("/"):
        session.update(user_id="user-demo-admin", device_id=device["_id"])
        create_session(store.find_one("users", {"_id": "user-demo-admin"}), device)
        session_values = dict(session)
    for peer in ("8.8.4.4", "127.0.0.1"):
        store.update_one("devices", {"_id": device["_id"]}, {"last_seen_at": utcnow() - timedelta(hours=1)})
        with app.test_request_context("/", environ_overrides={"REMOTE_ADDR": peer}):
            from flask import session
            session.update(session_values)
            touch_current_device_activity()
        saved = store.find_one("devices", {"_id": device["_id"]})
        assert saved["last_activity_ip"] == "8.8.4.4"
        assert saved["current_login_ip"] == saved["ip_address"] == "8.8.8.8"


def test_geolocation_exception_does_not_block_login(app, monkeypatch):
    from app.devices import service
    from werkzeug.security import generate_password_hash
    app.extensions["store"].insert_one("users", {"_id": "geo-admin", "username": "geo-admin",
        "role_id": "admin", "active": True, "password_hash": generate_password_hash("Secure123")})
    def unavailable(ip):
        raise RuntimeError("provider unavailable")
    monkeypatch.setattr(service, "resolve_location", unavailable)
    client = app.test_client()
    assert client.post("/api/v1/auth/login", json={"identifier": "geo-admin", "password": "Secure123"},
                       environ_overrides={"REMOTE_ADDR": "8.8.8.8"}).status_code == 200
    assert app.extensions["store"].find_one("devices", {"user_id": "geo-admin"})["ip_address"] == "8.8.8.8"


def test_safe_history_does_not_invent_old_addresses(app):
    with app.test_request_context("/"):
        device = {"public_ip": "8.8.8.8", "device_history": [{"action": "DEVICE_LOGIN_ATTEMPT"}]}
        assert safe_device(device, include_public_ip=True)["history"][0]["ip_address"] is None
        assert "ip_address" not in safe_device(device)["history"][0]


def test_geolocation_failure_and_cache_are_independent(app, monkeypatch):
    from app.devices import geolocation
    calls = []
    monkeypatch.setattr(geolocation, "_CACHE", {})
    monkeypatch.setattr(geolocation, "_lookup_uncached", lambda ip: calls.append(ip) or geolocation._empty("test_error"))
    with app.app_context():
        first = geolocation.resolve("8.8.8.8")
        assert geolocation.resolve("8.8.8.8") == first
        assert calls == ["8.8.8.8"]
        assert geolocation.resolve("127.0.0.1")["location_source"] == "local_network"


def test_proxy_diagnostics_requires_superadmin_and_does_not_cache(app):
    client = app.test_client()
    path = "/api/v1/admin/device-ip-diagnostics"
    assert client.get(path).status_code == 401
    store = app.extensions["store"]
    store.insert_one("users", {"_id": "ip-admin", "role_id": "admin", "active": True})
    from auth_helpers import seed_authenticated_session
    seed_authenticated_session(app, client, "ip-admin")
    assert client.get(path).status_code == 403
    seed_authenticated_session(app, client, "user-demo-admin")
    response = client.get(path, headers={"X-Forwarded-For": "garbage, 8.8.8.8", "Authorization": "secret-must-not-return"})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json["data"]["forwarded_for"] == [None, "8.8.8.8"]
    assert b"secret-must-not-return" not in response.data


@pytest.mark.parametrize("result", ["success", "rate_limited", "timeout"])
def test_ipinfo_enrichment_is_bounded_and_cached(app, monkeypatch, result):
    import requests
    from app.devices import geolocation
    from types import SimpleNamespace
    calls = []
    monkeypatch.setattr(geolocation, "_CACHE", {})
    def lookup(url, *, headers, timeout):
        calls.append(url)
        assert timeout == 1.5
        if result == "timeout":
            raise requests.Timeout()
        return SimpleNamespace(ok=result == "success", json=lambda: {
            "city": "Example city", "region": "Example region", "country": "GB"})
    monkeypatch.setattr(requests, "get", lookup)
    with app.app_context():
        app.config.update(IP_GEO_PROVIDER="ipinfo", IP_GEO_CACHE_SECONDS=86400)
        location = geolocation.resolve("8.8.8.8")
        assert geolocation.resolve("8.8.8.8") == location
        assert calls == ["https://ipinfo.io/8.8.8.8/json"]
        if result == "success":
            assert location["city"] == "Example city"
            assert location["location_source"] == "ipinfo"
            assert location["location_resolved_at"]
            assert location["approximate"] is True
        else:
            assert location["city"] is None
            assert location["location_source"] == "ipinfo_error"
