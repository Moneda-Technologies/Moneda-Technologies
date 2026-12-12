"""Exact commission arithmetic; no pricing, persistence or lifecycle transitions."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import Any


ENGINE_VERSION = "fixed-percentage-decimal-v1"
# These are the application's supported currencies, all with two minor digits.
# Commission snapshots remain in EUR; this does not introduce an FX policy.
CURRENCY_PRECISION = {"EUR": 2, "USD": 2, "INR": 2}


class CalculationError(ValueError):
    pass


def decimal_value(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or value is None or not isinstance(value, (str, int, float, Decimal)):
        raise CalculationError(f"{field} must be a finite decimal value")
    try:
        # Legacy BSON/JSON numbers arrive as floats. Read their decimal spelling;
        # never use Decimal(float) or perform arithmetic on a float.
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise CalculationError(f"{field} must be a finite decimal value") from None
    if not result.is_finite():
        raise CalculationError(f"{field} must be a finite decimal value")
    return result


def currency_code(value: Any) -> str:
    code = str(value).strip().upper()
    if code not in CURRENCY_PRECISION:
        raise CalculationError("Unsupported or missing calculation currency")
    return code


def rounded(value: Decimal, currency: str = "EUR") -> Decimal:
    quantum = Decimal(1).scaleb(-CURRENCY_PRECISION[currency_code(currency)])
    try:
        with localcontext() as ctx:
            ctx.prec = max(38, len(value.as_tuple().digits) + abs(value.as_tuple().exponent) + 8)
            return value.quantize(quantum, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise CalculationError("Amount cannot be represented at currency precision") from None


def percentage(value: Any) -> Decimal:
    rate = decimal_value(value, "Commission percentage")
    # Existing validation policy, not a new cap or slab.
    if rate < 0 or rate > 100 or rate % Decimal("0.5"):
        raise CalculationError("Commission percentage must use 0.5% steps between 0% and 100%")
    return rate


def exact_percentage(base: Any, rate: Any) -> Decimal:
    amount, pct = decimal_value(base, "Calculation base"), percentage(rate)
    with localcontext() as ctx:
        ctx.prec = max(38, len(amount.as_tuple().digits) + len(pct.as_tuple().digits) + 8)
        return amount * pct / Decimal(100)


def sum_amounts(values) -> Decimal:
    amounts = [decimal_value(value, "Commission amount") for value in values]
    with localcontext() as ctx:
        ctx.prec = max([38, *(len(v.as_tuple().digits) + abs(v.as_tuple().exponent) + len(str(len(amounts))) + 8 for v in amounts)])
        return sum(amounts, Decimal(0))


def calculate_lines(inputs: list[dict[str, Any]], currency: str = "EUR") -> dict[str, Any]:
    """Round once per recipient. Preserve safe legacy last-line reconciliation.

    Unsafe residual allocation is rejected pending an approved replacement rule.
    This function never moves a remainder between recipients.
    """
    currency = currency_code(currency)
    if not inputs:
        raise CalculationError("At least one commission product line is required")
    keys: set[str] = set()
    exacts: list[Decimal] = []
    bases: list[Decimal] = []
    rates: list[Decimal] = []
    for line in inputs:
        key = str(line.get("line_id") or "").strip()
        if not key or key in keys:
            raise CalculationError("Missing or duplicate recipient product-line allocation")
        keys.add(key)
        base, rate = decimal_value(line.get("base"), "Product-line amount"), percentage(line.get("rate"))
        bases.append(base)
        rates.append(rate)
        exacts.append(exact_percentage(base, rate))
    with localcontext() as ctx:
        ctx.prec = max(38, max(len(v.as_tuple().digits) + abs(v.as_tuple().exponent) for v in exacts) + len(str(len(exacts))) + 8)
        target = rounded(sum(exacts, Decimal(0)), currency)
        amounts = [rounded(value, currency) for value in exacts]
        residual = target - sum(amounts, Decimal(0))
        amounts[-1] += residual
        if any((exact >= 0 and amount < 0) or (exact <= 0 and amount > 0) for exact, amount in zip(exacts, amounts)):
            raise CalculationError("Rounding remainder needs an approved allocation rule; calculation was not saved")
        if sum(amounts, Decimal(0)) != target:
            raise CalculationError("Commission allocation reconciliation mismatch")
    return {"currency": currency, "total": target, "rounding": "ROUND_HALF_UP",
            "rounding_allocation": "legacy_last_line_sign_safe", "engine_version": ENGINE_VERSION,
            "lines": [{"line_id": line["line_id"], "base": base, "rate": rate,
                       "unrounded_amount": exact, "amount": amount}
                      for line, base, rate, exact, amount in zip(inputs, bases, rates, exacts, amounts)]}


def _currencies(order: dict, line: dict | None = None) -> str:
    for row in (order, line or {}):
        if row.get("master_currency", "EUR") != "EUR":
            raise CalculationError("Commission master currency must be EUR")
    display = currency_code((line or {}).get("currency", order.get("currency", "EUR")))
    currency_code(order.get("currency", "EUR"))
    return display


def line_base(order: dict, line: dict) -> tuple[Decimal, str]:
    display = _currencies(order, line)
    for field in ("master_final_total", "master_total"):
        if line.get(field) is not None:
            return decimal_value(line[field], field), field
    if display != "EUR":
        raise CalculationError("Non-EUR product line is missing its authoritative EUR base")
    for field in ("line_total", "total", "amount"):
        if line.get(field) is not None:
            return decimal_value(line[field], field), f"legacy_eur.{field}"
    raise CalculationError("Missing product-line calculation base")


def customer_base(order: dict) -> tuple[Decimal, str]:
    display = _currencies(order)
    for field in ("net_total_eur", "total_eur"):
        if order.get(field) is not None:
            return decimal_value(order[field], field), field
    for field in ("master_totals", "eur_totals"):
        for key in ("grand_total", "net_total"):
            if isinstance(order.get(field), dict) and order[field].get(key) is not None:
                return decimal_value(order[field][key], f"{field}.{key}"), f"{field}.{key}"
    if display == "EUR":
        for key in ("grand_total", "net_total"):
            if isinstance(order.get("totals"), dict) and order["totals"].get(key) is not None:
                return decimal_value(order["totals"][key], key), f"totals.{key}"
        if order.get("order_amount") is not None:
            return decimal_value(order["order_amount"], "order_amount"), "order_amount"
    lines = order.get("products_snapshot") or order.get("lines") or order.get("items")
    if not isinstance(lines, list) or not lines or any(not isinstance(line, dict) for line in lines):
        raise CalculationError("Missing authoritative EUR customer incentive base")
    # Do not substitute an item subtotal for an unknown non-EUR grand total:
    # the existing customer policy can include separately stored transport.
    if display != "EUR":
        raise CalculationError("Non-EUR customer incentive is missing its EUR order total")
    return sum_amounts(line_base(order, line)[0] for line in lines), "legacy_eur.line_sum"
