"""Read-only evidence labels, never a financial correction or resolution API."""
from app.finance.calculation import CalculationError, currency_code, decimal_value, sum_amounts


def beneficiary_reasons(line):
    if line.get("recipient_type") == "CUSTOMER":
        return ["CUSTOMER_BENEFICIARY_UNVERIFIED", "CUSTOMER_ELIGIBILITY_POLICY_UNAPPROVED"]
    recipient = line.get("recipient_user_id")
    if not recipient:
        return ["BENEFICIARY_MAPPING_MISSING"]
    snapshot = line.get("recipient_snapshot")
    if isinstance(snapshot, dict) and snapshot.get("_id") and snapshot["_id"] != recipient:
        return ["BENEFICIARY_MAPPING_CONFLICT"]
    return []


def historical_review(parent):
    reasons = {"LEGACY_PRECISION_UNVERIFIED"}
    lines = parent.get("incentive_lines")
    lines = [r for r in lines if isinstance(r, dict)] if isinstance(lines, list) else []
    currencies = [r.get("incentive_currency_snapshot") for r in [parent, *lines]]
    known = set()
    for value in currencies:
        try:
            known.add(currency_code(value))
        except CalculationError:
            reasons.add("CURRENCY_UNKNOWN")
    if len(known) > 1:
        reasons.add("CURRENCY_CONFLICT")
    if not lines:
        reasons.add("BENEFICIARY_MAPPING_MISSING")
    for line in lines:
        reasons.update(beneficiary_reasons(line))
    paid_marker = str(parent.get("status") or "").upper() == "PAID"
    try:
        paid_marker = paid_marker or decimal_value(parent.get("paid_amount"), "Historical payment") != 0
    except CalculationError:
        paid_marker = True
    reasons.add("HISTORICAL_PAYMENT_AMBIGUOUS" if paid_marker else "HISTORICAL_PAYMENT_UNVERIFIED")
    return {"review_status": "REVIEW_REQUIRED", "review_reasons": sorted(reasons),
        "liability_status": "UNKNOWN", "liability_decimal": None,
        "payment_evidence": "AMBIGUOUS" if paid_marker else "UNVERIFIED",
        "verified_paid": None, "verified_unpaid": None,
        "currency_evidence": "CONFLICTING" if len(known) > 1 else "UNKNOWN" if "CURRENCY_UNKNOWN" in reasons else "EXPLICIT_UNRECONCILED"}


def known_total(values):
    """An unknown member makes the aggregate unknown, never a partial zero."""
    from decimal import Decimal
    return None if any(v is None for v in values) else str(sum_amounts(Decimal(v) for v in values))
