"""Isolated characterization of Step 2: no real accounts, DB or external services."""
from copy import deepcopy
from decimal import Decimal
from datetime import datetime, timezone

import pytest

from app.finance.calculation import CalculationError, calculate_lines, customer_base, decimal_value, line_base
from app.finance.service import (
    IncentiveConfigurationError, build_internal_incentive_lines,
    create_incentive_for_order, customer_incentive_snapshot, validate_incentive_configuration,
)
from app.repositories.store import MemoryStore


@pytest.fixture
def commission():
    store = MemoryStore()
    user = store.insert_one("users", {"_id": "employee", "role_id": "user", "incentive_rates": {"blankets": 3}})
    manager = store.insert_one("users", {"_id": "manager", "role_id": "manager_sales_admin", "incentive_rates": {"blankets": 1}})
    order = {"_id": "oc", "created_by_user_id": user["_id"], "created_by_role": "user",
             "currency": "EUR", "order_amount": 100000, "customer_id": "customer", "client_type_at_creation": "DEALER",
             "lines": [{"item_id": "line1", "category_id": "blankets", "line_total": 100000}]}
    return store, user, manager, order


@pytest.mark.parametrize("employee_rate,manager_rate", [(3, 1), (4, 1.5), (2.5, 2)])
def test_independent_additive_rates(commission, employee_rate, manager_rate):
    store, user, manager, order = commission
    store.update_one("users", {"_id": user["_id"]}, {"incentive_rates": {"blankets": employee_rate}})
    store.update_one("users", {"_id": manager["_id"]}, {"incentive_rates": {"blankets": manager_rate}})
    order["manager_id_at_creation"] = manager["_id"]
    result = create_incentive_for_order(store, order, user)
    lines = result["incentive_lines"]
    assert [Decimal(line["incentive_amount_decimal"]) for line in lines] == [Decimal(str(employee_rate))*1000, Decimal(str(manager_rate))*1000]
    assert Decimal(result["gross_incentive_amount_decimal"]) == sum(Decimal(line["incentive_amount_decimal"]) for line in lines)
    assert len(result["allocations"]) == 2
    assert all(line["source_oc_line_id"] == "line1" for line in lines)


def test_same_role_different_person_rates_and_manager_creator(commission):
    store, user, manager, order = commission
    second = store.insert_one("users", {"_id": "second", "role_id": "user", "incentive_rates": {"blankets": 4}})
    one = create_incentive_for_order(store, order, user)
    two = create_incentive_for_order(store, {**order, "_id": "second-oc", "created_by_user_id": second["_id"]}, second)
    assert (one["gross_incentive_amount"], two["gross_incentive_amount"]) == (3000, 4000)
    manager_order = {**order, "_id": "manager-oc", "created_by_user_id": manager["_id"], "created_by_role": "manager_sales_admin"}
    result = create_incentive_for_order(store, manager_order, user)
    assert result["gross_incentive_amount"] == 1000
    assert {line["recipient_user_id"] for line in result["incentive_lines"]} == {manager["_id"]}


@pytest.mark.parametrize("role", ["admin", "superadmin"])
def test_admin_creator_does_not_invent_employee_allocation(commission, role):
    store, user, manager, order = commission
    actor = store.insert_one("users", {"_id": role, "role_id": role})
    order.update(created_by_user_id=role, created_by_role=role)
    result = create_incentive_for_order(store, order, user)
    assert result["gross_incentive_amount"] == 0
    assert result["incentive_lines"] == []


def test_customer_separate_master_base_snapshots_and_history(commission):
    store, user, manager, order = commission
    customer = {"_id": "customer", "have_to_give_incentive": True, "incentive_bearer_name": "Bearer",
                "incentive_designation": "Buyer", "customer_incentive_percentage": 4}
    store.insert_one("customers", customer)
    order.update(currency="INR", eur_totals={"grand_total": "110.00"}, order_amount=11000)
    order["lines"] = [{"item_id": "line", "category_id": "blankets", "line_total": 10000, "master_final_total": "100.00"}]
    original = deepcopy(order)
    result = create_incentive_for_order(store, order, user)
    assert result["gross_incentive_amount"] == 3
    assert result["customer_incentive_amount_snapshot"] == 4.0  # Order-level transport has no eligible product category.
    assert [line["incentive_currency_snapshot"] for line in result["incentive_lines"]] == ["EUR", "EUR"]
    assert result["incentive_lines"][0]["product_amount_decimal"] == "100.00"
    assert result["incentive_lines"][0]["incentive_calculated_at"]
    assert result["incentive_lines"][0]["configuration_version_snapshot"]
    assert order == original  # No commercial mutations.
    stored = store.find_one("incentives", {"_id": result["_id"]})
    store.update_one("users", {"_id": "employee"}, {"incentive_rates": {"blankets": 5}})
    store.update_one("customers", {"_id": "customer"}, {"customer_incentive_percentage": 6})
    assert create_incentive_for_order(store, order, user) == stored
    assert store.find_one("incentives", {"_id": stored["_id"]}) == stored


