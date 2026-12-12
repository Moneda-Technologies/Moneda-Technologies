"""Scoped presentation of Step 5 facts; no new calculation or state machine."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from app.finance.calculation import sum_amounts
from app.finance.review import known_total, historical_review
from app.finance.ledger import _all
from app.finance.publication import PublicationError, atomic
from app.finance.settlements import project
from app.repositories.store import utcnow

FIELDS = ("accrued", "eligible", "pending", "settled", "reversed", "recovery", "effective_settled", "available")


def commission_view(store, actor, filters, visible):
    def run(tx):
        try:
            page = max(1, int(filters.get("page", 1)))
            limit = min(100, max(1, int(filters.get("limit", 25))))
            record_page = max(1, int(filters.get("record_page", 1)))
            history_page = max(1, int(filters.get("history_page", 1)))
            start = datetime.fromisoformat(filters["date_from"]).replace(tzinfo=timezone.utc) if filters.get("date_from") else None
            end = datetime.fromisoformat(filters["date_to"]).replace(tzinfo=timezone.utc) if filters.get("date_to") else None
            if start and end and start > end:
                raise ValueError()
        except (ValueError, TypeError):
            raise PublicationError("Invalid report date or pagination", 422, "INVALID_COMMISSION_FILTER")
        report = project(tx)
        parents = {r["_id"]: r for r in _all(tx, "incentives")}
        ledger = {r["_id"]: r for r in _all(tx, "commission_ledger")}
        users = {r["_id"]: r.get("name") or r.get("email") or r["_id"] for r in _all(tx, "users")}
        entries, authorized = [], set()
        superadmin = actor.get("role_id") == "superadmin"
        for row in report["entries"]:
            entry = ledger[row["accrual_entry_id"]]
            parent = parents.get(entry.get("source_incentive_id"))
            if not parent or not visible(parent, entry):
                continue
            authorized.add(entry["_id"])
            final = tx.find_one("order_confirmations", {"_id": entry.get("source_oc_id")}) or {}
            customer = tx.find_one("customers", {"_id": parent.get("customer_id")}) or {}
            line = next((r for r in (parent.get("incentive_lines") or []) if isinstance(r, dict) and r.get("oc_line_id") == entry.get("allocation_line_id")), {})
            bearer = entry.get("customer_bearer_identity") or {}
            view = {**row, "order_id": entry.get("source_oc_id"), "source_order_id": entry.get("source_order_id"),
                "order_number": final.get("oc_number") or final.get("order_number") or entry.get("source_oc_id"),
                "customer_id": parent.get("customer_id"), "customer_name": customer.get("name") or customer.get("company_name") or parent.get("customer_id"),
                "recipient_name": users.get(str(entry.get("recipient_id"))) or bearer.get("bearer_name") or str(entry.get("recipient_id")),
                "product_name": line.get("product_name") or entry.get("product_id") or entry.get("allocation_line_id"),
                "product_line_id": entry.get("source_product_line_id"), "base_decimal": entry.get("calculation_base_decimal"),
                "rate_decimal": entry.get("original_percentage_decimal"), "calculated_at": line.get("incentive_calculated_at"),
                "created_at": entry.get("created_at"), "created_by": users.get(entry.get("created_by_user_id")) or entry.get("created_by_user_id"),
                "publication_id": entry.get("source_operation_id"), "snapshot_reference": entry.get("calculation_snapshot_reference"),
                "can_approve": superadmin and actor["_id"] != entry.get("recipient_id") and not row["reasons"] and Decimal(row["available_decimal"]) > 0,
                "can_reverse": superadmin and row["accrued_decimal"] is not None and row["reversed_decimal"] is not None and Decimal(row["accrued_decimal"]) > Decimal(row["reversed_decimal"]) and not report["discrepancies"]
                    and not set(row["reasons"]) & {"UNVERIFIED_ACCRUAL", "INVALID_SOURCE_REFERENCE", "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY", "INVALID_ACCRUAL_AMOUNT"}}
            if any(filters.get(k) and str(view.get(k)) != filters[k] for k in ("recipient_id", "recipient_category", "currency", "state", "customer_id", "accrual_entry_id")):
                continue
            if filters.get("order_id") and filters["order_id"] not in {view["order_id"], view["source_order_id"]}:
                continue
            created = view.get("created_at")
            created = created.replace(tzinfo=timezone.utc) if isinstance(created, datetime) and created.tzinfo is None else created
            if (start and (not created or created.date() < start.date())) or (end and (not created or created.date() > end.date())):
                continue
            search = str(filters.get("search", "")).strip().casefold()
            if search and search not in " ".join(str(view.get(k, "")) for k in ("order_number", "customer_name", "recipient_name", "product_name")).casefold():
                continue
            entries.append(view)
        groups = defaultdict(list)
        for row in entries:
            groups[(str(row["recipient_category"]), str(row["currency"]))].append(row)
        totals = [{"recipient_category": key[0], "currency": key[1], **{
            field + "_decimal": known_total([r[field + "_decimal"] for r in values]) for field in FIELDS}}
            for key, values in sorted(groups.items())]
        accounts = defaultdict(list)
        for row in entries:
            accounts[(str(row["recipient_category"]), str(row["recipient_id"]), str(row["currency"]))].append(row)
        account_totals = [{"recipient_category": key[0], "recipient_id": key[1], "recipient_name": values[0]["recipient_name"], "currency": key[2],
            **{field + "_decimal": known_total([r[field + "_decimal"] for r in values]) for field in FIELDS}}
            for key, values in sorted(accounts.items())]
        selected = {r["accrual_entry_id"] for r in entries}
        settlements = []
        projected = {r["accrual_entry_id"]: r for r in report["entries"]}
        for record in _all(tx, "commission_settlements"):
            ids = {r["accrual_entry_id"] for r in record["allocations"]}
            if not ids.issubset(authorized) or not ids.intersection(selected):
                continue
            safe = {k: record[k] for k in ("_id", "recipient_id", "recipient_category", "currency", "amount_decimal", "allocations", "status",
                "approved_by", "approved_at", "payment_by", "payment_at", "payment_date", "payment_method", "payment_reference", "cancel_by", "cancel_at", "cancel_reason") if k in record}
            safe.update(recipient_name=users.get(record["recipient_id"], record["recipient_id"]),
                approver_name=users.get(record.get("approved_by"), record.get("approved_by")),
                recording_name=users.get(record.get("payment_by"), record.get("payment_by")),
                can_record=superadmin and record["recipient_id"] != actor["_id"] and record["status"] == "PENDING_SETTLEMENT"
                    and not report["discrepancies"] and all(not projected[key]["reasons"] for key in ids),
                can_cancel=superadmin and record["recipient_id"] != actor["_id"] and record["status"] == "PENDING_SETTLEMENT" and not report["discrepancies"])
            settlements.append(safe)
        historical = [{"_id": p["_id"], "order_id": p.get("order_id") or p.get("oc_id"), "created_at": p.get("created_at"),
            "precision_status": "UNKNOWN_LEGACY_NUMERIC", "status": p.get("status"), **historical_review(p),
            "observed_lines": [{k: line.get(k) for k in ("product_name", "recipient_type", "recipient_user_id", "incentive_rate_snapshot", "product_amount", "incentive_amount", "incentive_currency_snapshot")}
                for line in (p.get("incentive_lines") or []) if isinstance(line, dict) and visible(p, {
                    "recipient_id": line.get("recipient_user_id"), "recipient_category": "CUSTOMER_INCENTIVE" if line.get("recipient_type") == "CUSTOMER" else "MANAGER_COMMISSION" if line.get("recipient_type") == "MANAGER" else "EMPLOYEE_COMMISSION"})],
            "explanation": "Review required: historical snapshots are observations. Liability, paid/unpaid status and beneficiary evidence are unverified; no resolution or payout is authorized."}
            for p in parents.values() if p.get("commission_ledger_version") != 1 and visible(p, None)]
        return {"entries": entries[(page-1)*limit:page*limit], "total": len(entries), "page": page, "limit": limit,
            "totals": totals, "accounts": account_totals, "settlements": settlements[(record_page-1)*limit:record_page*limit], "settlement_total": len(settlements),
            "historical_records": historical[(history_page-1)*limit:history_page*limit], "historical_total": len(historical),
            "movements": [{k: r.get(k) for k in ("_id", "source_accrual_id", "entry_type", "amount_decimal", "currency", "source_operation_id", "created_at", "created_by")}
                for r in ledger.values() if r.get("source_accrual_id") in selected],
            "reversals": [{k: r.get(k) for k in ("_id", "accrual_entry_id", "amount_decimal", "recovery_decimal", "reason", "created_by", "created_at", "related_settlement_ids")}
                for r in _all(tx, "commission_reversals") if r.get("accrual_entry_id") in selected],
            "balance_token": report["balance_token"] if superadmin else None,
            "review_required": bool(historical) or any(r.get("review_status") == "REVIEW_REQUIRED" for r in entries) or bool(report["discrepancies"]) or any(set(r["reasons"]) & {"UNVERIFIED_ACCRUAL", "INVALID_SOURCE_REFERENCE", "UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY"} for r in entries), "generated_at": utcnow(),
            "can_manage_rules": superadmin or "incentives.manage" in actor.get("permissions", []), "can_settle": superadmin}
    return atomic(store, run)
