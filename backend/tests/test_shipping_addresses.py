from __future__ import annotations

from app.customers.addresses import customer_shipping_addresses


def _empty_customer(customer_id: str) -> dict:
    return {
        "_id": customer_id,
        "name": "Shipping Regression Customer",
        "company_name": "Shipping Regression Customer",
        "contact_name": "Test Contact",
        "address": "Billing address",
        "country_code": "IN",
        "country_name": "India",
        "active": True,
        "status": "active",
        "shipping_addresses": [],
    }


def test_explicit_empty_shipping_list_does_not_fall_back_to_billing_address():
    customer = _empty_customer("shipping-empty-helper")

    assert customer_shipping_addresses(customer) == []


def test_customer_creation_accepts_empty_shipping_list(app, authenticated):
    response = authenticated.post("/api/v1/customers", json={
        "name": "Customer Without Shipping",
        "contact_name": "Test Contact",
        "email": "-",
        "phone": "-",
        "address": "Billing address",
        "continent": "Asia",
        "country_code": "IN",
        "preferred_currency": "INR",
        "payment_terms": "Advance",
        "account_type": "DISTRIBUTOR",
        "shipping_addresses": [],
        "default_shipping_address_id": None,
    })
    assert response.status_code == 201
    assert response.json["data"]["shipping_addresses"] == []
    assert response.json["data"]["default_shipping_address_id"] is None


def test_shipping_address_lifecycle_supports_readding_after_last_delete(app, authenticated):
    customer_id = "shipping-empty-lifecycle"
    app.extensions["store"].insert_one("customers", _empty_customer(customer_id))
    assert authenticated.post("/api/companies/select-customer", json={"customer_id": customer_id}).status_code == 200

    empty = authenticated.get(f"/api/v1/customers/{customer_id}/shipping-addresses")
    assert empty.status_code == 200
    assert empty.json["data"]["items"] == []

    first = authenticated.post(
        f"/api/v1/customers/{customer_id}/shipping-addresses",
        json={"label": "First warehouse", "address_line_1": "First Road", "is_default": False},
    )
    assert first.status_code == 201
    first_id = first.json["data"]["id"]
    assert first.json["data"]["is_default"] is True

    second = authenticated.post(
        f"/api/v1/customers/{customer_id}/shipping-addresses",
        json={"label": "Second warehouse", "address_line_1": "Second Road"},
    )
    assert second.status_code == 201
    second_id = second.json["data"]["id"]

    selected = authenticated.patch(
        f"/api/v1/customers/{customer_id}/shipping-addresses/{second_id}",
        json={"address_line_1": "Second Road", "is_default": True},
    )
    assert selected.status_code == 200
    assert selected.json["data"]["is_default"] is True

    deleted_default = authenticated.delete(f"/api/v1/customers/{customer_id}/shipping-addresses/{second_id}")
    assert deleted_default.status_code == 200
    stored = app.extensions["store"].find_one("customers", {"_id": customer_id})
    assert stored["default_shipping_address_id"] == first_id
    assert next(row for row in stored["shipping_addresses"] if row["id"] == first_id)["is_default"] is True

    deleted_last = authenticated.delete(f"/api/v1/customers/{customer_id}/shipping-addresses/{first_id}")
    assert deleted_last.status_code == 200
    stored = app.extensions["store"].find_one("customers", {"_id": customer_id})
    assert stored["default_shipping_address_id"] is None
    assert not any(row.get("active") for row in stored["shipping_addresses"])

    recreated = authenticated.post(
        f"/api/v1/customers/{customer_id}/shipping-addresses",
        json={"label": "Fresh warehouse", "address_line_1": "Fresh Road"},
    )
    assert recreated.status_code == 201
    assert recreated.json["data"]["is_default"] is True
    stored = app.extensions["store"].find_one("customers", {"_id": customer_id})
    assert stored["default_shipping_address_id"] == recreated.json["data"]["id"]