@pytest.mark.parametrize("base,rate,expected", [
    ("100000", "3", "3000.00"), ("0.10", "5", "0.01"), ("0.01", "0.5", "0.00"),
    ("-0.10", "5", "-0.01"), ("-100", "3", "-3.00"),
    ("123.456", "2.5", "3.09"), ("99999999999999999999.99", "100", "99999999999999999999.99"),
])
def test_exact_decimal_and_half_up(base, rate, expected):
    result = calculate_lines([{"line_id": "one", "base": base, "rate": rate}])
    assert result["total"] == Decimal(expected)
    assert result["lines"][0]["base"] == Decimal(base)


@pytest.mark.parametrize("currency", ["EUR", "USD", "INR"])
def test_existing_currency_precision(currency):
    assert calculate_lines([{"line_id": "one", "base": "1.005", "rate": "100"}], currency)["total"] == Decimal("1.01")


@pytest.mark.parametrize("currency", [None, "", "XXX", "JPY", "KWD"])
def test_no_invented_currency_precision(currency):
    with pytest.raises(CalculationError):
        calculate_lines([{"line_id": "one", "base": 10, "rate": 3}], currency)


def test_safe_legacy_rounding_preserves_total_without_cross_recipient_split():
    result = calculate_lines([{"line_id": str(i), "base": ".10", "rate": 5} for i in range(2)])
    assert [line["amount"] for line in result["lines"]] == [Decimal(".01"), Decimal(".00")]
    assert result["total"] == Decimal(".01")


@pytest.mark.parametrize("sign", [1, -1])
def test_reject_unsafe_remainder_instead_of_guessing(sign):
    with pytest.raises(CalculationError, match="approved allocation rule"):
        calculate_lines([{"line_id": str(i), "base": Decimal(".10")*sign, "rate": 5} for i in range(4)])


@pytest.mark.parametrize("value", [None, True, {}, [], "bad", "NaN", "Infinity", float("inf")])
def test_invalid_decimal(value):
    with pytest.raises(CalculationError):
        decimal_value(value, "test")


@pytest.mark.parametrize("rate", [-1, 100.5, "3.0000000000000001", "bad", None, True])
def test_invalid_rates(rate):
    with pytest.raises(CalculationError):
        calculate_lines([{"line_id": "one", "base": 100, "rate": rate}])


@pytest.mark.parametrize("line", [{}, {"line_total": "bad"}, {"line_total": "NaN"}])
def test_invalid_or_missing_line_base(line):
    with pytest.raises(CalculationError):
        line_base({"currency": "EUR"}, line)


def test_reject_non_eur_fallback_and_invalid_master():
    with pytest.raises(CalculationError):
        line_base({"currency": "USD"}, {"line_total": 200})
    with pytest.raises(CalculationError):
        line_base({"currency": "EUR", "master_currency": "USD"}, {"master_final_total": 100})
    with pytest.raises(CalculationError):
        customer_base({"currency": "INR", "totals": {"grand_total": 10000}})


@pytest.mark.parametrize("failure", ["missing-recipient", "missing-manager", "same-manager", "role-change", "missing-rate", "bad-rate", "duplicate-line", "missing-base", "bad-currency", "missing-category"])
def test_failures_do_not_insert_financial_records(commission, failure):
    store, user, manager, order = commission
    if failure == "missing-recipient": order["created_by_user_id"] = "absent"
    if failure == "missing-manager": order["manager_id_at_creation"] = "absent"
    if failure == "same-manager": order["manager_id_at_creation"] = user["_id"]
    if failure == "role-change": order["created_by_role"] = "manager_sales_admin"
    if failure in {"missing-rate", "bad-rate"}:
        store.update_one("users", {"_id": user["_id"]}, {"incentive_rates": {} if failure == "missing-rate" else {"blankets": "invalid"}})
    if failure == "duplicate-line": order["lines"] *= 2
    if failure == "missing-base": order["lines"][0].pop("line_total")
    if failure == "bad-currency": order["currency"] = "XXX"
    if failure == "missing-category": order["lines"][0].pop("category_id")
    before = deepcopy(store._data)
    with pytest.raises(IncentiveConfigurationError): create_incentive_for_order(store, order, user)
    assert store._data == before


@pytest.mark.parametrize("status,rate", [("ENABLED", 0), ("DISABLED", None)])
def test_explicit_opt_out_remains_supported(commission, status, rate):
    store, user, manager, order = commission
    store.insert_one("incentive_configurations", {"user_id": user["_id"], "scope": "person", "status": status, "rate": rate})
    assert create_incentive_for_order(store, order, user)["gross_incentive_amount"] == 0


