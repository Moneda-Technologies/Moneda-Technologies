from __future__ import annotations

from app.pricing.price_lists import resolve_effective_price_list


def test_customer_type_default_is_the_fallback_for_all_product_families(app):
    dealer = {"account_type": "DEALER", "client_type": "DEALER"}

    blankets = resolve_effective_price_list(app.extensions["store"], dealer, "blankets")
    underpacking = resolve_effective_price_list(app.extensions["store"], dealer, "mpacks")

    assert blankets["price_list_id"] == "underpacking-dealer"
    assert underpacking["price_list_id"] == "underpacking-dealer"


def test_customer_default_and_family_override_follow_resolution_order(app):
    customer = {
        "account_type": "DEALER",
        "client_type": "DEALER",
        "default_price_list_id": "blankets",
        "category_price_list_ids": {"mpacks": "underpacking-dealer"},
    }
    store = app.extensions["store"]

    assert resolve_effective_price_list(store, customer, "blankets")["price_list_id"] == "blankets"
    assert resolve_effective_price_list(store, customer, "mpacks")["price_list_id"] == "underpacking-dealer"

