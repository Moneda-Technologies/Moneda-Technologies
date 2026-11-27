from __future__ import annotations

from typing import Any
from uuid import uuid4


ADDRESS_FIELDS = (
    "label", "recipient_name", "company_name", "address_line_1", "address_line_2",
    "city", "state", "postal_code", "country_code", "country_name",
)
ADDRESS_PRICING_FIELDS = ("default_price_list_id", "category_price_list_ids")


def normalize_address(value: Any, *, address_id: str | None = None, active: bool = True,
                      is_default: bool = False) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    row = {field: str(raw.get(field) or "").strip() for field in ADDRESS_FIELDS}
    row["id"] = str(raw.get("id") or address_id or uuid4())
    row["active"] = bool(raw.get("active", active))
    row["is_default"] = bool(raw.get("is_default", is_default))
    if "default_price_list_id" in raw:
        row["default_price_list_id"] = str(raw.get("default_price_list_id") or "").strip() or None
    if isinstance(raw.get("category_price_list_ids"), dict):
        row["category_price_list_ids"] = {
            str(category): str(price_list_id).strip()
            for category, price_list_id in raw["category_price_list_ids"].items()
            if str(price_list_id or "").strip()
        }
    return row


def normalize_shipping_addresses(values: Any, default_address_id: str | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """Normalize a customer's shipping collection and return its default ID.

    An explicit empty list is meaningful: it represents a customer with no
    shipping addresses and must not fall back to the billing address.
    """
    rows = [normalize_address(row) for row in (values if isinstance(values, list) else []) if isinstance(row, dict)]
    active_rows = [row for row in rows if row.get("active")]
    requested_id = str(default_address_id or "").strip()
    selected = next((row for row in active_rows if str(row.get("id")) == requested_id), None)
    selected = selected or next((row for row in active_rows if row.get("is_default")), None)
    selected = selected or (active_rows[0] if active_rows else None)
    for row in rows:
        row["is_default"] = row is selected
    return rows, str(selected["id"]) if selected else None


def legacy_billing_address(customer: dict[str, Any]) -> dict[str, Any]:
    existing = customer.get("billing_address_record")
    if isinstance(existing, dict):
        return normalize_address(existing, address_id=str(existing.get("id") or "billing"), active=True, is_default=True)
    text = str(customer.get("billing_address") or customer.get("address") or "").strip()
    return normalize_address({
        "id": "billing", "label": "Billing", "company_name": customer.get("name") or customer.get("company_name"),
        "recipient_name": customer.get("contact_name"), "address_line_1": text,
        "city": customer.get("city"), "state": customer.get("state"), "postal_code": customer.get("postal_code"),
        "country_code": customer.get("country_code"), "country_name": customer.get("country_name") or customer.get("country"),
    }, address_id="billing", active=True, is_default=True)


def customer_shipping_addresses(customer: dict[str, Any]) -> list[dict[str, Any]]:
    rows = customer.get("shipping_addresses")
    if isinstance(rows, list):
        normalized, _ = normalize_shipping_addresses(rows, customer.get("default_shipping_address_id"))
    else:
        text = str(customer.get("shipping_address") or customer.get("address") or "").strip()
        if not text:
            return []
        legacy = normalize_address({
            "id": "shipping-legacy", "label": "Primary shipping", "company_name": customer.get("name") or customer.get("company_name"),
            "recipient_name": customer.get("contact_name"), "address_line_1": text,
            "city": customer.get("city"), "state": customer.get("state"), "postal_code": customer.get("postal_code"),
            "country_code": customer.get("country_code"), "country_name": customer.get("country_name") or customer.get("country"),
            "active": True, "is_default": True,
        })
        normalized, _ = normalize_shipping_addresses([legacy])
    return normalized


def customer_address_view(customer: dict[str, Any]) -> dict[str, Any]:
    shipping_addresses = customer_shipping_addresses(customer)
    default_shipping_address_id = next(
        (str(row["id"]) for row in shipping_addresses if row.get("active") and row.get("is_default")),
        None,
    )
    return {
        "billing_address_record": legacy_billing_address(customer),
        "shipping_addresses": shipping_addresses,
        "default_shipping_address_id": default_shipping_address_id,
    }