def test_legacy_zero_sentinel_preserves_supported_rule_fallback(commission):
    store, user, manager, order = commission
    store.update_one("users", {"_id": user["_id"]}, {"incentive_rates": {"blankets": 0}})
    store.insert_one("incentive_rules", {"recipient_role": "user", "category_id": "blankets", "rate": 5})
    assert create_incentive_for_order(store, order, user)["gross_incentive_amount"] == 5000


@pytest.mark.parametrize("kind", ["individual", "rule"])
def test_tied_configuration_fails_not_another_arbitrary_rate(commission, kind, monkeypatch):
    store, user, manager, order = commission
    store.update_one("users", {"_id": user["_id"]}, {"incentive_rates": {}})
    monkeypatch.setattr("app.repositories.store.utcnow", lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
    for rate in (3, 4):
        store.insert_one("incentive_configurations" if kind == "individual" else "incentive_rules",
                         {"user_id": user["_id"], "scope": "category", "category_id": "blankets", "rate": rate,
                          "updated_at": "2026-01-01T00:00:00Z"})
    with pytest.raises(IncentiveConfigurationError, match="Ambiguous"):
        validate_incentive_configuration(store, order, user)


def test_other_person_rule_never_leaks_and_product_scope_supported(commission):
    store, user, manager, order = commission
    order["lines"][0]["product_id"] = "product"
    store.insert_one("incentive_configurations", {"user_id": "other", "scope": "product", "product_id": "product", "rate": 9})
    store.insert_one("incentive_configurations", {"user_id": user["_id"], "scope": "product", "product_id": "product", "rate": 4})
    assert create_incentive_for_order(store, order, user)["gross_incentive_amount"] == 4000


def test_historical_parent_returned_without_reading_invalid_current_config(commission):
    store, user, manager, order = commission
    legacy = store.insert_one("incentives", {"order_id": order["_id"], "gross_incentive_amount": 12.34, "incentive_lines": []})
    store.update_one("users", {"_id": user["_id"]}, {"incentive_rates": {"blankets": "invalid"}})
    assert create_incentive_for_order(store, order, user) == legacy


def test_mixed_rates_signed_bases_and_reconciliation():
    result = calculate_lines([{"line_id": "a", "base": "33.33", "rate": 3},
                              {"line_id": "b", "base": "66.67", "rate": 1},
                              {"line_id": "c", "base": "-10", "rate": 2}])
    assert result["total"] == Decimal("1.47")
    assert sum(line["amount"] for line in result["lines"]) == result["total"]
    assert result["lines"][-1]["amount"] <= 0


def test_zero_rate_line_cannot_absorb_positive_rounding_remainder():
    with pytest.raises(CalculationError):
        calculate_lines([{"line_id": "a", "base": ".10", "rate": 5},
                         {"line_id": "b", "base": ".10", "rate": 5},
                         {"line_id": "zero", "base": 100, "rate": 0}])


@pytest.mark.parametrize("changes", [
    {"status": "unexpected"}, {"scope": "slab"},
    {"effective_from": "bad"}, {"effective_from": "2027-01-01", "effective_to": "2026-01-01"},
    {"recipient_user_id": "another"}, {"rate": None}, {"rate": "3.0000000000000001"},
    {"base": "MARGIN"},
])
def test_malformed_or_unsupported_configuration_blocks_preflight(commission, changes):
    store, user, manager, order = commission
    store.insert_one("incentive_configurations", {"user_id": user["_id"], "scope": "person", "rate": 3, **changes})
    with pytest.raises(IncentiveConfigurationError):
        validate_incentive_configuration(store, order, user)
    assert store.count("incentives") == 0


def test_missing_manager_percentage_does_not_reuse_employee_rate(commission):
    store, user, manager, order = commission
    order["manager_id_at_creation"] = manager["_id"]
    store.update_one("users", {"_id": manager["_id"]}, {"incentive_rates": {}})
    with pytest.raises(IncentiveConfigurationError, match="Missing commission configuration"):
        create_incentive_for_order(store, order, user)
    assert store.count("incentives") == 0


def test_unchanged_lifecycle_and_existing_snapshot_aliases(commission):
    store, user, manager, order = commission
    before = deepcopy(order)
    result = create_incentive_for_order(store, order, user)
    assert order == before
    assert result["status"] == "PENDING PAYMENT"
    assert result["incentive_due_date"] is None
    assert result["paid_amount"] == 0
    allocation = result["allocations"][0]
    assert allocation["status"] == "PENDING"
    assert allocation["amount"] == allocation["incentive_amount"] == 3000
    assert allocation["incentive_amount_decimal"] == "3000.00"
    assert allocation["configuration_version_snapshot"]
