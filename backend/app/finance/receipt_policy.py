"""Receipt lifecycle and EUR comparison policy; never fetch or invent FX rates."""
from app.finance.calculation import CalculationError, currency_code, decimal_value, rounded
from app.finance.publication import PublicationError


def terminal_order(row):
    if not row:
        return False
    return bool(row.get("deleted_at") or row.get("is_deleted") or any(
        str(row.get(field) or "").strip().upper().replace(" ", "_") in {"CANCELLED", "CANCELED", "DELETED", "ARCHIVED"}
        for field in ("status", "order_status", "lifecycle_state", "document_status")))


def invoice_eur(order, *, strict_currency=False):
    try:
        if strict_currency and not order.get("currency"):
            raise CalculationError("Invoice currency evidence is missing")
        display = currency_code(order.get("currency", "EUR"))
        if order.get("master_currency", "EUR") != "EUR":
            raise CalculationError("Invoice master currency must be EUR")
        # Reuse Step 2's persisted EUR sources, but compare invoice GRAND
        # totals, never a net/subtotal which might omit invoiced transport.
        totals = [decimal_value(order[k]["grand_total"], k) for k in ("master_totals", "eur_totals")
                  if isinstance(order.get(k), dict) and order[k].get("grand_total") is not None]
        if order.get("total_eur") is not None:
            totals.append(decimal_value(order["total_eur"], "total_eur"))
        if display == "EUR" and not totals:
            if order.get("order_amount") is not None:
                totals.append(decimal_value(order["order_amount"], "order_amount"))
            if isinstance(order.get("totals"), dict) and order["totals"].get("grand_total") is not None:
                totals.append(decimal_value(order["totals"]["grand_total"], "totals.grand_total"))
        if not totals:
            raise CalculationError("Authoritative EUR invoice grand total is missing; net totals or an exchange rate alone are insufficient")
        if any(rounded(value) != rounded(totals[0]) for value in totals):
            raise CalculationError("Persisted EUR invoice totals conflict")
        value = totals[0]
        if value < 0:
            raise CalculationError("Invoice EUR amount cannot be negative")
        return rounded(value)
    except CalculationError as exc:
        raise PublicationError(str(exc), 409, "INVOICE_CURRENCY_REVIEW_REQUIRED") from exc


def is_legacy_zero_confirmed_receipt(row):
    """Recognize a historical non-payment without masking inconsistent evidence."""
    if str(row.get("status") or "").strip().upper() != "CONFIRMED" or row.get("currency") not in (None, "EUR"):
        return False
    fields = [key for key in ("amount_decimal", "payment_amount_decimal", "amount", "payment_amount")
              if row.get(key) is not None]
    try:
        return bool(fields) and all(decimal_value(row[key], key) == 0 for key in fields)
    except CalculationError:
        return False


def receipt_eur(row, *, strict_currency=False):
    try:
        currency = row.get("currency")
        if currency is None and not strict_currency:
            currency = "EUR"  # Existing legacy read/activation compatibility only.
        if currency != "EUR":
            raise CalculationError("A verified EUR receipt is required; foreign-currency receipt conversion is not supported")
        exacts = [decimal_value(row[k], k) for k in ("amount_decimal", "payment_amount_decimal") if row.get(k) is not None]
        values = exacts or [decimal_value(row[k], k) for k in ("amount", "payment_amount") if row.get(k) is not None]
        if not values or any(value != values[0] for value in values):
            raise CalculationError("Receipt amount evidence is missing or conflicting")
        if values[0] <= 0 or rounded(values[0]) <= 0:
            raise CalculationError("Receipt amount must be positive")
        return rounded(values[0])
    except CalculationError as exc:
        raise PublicationError(str(exc), 422, "RECEIPT_CURRENCY_OR_AMOUNT_INVALID") from exc
