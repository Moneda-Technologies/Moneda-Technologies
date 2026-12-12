from __future__ import annotations

import sys
from pathlib import Path

import pytest


BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app import create_app
from app.config import TestConfig
from flask.testing import FlaskClient
from auth_helpers import fresh_location_report


class ReportingClient(FlaskClient):
    """Supply synthetic browser evidence for existing credential/device tests.

    Location enforcement tests explicitly set auto_login_location=False. This
    is test-client behavior only; no production validation bypass exists.
    """
    auto_login_location = True

    def open(self, *args, **kwargs):
        path = args[0] if args and isinstance(args[0], str) else kwargs.get("path", "")
        is_login = any(path.endswith(suffix) for suffix in (
            "/auth/login", "/auth/demo", "/auth/superadmin/emergency", "/auth/signup/complete"))
        payload = kwargs.get("json")
        is_login = is_login or (path.endswith("/auth/verify-otp") and isinstance(payload, dict) and payload.get("purpose") == "login")
        if self.auto_login_location and is_login and "data" not in kwargs and (payload is None or isinstance(payload, dict)):
            payload = payload or {}
            if "location_consent" not in payload:
                kwargs["json"] = {**payload, **fresh_location_report()}
        return super().open(*args, **kwargs)


class StaticRates:
    name = "test-rates"

    def get_rates(self, _base: str, _targets: list[str]) -> dict[str, float]:
        return {"USD": 1.2, "INR": 100.0}


@pytest.fixture()
def app():
    application = create_app(TestConfig)
    application.test_client_class = ReportingClient
    application.extensions["exchange_rate_service"].provider = StaticRates()
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def authenticated(client):
    response = client.post("/api/auth/demo", json={})
    assert response.status_code == 200
    response = client.post("/api/companies/select", json={"company_id": "company-moneda-demo"})
    assert response.status_code == 200
    return client


@pytest.fixture
def sample_customers(app):
    """Explicit customer records for tests of customer selection and scoping."""
    for key, name, code in (("customer-demo-1", "Northstar Printworks", "NORTHSTAR"),
                            ("customer-demo-2", "Orbit Packaging", "ORBIT")):
        app.extensions["store"].insert_one("customers", {
            "_id": key, "name": name, "company_name": name, "customer_code": code,
            "active": True, "status": "active", "country_code": "IN",
            "preferred_currency": "INR", "default_currency": "INR",
        })
