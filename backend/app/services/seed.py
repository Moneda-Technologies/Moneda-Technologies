from __future__ import annotations

import json
from decimal import Decimal
from functools import wraps
from uuid import uuid4
from pymongo.errors import DuplicateKeyError
from pathlib import Path
from typing import Any

from werkzeug.security import generate_password_hash

from app.repositories.store import Store, utcnow
from app.customers.codes import customer_code
from app.services.business_logic import CLIENT_TYPES, MANAGER_ROLE_IDS, normalize_client_type, customer_account_type
from app.services.data_paths import data_file


PERMISSIONS = [
    "dashboard.view", "calculator.view", "products.view", "products.create", "products.update",
    "products.archive", "products.delete", "pricing.view", "pricing.edit", "pricing.update", "pricing.history",
    "pricing.discount.override", "taxes.view", "taxes.manage", "currency.view", "currency.manage",
    "cart.view", "cart.manage", "customers.view", "customers.create", "customers.update",
    "customers.delete", "customers.archive", "customers.restore", "customers.view_all", "quotations.view", "quotations.view_all", "quotations.create", "quotations.edit",
    "customer.shipping_address.view", "customer.shipping_address.create", "customer.shipping_address.update", "customer.shipping_address.deactivate",
    "customer.pricing.view", "customer.pricing.update", "customer.shipping_pricing_override.view", "customer.shipping_pricing_override.update",
    "price_list.view", "price_list.send", "price_list.manage", "quotation.final_currency.select", "quotation.final_currency.convert",
    "quotations.delete", "quotations.archive", "quotations.restore", "quotations.send", "quotations.download", "orders.view", "orders.create", "orders.delete",
    "orders.update", "crm.view", "crm.manage", "leads.view", "leads.manage",
    "payments.view", "payments.create", "payments.confirm", "payments.manage",
    "bank_details.view", "bank_details.update",
    "incentives.view", "incentives.manage", "incentives.delete", "credit_notes.view", "credit_notes.create", "credit_notes.manage",
    "reminders.view", "reminders.manage", "reports.view", "users.view", "users.create",
    "users.update", "users.delete", "roles.view", "roles.manage", "companies.view",
    "companies.create", "companies.update", "companies.delete", "settings.view", "settings.currencies.view", "settings.currencies.manage",
    "settings.communication.view", "settings.communication.manage", "settings.security.view", "settings.security.manage",
    "security.devices.delete", "security.devices.reinstate", "security.screenshot_protection.manage", "security.login_notifications.manage",
    "settings.manage", "audit_logs.view",
]


# ``allocation_type`` is part of the rule identity.  Creator and manager
# override rules intentionally share the same client/role/category values but
# represent different allocations and may carry different rates.
DEFAULT_INCENTIVE_RULES = (
    ("creator", "WHOLESALER", "user", 5.0),
    ("manager_override", "WHOLESALER", "manager_sales_admin", 2.5),
    ("creator", "DEALER", "user", 5.0),
    ("manager_override", "DEALER", "manager_sales_admin", 2.5),
    ("creator", "CUSTOMER", "user", 5.0),
    ("manager_override", "CUSTOMER", "manager_sales_admin", 2.5),
    ("creator", "WHOLESALER", "manager_sales_admin", 5.0),
    ("creator", "DEALER", "manager_sales_admin", 5.0),
    ("creator", "CUSTOMER", "manager_sales_admin", 5.0),
)

# These are validation ceilings, not allocations.  They are the business
# maximums supplied for the current product families; employee-specific rates
# remain optional and are stored separately in ``incentive_configurations``.
# Keep this list explicit so a seed cannot silently invent a percentage for a
# new family or role.
DEFAULT_INCENTIVE_MAXIMUMS = tuple(
    (allocation_type, client_type, recipient_role, category_id, rate)
    for client_type in CLIENT_TYPES
    for allocation_type, recipient_role, category_id, rate in (
        ("creator", "user", "blankets", 5.0),
        ("manager_override", "manager_sales_admin", "blankets", 2.5),
        ("creator", "manager_sales_admin", "blankets", 2.5),
        ("manager_override", "user", "blankets", 5.0),
        ("creator", "user", "mpacks", 3.0),
        ("manager_override", "manager_sales_admin", "mpacks", 3.0),
        ("creator", "manager_sales_admin", "mpacks", 3.0),
        ("manager_override", "user", "mpacks", 3.0),
    )
)


def _seed_default_incentive_rules(store: Store) -> int:
    """Do not invent employee incentive eligibility during startup.

    Rates and ceilings are administrator-owned configuration. The constants
    above are retained only so the migration can identify historical automatic
    seed rows; fresh installations intentionally start with no incentive.
    """
    return 0


ROLE_PERMISSIONS = {
    "superadmin": PERMISSIONS,
    "admin": [permission for permission in PERMISSIONS if permission not in {"roles.manage", "payments.confirm", "quotations.delete", "price_list.manage", "customer.pricing.update", "customer.shipping_pricing_override.update"}],
    "manager_sales_admin": [
        permission for permission in PERMISSIONS
        if (permission.split(".")[0] in {"dashboard", "calculator", "products", "pricing", "currency", "cart", "companies", "customers", "quotations", "orders", "crm", "leads", "reminders", "reports"}
            and permission not in {"products.delete", "customers.delete", "quotations.delete", "orders.delete", "quotations.view_all", "pricing.edit", "pricing.update"})
        or permission in {"payments.view", "payments.create", "incentives.view", "credit_notes.view", "bank_details.view", "bank_details.update",
                          "customer.shipping_address.view", "customer.shipping_address.create", "customer.shipping_address.update", "customer.shipping_address.deactivate",
                          "customer.pricing.view", "customer.pricing.update", "customer.shipping_pricing_override.view", "customer.shipping_pricing_override.update",
                          "price_list.view", "price_list.send", "price_list.manage", "quotation.final_currency.select", "quotation.final_currency.convert"}
    ],
    "user": [
        "dashboard.view", "calculator.view", "products.view", "pricing.view", "currency.view",
        "cart.view", "cart.manage", "companies.view", "customers.view", "customers.create",
        "customers.update", "quotations.view", "quotations.create", "quotations.edit",
        "quotations.download", "quotations.send", "quotations.archive", "orders.view", "crm.view", "reminders.view",
        "payments.view", "payments.create", "incentives.view", "credit_notes.view", "bank_details.view", "bank_details.update",
        "customer.shipping_address.view", "customer.pricing.view", "customer.shipping_pricing_override.view",
        "price_list.view", "price_list.send", "quotation.final_currency.select", "quotation.final_currency.convert",
    ],
}


def _load(path: Path) -> Any:
    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        document: dict[str, Any] = {}
        for key, value in pairs:
            if key in document:
                raise ValueError(f"Duplicate JSON key '{key}' in {path.name}")
            document[key] = value
        return document

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys)


def _discount_rules() -> dict[str, Any]:
    return {
        "enabled": True, "step": 0.5,
        "default_max_percent": 5, "privileged_max_percent": 10,
    }


def _valid_price(value: Any) -> bool:
    return value is None or isinstance(value, (int, float)) and value >= 0


def _mpack_source_matrix(*price_lists: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Flatten the audited PDFs without deriving either sheet or box prices."""
    matrix: dict[str, dict[str, dict[str, Any]]] = {}
    for price_list in price_lists:
        metadata = price_list.get("price_list") or {}
        account_type = str(metadata.get("account_type") or "").upper()
        if account_type not in {"DISTRIBUTOR", "DEALER"}:
            raise ValueError("MPack source price list must identify Distributor or Dealer")
        scoped = matrix.setdefault(account_type, {})
        for machine in price_list.get("machine_sizes") or []:
            machine_scope = "::".join(str(machine.get(field) or "").strip() for field in ("manufacturer", "machine_model"))
            for price in machine.get("prices") or []:
                micron = int(price["thickness_micron"])
                key = f"{machine_scope}|{int(machine['width_mm'])}x{int(machine['length_mm'])}|{micron}"
                if key in scoped:
                    raise ValueError(f"Duplicate MPack source cell {account_type}:{key}")
                scoped[key] = {
                    "price_per_sheet_eur": price["price_per_sheet_eur"],
                    "price_per_box_eur": price["price_per_box_eur"],
                    "sheets_per_box": int(price["sheets_per_box"]),
                    "source": metadata.get("source"),
                    "source_document": metadata.get("source_document"),
                    "version": metadata.get("version"),
                    "valid_from": metadata.get("valid_from"),
                    "valid_until": metadata.get("valid_until"),
                }
    return matrix


def _client_pricing_document(
    dealer_pricing: dict[str, Any], existing: dict[str, Any] | None = None,
    distributor_price_list: dict[str, Any] | None = None,
    dealer_price_list: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the canonical client-type pricing namespace without inventing prices."""
    existing_prices = ((existing or {}).get("dealer_underpacking") or {}).get("prices") or {}
    merged_prices = dict(dealer_pricing.get("prices") or {})
    for key, value in existing_prices.items():
        if key in merged_prices and value is not None:
            merged_prices[key] = value
    dealer_underpacking = {**dealer_pricing, "prices": merged_prices}
    return {
        "_id": "client-pricing", "version": 1, "currency": "EUR",
        "account_types": ["DISTRIBUTOR", "DEALER"],
        "distributor": {"blankets": {"source": "shared_blankets"}, "underpacking": {"source": "pricing_eur.json"}, "chemicals": {"source": "pricing_eur.json"}},
        "wholesaler": {"source": "pricing_eur.json"},
        "dealer": {
            "blankets": {"source": "wholesaler"},
            "underpacking": {"source": "dealer_underpacking"},
            "chemicals": {"source": "wholesaler"},
        },
        # Keep the existing flat key as a compatibility bridge for the pricing
        # engine while the nested namespace is the canonical configuration API.
        "dealer_underpacking": dealer_underpacking,
        # Account-type MPack cells are administered in Mongo.  Never lose
        # those overrides when the controlled JSON seed is reconciled.
        "mpack_price_matrix": (existing or {}).get("mpack_price_matrix") or {},
        # Exact, separately imported PDF values. Runtime resolution checks the
        # admin override matrix first and then this immutable source matrix.
        "mpack_source_matrix": _mpack_source_matrix(
            *(item for item in (distributor_price_list, dealer_price_list) if item)
        ),
        "customer": {"fallback": "WHOLESALER", "blankets": {}, "underpacking": {}, "chemicals": {}},
        "updated_at": utcnow(),
    }


def _catalog_seed(data_directory: Path) -> dict[str, Any]:
    """Resolve the explicitly named, separated JSON sources into runtime rows."""
    names = (
        "product_types.json", "blanket_categories.json", "blanket_options.json", "machines.json",
        "blanket_bars.json", "blankets.json", "mpack_types.json", "mpack_options.json",
        "mpacks.json", "mpack_price_list_2026_h2.json", "dealer_mpack_price_list_2026_h2.json", "chemical_categories.json", "chemical_options.json",
        "chemicals.json", "pricing_eur.json", "tax_rules.json",
        "dealer_underpacking_pricing.json",
    )
    documents = {name: _load(data_file(data_directory, name)) for name in names}
    source_manifest_path = data_file(data_directory, "price_list_sources.json")
    # This manifest is metadata only.  Keep it optional so an existing
    # deployment without the new audit file can still start safely.
    source_manifest = _load(source_manifest_path) if source_manifest_path.exists() else {}
    dealer_pricing = documents["dealer_underpacking_pricing.json"]
    if dealer_pricing.get("client_type") != "DEALER" or dealer_pricing.get("currency") != "EUR":
        raise ValueError("dealer_underpacking_pricing.json must define DEALER EUR pricing")
    product_types = documents["product_types.json"].get("product_types", [])
    family_ids = [row.get("id") for row in product_types]
    if family_ids != ["blankets", "mpacks", "chemicals"] or len(family_ids) != len(set(family_ids)):
        raise ValueError("product_types.json must define exactly blankets, mpacks and chemicals")

    blanket_categories_source = documents["blanket_categories.json"].get("categories", [])
    blanket_category_ids = [row.get("id") for row in blanket_categories_source]
    if not blanket_category_ids or len(blanket_category_ids) != len(set(blanket_category_ids)):
        raise ValueError("Blanket category IDs must be present and unique")

    blanket_options = documents["blanket_options.json"]
    machine_rows = documents["machines.json"].get("machines", [])
    machine_ids = [row.get("id") for row in machine_rows]
    if any(not value for value in machine_ids) or len(machine_ids) != len(set(machine_ids)):
        raise ValueError("Machine IDs must be present and unique")
    # Blanket configuration consumes the dedicated machine catalogue; keeping
    # it in one source prevents UI and API lists from drifting apart.
    blanket_options = {**blanket_options, "machines": machine_rows}
    blanket_bars_source = documents["blanket_bars.json"].get("bars", [])
    bar_ids = [row.get("id") for row in blanket_bars_source]
    if not bar_ids or len(bar_ids) != len(set(bar_ids)):
        raise ValueError("Blanket bar IDs must be present and unique")
    default_bar_ids = blanket_options.get("rules", {}).get("default_bar_ids", [])
    if len(default_bar_ids) != 2 or not set(default_bar_ids).issubset(set(bar_ids)):
        raise ValueError("Blanket defaults must reference exactly two valid bars")
    for bar in blanket_bars_source:
        if bar.get("unit") != "bar" or not _valid_price(bar.get("price_eur")):
            raise ValueError(f"Invalid EUR/bar price for {bar.get('id')}")
        if bar.get("price_eur") is None and bar.get("status") == "configured":
            raise ValueError(f"Configured bar {bar.get('id')} requires a price")

    blankets_document = documents["blankets.json"]
    blankets = blankets_document.get("products", [])
    underlays = blankets_document.get("underlay_products", [])
    mpack_products = documents["mpacks.json"].get("products", [])
    chemical_products = documents["chemicals.json"].get("products", [])
    family_products = {"blankets": blankets + underlays, "mpacks": mpack_products, "chemicals": chemical_products}
    all_product_ids = [row.get("id") for rows in family_products.values() for row in rows]
    if any(not value for value in all_product_ids) or len(all_product_ids) != len(set(all_product_ids)):
        raise ValueError("Active product IDs must be present and globally unique")

    pricing_document = documents["pricing_eur.json"]
    if pricing_document.get("currency") != "EUR":
        raise ValueError("pricing_eur.json must use EUR")
    pricing_groups = pricing_document.get("products", {})
    for family_id, rows in family_products.items():
        pricing = pricing_groups.get(family_id, {})
        row_ids = {row["id"] for row in rows}
        if set(pricing) != row_ids:
            raise ValueError(f"Pricing references for {family_id} must match product IDs exactly")
        for product_id, price in pricing.items():
            if not _valid_price(price.get("price_eur")):
                raise ValueError(f"Invalid EUR price for {product_id}")
            for price_map_name in ("variant_prices_eur", "dimension_prices_eur", "package_prices_eur"):
                if any(not _valid_price(value) for value in (price.get(price_map_name) or {}).values()):
                    raise ValueError(f"Invalid {price_map_name} entry for {product_id}")

    for row in blankets + underlays:
        unknown = set(row.get("category_ids", [])) - set(blanket_category_ids)
        if unknown:
            raise ValueError(f"Product {row['id']} references unknown blanket categories")
        variant_keys = {str(value) for value in pricing_groups["blankets"][row["id"]].get("variant_prices_eur", {})}
        thicknesses = {str(variant.get("thickness_mm")) for variant in row.get("variants", [])}
        if not variant_keys.issubset(thicknesses):
            raise ValueError(f"Product {row['id']} has dangling variant prices")

    mpack_types_source = documents["mpack_types.json"].get("types", [])
    mpack_type_map = {row["id"]: row for row in mpack_types_source}
    if len(mpack_type_map) != len(mpack_types_source):
        raise ValueError("Underpacking type IDs must be unique")
    if any(row.get("type_id") not in mpack_type_map for row in mpack_products):
        raise ValueError("Underpacking product references an unknown type")

    mpack_price_list = documents["mpack_price_list_2026_h2.json"]
    dealer_mpack_price_list = documents["dealer_mpack_price_list_2026_h2.json"]
    price_list_meta = mpack_price_list.get("price_list", {})
    if price_list_meta.get("currency") != "EUR" or price_list_meta.get("quantity_unit") != "box":
        raise ValueError("MPack machine prices must use EUR per box")
    if (price_list_meta.get("valid_from"), price_list_meta.get("valid_until")) != ("2026-07-01", "2026-12-31"):
        raise ValueError("MPack price-list validity must be 01 Jul through 31 Dec 2026")
    if price_list_meta.get("account_type") != "DISTRIBUTOR" or (dealer_mpack_price_list.get("price_list") or {}).get("account_type") != "DEALER":
        raise ValueError("MPack PDF sources must define separate Distributor and Dealer lists")
    dealer_price_list_meta = dealer_mpack_price_list.get("price_list") or {}
    if dealer_price_list_meta.get("currency") != "EUR" or dealer_price_list_meta.get("quantity_unit") != "box":
        raise ValueError("Dealer MPack machine prices must use EUR per box")
    if (dealer_price_list_meta.get("valid_from"), dealer_price_list_meta.get("valid_until")) != ("2026-07-01", "2026-12-31"):
        raise ValueError("Dealer MPack price-list validity must be 01 Jul through 31 Dec 2026")
    mpack_machine_sizes = mpack_price_list.get("machine_sizes", [])
    if not mpack_machine_sizes:
        raise ValueError("MPack price list requires machine-size rows")
    machine_size_keys: set[tuple[str, str, int, int]] = set()
    expected_thicknesses = {
        Decimal(str(row["thickness_mm"])) for row in mpack_price_list.get("thicknesses", [])
    }
    for row in mpack_machine_sizes:
        key = (
            str(row.get("manufacturer", "")).strip(), str(row.get("machine_model", "")).strip(),
            int(row.get("width_mm", 0)), int(row.get("length_mm", 0)),
        )
        if not all(key) or key in machine_size_keys:
            raise ValueError("MPack machine-size rows must have unique complete keys")
        machine_size_keys.add(key)
        prices = row.get("prices", [])
        if {Decimal(str(price.get("thickness_mm"))) for price in prices} != expected_thicknesses:
            raise ValueError(f"MPack row {key} does not define every supported thickness")
        if any(
            price.get("price_per_sheet_eur") is None
            or not _valid_price(price.get("price_per_sheet_eur"))
            or price.get("price_per_box_eur") is None
            or not _valid_price(price.get("price_per_box_eur"))
            or int(price.get("sheets_per_box", 0)) <= 0
            for price in prices
        ):
            raise ValueError(f"MPack row {key} has invalid pricing")
    dealer_keys = {
        (str(row.get("manufacturer", "")).strip(), str(row.get("machine_model", "")).strip(), int(row.get("width_mm", 0)), int(row.get("length_mm", 0)))
        for row in dealer_mpack_price_list.get("machine_sizes") or []
    }
    if dealer_keys != machine_size_keys:
        raise ValueError("Dealer and Distributor MPack lists must define the same machine-size keys")
    for row in dealer_mpack_price_list.get("machine_sizes") or []:
        key = (
            str(row.get("manufacturer", "")).strip(), str(row.get("machine_model", "")).strip(),
            int(row.get("width_mm", 0)), int(row.get("length_mm", 0)),
        )
        prices = row.get("prices", [])
        if {Decimal(str(price.get("thickness_mm"))) for price in prices} != expected_thicknesses:
            raise ValueError(f"Dealer MPack row {key} does not define every supported thickness")
        if any(
            price.get("price_per_sheet_eur") is None
            or not _valid_price(price.get("price_per_sheet_eur"))
            or price.get("price_per_box_eur") is None
            or not _valid_price(price.get("price_per_box_eur"))
            or int(price.get("sheets_per_box", 0)) <= 0
            for price in prices
        ):
            raise ValueError(f"Dealer MPack row {key} has invalid pricing")

    chemical_categories_source = documents["chemical_categories.json"].get("categories", [])
    chemical_category_map = {row["id"]: row for row in chemical_categories_source}
    if len(chemical_category_map) != len(chemical_categories_source):
        raise ValueError("Chemical category IDs must be unique")
    if any(row.get("category_id") not in chemical_category_map for row in chemical_products):
        raise ValueError("Chemical product references an unknown category")

    families = [{
        "_id": row["id"], "name": row["name"], "description": row.get("description", ""),
        "icon": row.get("icon", "package"), "active": True, "calculator_enabled": True,
        "sort_order": row.get("sort_order", 99),
    } for row in product_types]
    blanket_categories = [{
        "_id": row["id"], "name": row["name"], "description": row.get("description", ""),
        "sort_order": row.get("sort_order", 99), "active": True,
    } for row in blanket_categories_source]
    blanket_bars = [{
        "_id": row["id"], "article_no": row["article_no"], "name": row["name"],
        "description": row.get("description", ""), "active": row.get("active", True),
        "pricing": {"master_currency": "EUR", "pricing_type": "per_bar", "unit": "bar", "price": row.get("price_eur")},
        "pricing_status": row.get("status", "pending"), "source": "canonical_catalogue",
    } for row in blanket_bars_source]
    bar_options = [{
        "id": row["_id"], "article_no": row["article_no"], "name": row["name"],
        "price": row["pricing"]["price"], "pricing_status": row["pricing_status"],
    } for row in blanket_bars]

    products: list[dict[str, Any]] = []
    format_ids = [row["id"] for row in blanket_options.get("formats", [])]
    for item in blankets + underlays:
        is_underlay = item in underlays
        variants = item.get("variants", [])
        price = pricing_groups["blankets"][item["id"]]
        products.append({
            "_id": item["id"], "article_no": item.get("article_no"), "sku": item.get("sku", item["id"].upper()),
            "name": item["name"], "category_id": "blankets", "description": item.get("description") or item.get("application", ""),
            "commercial_unit": "pc",
            "pricing": {"master_currency": "EUR", "pricing_type": price["pricing_type"], "unit": price["unit"],
                        "price": price.get("price_eur"), "variant_prices": price.get("variant_prices_eur", {}),
                        **({"manage_by_thickness": True} if price.get("manage_by_thickness") else {})},
            "tax": {"mode": None, "rate": None, "override_enabled": False}, "discount_rules": _discount_rules(),
            "configuration": {
                "configurator": "underlay" if is_underlay else "blanket", "product_type": "underlay" if is_underlay else "blanket",
                "category_ids": item.get("category_ids", []), "application": item.get("application", ""),
                "thicknesses_mm": [variant["thickness_mm"] for variant in variants], "thickness_variants": variants,
                "standard_widths_mm": sorted({width for variant in variants for width in variant.get("standard_widths_mm", [])}),
                "dimension_units": blanket_options.get("dimension_units", []),
                "format_types": ["cut_format"] if is_underlay else format_ids,
                "machine_options": blanket_options.get("machines", []), "bar_options": [] if is_underlay else bar_options,
                "default_bar_ids": default_bar_ids,
                "fingerprint_fields": ["machine", "thickness_mm", "length", "width", "dimension_unit", "format_type", "bar_1_id", "bar_2_id"],
            },
            "pricing_status": price.get("status", "pending"), "active": item.get("active", True), "source": "canonical_catalogue",
        })

    mpack_options = documents["mpack_options.json"]
    thickness_catalog = mpack_options.get("thickness_catalog", [])
    for item in mpack_products:
        type_row = mpack_type_map[item["type_id"]]
        price = pricing_groups["mpacks"][item["id"]]
        uses_machine_price_list = item["id"] == "mtech-mpack"
        products.append({
            "_id": item["id"], "article_no": item.get("article_no"), "sku": item.get("sku", item["id"].upper()),
            "name": type_row["name"], "category_id": "mpacks", "description": item.get("description", ""),
            "commercial_unit": "box",
            "pricing": {"master_currency": "EUR", "pricing_type": price["pricing_type"], "unit": price["unit"],
                        "price": price.get("price_eur"), "dimension_prices": price.get("dimension_prices_eur", {})},
            "tax": {"mode": None, "rate": None, "override_enabled": False}, "discount_rules": _discount_rules(),
            "configuration": {
                "configurator": "mpack", "type_id": item["type_id"], "self_adhesive": type_row.get("self_adhesive"),
                "underpacking_type": type_row["name"], "machine_options": mpack_options.get("machines", []),
                "thicknesses": [{"label": f"{row['micron']} micron", "value": row["micron"]} for row in thickness_catalog],
                "size_presets": thickness_catalog, "dimension_units": mpack_options.get("dimension_units", []),
                "machine_price_list": price_list_meta if uses_machine_price_list else None,
                "machine_sizes": mpack_machine_sizes if uses_machine_price_list else [],
                "complete_containers": mpack_options.get("rules", {}).get("complete_containers", False),
                "fingerprint_fields": [
                    "manufacturer", "machine_model", "width_mm", "length_mm", "thickness_mm", "underpacking_type",
                ] if uses_machine_price_list else ["machine", "thickness_micron", "length", "width", "dimension_unit", "underpacking_type"],
            },
            "pricing_status": price.get("status", "pending"), "active": item.get("active", True), "source": "canonical_catalogue",
        })

    chemical_options = documents["chemical_options.json"]
    for item in chemical_products:
        category = chemical_category_map[item["category_id"]]
        price = pricing_groups["chemicals"][item["id"]]
        products.append({
            "_id": item["id"], "article_no": item.get("article_no"), "sku": item.get("sku", item["id"].upper()),
            "name": item["name"], "category_id": "chemicals", "description": item.get("description", ""),
            "commercial_unit": "litre",
            "pricing": {"master_currency": "EUR", "pricing_type": price["pricing_type"], "unit": price["unit"],
                        "price": price.get("price_eur"), "package_prices": price.get("package_prices_eur", {})},
            "tax": {"mode": None, "rate": None, "override_enabled": False}, "discount_rules": _discount_rules(),
            "configuration": {
                "configurator": "chemical", "sub_category_id": item["category_id"], "sub_category": category["name"],
                "formats": item.get("packages", []),
                "complete_containers": chemical_options.get("rules", {}).get("complete_containers", True),
                "fingerprint_fields": ["format_id", "size_litre"],
            },
            "pricing_status": price.get("status", "pending"), "active": item.get("active", True), "source": "canonical_catalogue",
        })

    return {
        "families": families, "products": products, "blanket_bars": blanket_bars,
        "machines": machine_rows,
        "blanket_categories": blanket_categories,
        "mpack_types": [{"_id": row["id"], **row, "active": True} for row in mpack_types_source],
        "chemical_categories": [{"_id": row["id"], **row, "active": True} for row in chemical_categories_source],
        "catalog_options": [
            {"_id": "blankets", **blanket_options}, {"_id": "mpacks", **mpack_options},
            {"_id": "chemicals", **chemical_options},
        ],
        "tax_rules": documents["tax_rules.json"],
        "dealer_underpacking_pricing": dealer_pricing,
        "distributor_mpack_price_list": mpack_price_list,
        "dealer_mpack_price_list": dealer_mpack_price_list,
        "price_list_sources": source_manifest,
    }


_STARTUP_GUARD = "startup-schema-catalog-guard-v1"


def _insert_default(store, collection, document):
    """Insert missing defaults atomically, preserving existing documents."""
    return store.upsert_one(collection, {"_id": document["_id"]}, document)


def _serialized_initializer(function):
    @wraps(function)
    def initialize(store, *args, **kwargs):
        from app.finance.publication import atomic, TransactionStore

        if isinstance(store, TransactionStore):
            return function(store, *args, **kwargs)
        try:
            _insert_default(store, "system_migrations", {"_id": _STARTUP_GUARD})
        except DuplicateKeyError as exc:
            details = exc.details or {}
            if (details.get("keyPattern") != {"_id": 1}
                    or details.get("keyValue") != {"_id": _STARTUP_GUARD}
                    or not store.find_one("system_migrations", {"_id": _STARTUP_GUARD})):
                raise

        def apply(tx):
            # Every initializer writes the same existing row first. MongoDB
            # retries competing snapshots before their migration reads/writes.
            tx.update_one("system_migrations", {"_id": _STARTUP_GUARD}, {"revision": str(uuid4())})
            return function(tx, *args, **kwargs)

        return atomic(store, apply)
    return initialize


@_serialized_initializer
def ensure_business_logic_schema(store: Store, data_directory: Path) -> dict[str, int]:
    """Apply the non-destructive hierarchy/client-type policy on every boot.

    The full ``seed`` routine is intentionally opt-in in production because it
    reconciles the catalogue.  These small, idempotent migrations are safe to
    run against an existing database, so a production process cannot silently
    miss the manager hierarchy, client-type enum, incentive defaults, or the
    dealer pricing schema just because AUTO_SEED is disabled.
    """
    changed_users = 0
    changed_customers = 0
    for user in store.list("users", limit=100_000)[0]:
        manager_id = user.get("manager_id")
        manager = store.find_one("users", {"_id": manager_id}) if manager_id else None
        valid = bool(manager and manager.get("active", True) is not False and str(manager.get("role_id") or "") in MANAGER_ROLE_IDS)
        if manager_id and not valid:
            store.update_one("users", {"_id": user.get("_id")}, {"manager_id": None})
            changed_users += 1
    for customer in store.list("customers", limit=100_000)[0]:
        client_type = normalize_client_type(customer.get("client_type"))
        account_type = customer_account_type({**customer, "client_type": client_type}) or "DISTRIBUTOR"
        changes = {}
        if customer.get("client_type") != client_type:
            changes["client_type"] = client_type
        if customer.get("account_type") != account_type:
            changes["account_type"] = account_type
        if changes:
            store.update_one("customers", {"_id": customer.get("_id")}, changes)
            changed_customers += 1

    # Keep the role registry current without removing any installation-specific
    # permissions.  Apply this policy merge once; later role-admin edits must
    # remain authoritative instead of being re-added on every restart.
    from app.services.business_logic import customer_category_rates

    legacy_customers, _ = store.list("customers", {"customer_incentive_rates": {"$exists": False},
                                                  "customer_incentive_percentage": {"$gt": 0}}, limit=100_000)
    for row in legacy_customers:
        rates = customer_category_rates(row)
        if rates:
            store.update_one("customers", {"_id": row["_id"], "customer_incentive_rates": {"$exists": False}},
                             {"customer_incentive_rates": rates})

    role_policy_migration = "business-logic-role-policy-v1"
    if not store.find_one("system_migrations", {"_id": role_policy_migration}):
        display_names = {
            "superadmin": "Superadmin", "admin": "Admin",
            "manager_sales_admin": "Manager / Sales Admin", "user": "User",
        }
        for permission in PERMISSIONS:
            if not store.find_one("permissions", {"_id": permission}):
                _insert_default(store, "permissions", {"_id": permission, "name": permission})
        for role_id, canonical_permissions in ROLE_PERMISSIONS.items():
            role = store.find_one("roles", {"_id": role_id})
            if not role:
                _insert_default(store, "roles", {
                    "_id": role_id, "name": role_id, "display_name": display_names[role_id],
                    "permissions": list(canonical_permissions), "system": True,
                })
                continue
            merged = sorted(set(role.get("permissions") or []).union(canonical_permissions))
            if merged != sorted(role.get("permissions") or []):
                store.update_one("roles", {"_id": role_id}, {"permissions": merged})
        _insert_default(store, "system_migrations", {"_id": role_policy_migration, "applied_at": utcnow()})

    # Keep quotation lifecycle permissions synchronized even when production
    # starts with AUTO_SEED disabled. Active quotations are archivable by all
    # quotation-capable roles; permanent deletion is Superadmin-only.
    quotation_lifecycle_migration = "quotation-lifecycle-permissions-v1"
    if not store.find_one("system_migrations", {"_id": quotation_lifecycle_migration}):
        for role_id in ("superadmin", "admin", "manager_sales_admin", "user"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if not role:
                continue
            permissions = set(role.get("permissions") or [])
            permissions.add("quotations.archive")
            if role_id == "superadmin":
                permissions.add("quotations.delete")
            else:
                permissions.discard("quotations.delete")
            store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": quotation_lifecycle_migration, "applied_at": utcnow()})

    # Production startup intentionally does not run the full ``seed`` routine
    # unless AUTO_SEED is enabled.  Keep this security-critical repair in the
    # always-run schema sync as well, otherwise an existing production role
    # registry can deny the Superadmin OC delete route even though the
    # canonical permission is present in ROLE_PERMISSIONS.
    order_delete_schema_migration = "order-confirmation-delete-permission-v3"
    if not store.find_one("system_migrations", {"_id": order_delete_schema_migration}):
        for role_id in ("superadmin", "admin"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role and "orders.delete" not in set(role.get("permissions") or []):
                permissions = sorted(set(role.get("permissions") or []).union({"orders.delete"}))
                store.update_one("roles", {"_id": role_id}, {"permissions": permissions})
        _insert_default(store, "system_migrations", {"_id": order_delete_schema_migration, "applied_at": utcnow()})

    # ``business-logic-role-policy-v1`` predates the address, price-list and
    # final-currency workflow permissions. Existing production databases have
    # already recorded that migration, so merely extending ROLE_PERMISSIONS
    # leaves their standard roles stale forever. Backfill only the capabilities
    # introduced by this workflow and preserve all installation-specific role
    # edits outside this narrow set.
    workflow_permission_migration = "end-to-end-workflow-permissions-v2"
    if not store.find_one("system_migrations", {"_id": workflow_permission_migration}):
        workflow_permissions = {
            "customer.shipping_address.view", "customer.shipping_address.create",
            "customer.shipping_address.update", "customer.shipping_address.deactivate",
            "customer.pricing.view", "customer.pricing.update",
            "customer.shipping_pricing_override.view", "customer.shipping_pricing_override.update",
            "price_list.view", "price_list.send", "price_list.manage",
            "quotation.final_currency.select", "quotation.final_currency.convert",
        }
        for permission in workflow_permissions:
            if not store.find_one("permissions", {"_id": permission}):
                _insert_default(store, "permissions", {"_id": permission, "name": permission})
        for role_id, canonical_permissions in ROLE_PERMISSIONS.items():
            role = store.find_one("roles", {"_id": role_id}) or {}
            if not role:
                continue
            allowed = workflow_permissions.intersection(canonical_permissions)
            permissions = sorted(set(role.get("permissions") or []).union(allowed))
            store.update_one("roles", {"_id": role_id}, {"permissions": permissions})
        _insert_default(store, "system_migrations", {"_id": workflow_permission_migration, "applied_at": utcnow()})

    incentive_defaults_migration = "retire-automatic-incentive-defaults-v1"
    if not store.find_one("system_migrations", {"_id": incentive_defaults_migration}):
        retired = 0
        for allocation_type, client_type, recipient_role, rate in DEFAULT_INCENTIVE_RULES:
            row = store.find_one("incentive_rules", {
                "allocation_type": allocation_type,
                "client_type": client_type,
                "recipient_role": recipient_role,
                "category_id": "*",
            })
            if not row or row.get("created_by_user_id") or row.get("updated_by_user_id"):
                continue
            try:
                unchanged_seed_rate = float(row.get("rate")) == float(rate)
            except (TypeError, ValueError):
                unchanged_seed_rate = False
            if unchanged_seed_rate:
                store.update_one("incentive_rules", {"_id": row.get("_id")}, {
                    "active": False, "status": "DISABLED",
                    "retired_reason": "automatic_role_default_removed",
                })
                retired += 1
        for row in store.list("incentive_rules", {"seed_source": "business_default"}, limit=100_000)[0]:
            if row.get("created_by_user_id") or row.get("updated_by_user_id"):
                continue
            store.update_one("incentive_rules", {"_id": row.get("_id")}, {
                "active": False, "status": "DISABLED",
                "retired_reason": "automatic_maximum_removed",
            })
            retired += 1
        _insert_default(store, "system_migrations", {
            "_id": incentive_defaults_migration, "applied_at": utcnow(), "retired": retired,
        })

    rules_added = _seed_default_incentive_rules(store)

    # The JSON file defines supported dealer dimensions and null placeholders;
    # configured Mongo values remain authoritative and are never overwritten.
    pricing_added = 0
    pricing_path = data_file(data_directory, "dealer_underpacking_pricing.json")
    if pricing_path.exists():
        dealer_pricing = _load(pricing_path)
        existing = store.find_one("pricing_configurations", {"_id": "client-pricing"})
        distributor_list = _load(data_file(data_directory, "mpack_price_list_2026_h2.json"))
        dealer_list = _load(data_file(data_directory, "dealer_mpack_price_list_2026_h2.json"))
        configuration = _client_pricing_document(dealer_pricing, existing, distributor_list, dealer_list)
        if existing:
            store.update_one("pricing_configurations", {"_id": "client-pricing"}, configuration)
        else:
            _insert_default(store, "pricing_configurations", configuration)
            pricing_added = 1
    return {"users": changed_users, "customers": changed_customers, "rules_added": rules_added, "pricing_added": pricing_added}


@_serialized_initializer
def seed(store: Store, data_directory: Path, *, demo_mode: bool) -> None:
    store.unset_many("users", {"currency_preference": {"$exists": True}}, ["currency_preference"])
    for permission in PERMISSIONS:
        if not store.find_one("permissions", {"_id": permission}):
            _insert_default(store, "permissions", {"_id": permission, "name": permission})

    display_names = {
        "superadmin": "Superadmin",
        "admin": "Admin",
        "manager_sales_admin": "Manager / Sales Admin",
        "user": "User",
    }
    for role_id, permissions in ROLE_PERMISSIONS.items():
        if not store.find_one("roles", {"_id": role_id}):
            _insert_default(store, "roles", {
                "_id": role_id, "name": role_id, "display_name": display_names[role_id],
                "permissions": permissions, "system": True,
            })

    # One-time permission migration: price editing is now distinct from price
    # visibility. Managers may inspect master prices and history, but only
    # administrators can change the EUR master.
    permission_migration = "permission-pricing-edit-v1"
    if not store.find_one("system_migrations", {"_id": permission_migration}):
        for role_id in ("superadmin", "admin", "manager_sales_admin", "user"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            permissions = set(role.get("permissions", []))
            if role_id in {"superadmin", "admin"}:
                permissions.add("pricing.edit")
            else:
                permissions.discard("pricing.edit")
                permissions.discard("pricing.update")
            if role:
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": permission_migration, "applied_at": utcnow()})

    quotation_send_migration = "quotation-send-user-v1"
    if not store.find_one("system_migrations", {"_id": quotation_send_migration}):
        role = store.find_one("roles", {"_id": "user"}) or {}
        if role:
            permissions = set(role.get("permissions", []))
            permissions.add("quotations.send")
            store.update_one("roles", {"_id": "user"}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": quotation_send_migration, "applied_at": utcnow()})

    # Enforce the quotation lifecycle on existing installations as well as new
    # seeds: every quotation-capable role may archive, but permanent deletion
    # belongs exclusively to Superadmin and only applies after archival.
    quotation_lifecycle_migration = "quotation-lifecycle-permissions-v1"
    if not store.find_one("system_migrations", {"_id": quotation_lifecycle_migration}):
        for role_id in ("superadmin", "admin", "manager_sales_admin", "user"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if not role:
                continue
            permissions = set(role.get("permissions") or [])
            permissions.add("quotations.archive")
            if role_id == "superadmin":
                permissions.add("quotations.delete")
            else:
                permissions.discard("quotations.delete")
            store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": quotation_lifecycle_migration, "applied_at": utcnow()})

    customer_access_migration = "customer-view-all-v1"
    if not store.find_one("system_migrations", {"_id": customer_access_migration}):
        for role_id in ("superadmin", "admin"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role:
                permissions = set(role.get("permissions", []))
                permissions.add("customers.view_all")
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": customer_access_migration, "applied_at": utcnow()})

    settings_controls_migration = "settings-controls-v1"
    if not store.find_one("system_migrations", {"_id": settings_controls_migration}):
        # Keep the existing role registry authoritative while adding the
        # narrowly-scoped controls introduced by the settings restructure.
        for role_id in ("superadmin", "admin"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role:
                permissions = set(role.get("permissions", []))
                permissions.update({
                    "customers.archive", "customers.restore", "quotations.archive", "quotations.restore",
                    "settings.currencies.view", "settings.currencies.manage", "settings.communication.view",
                    "settings.communication.manage", "settings.security.view", "settings.security.manage",
                    "security.devices.delete", "security.devices.reinstate", "security.screenshot_protection.manage",
                    "security.login_notifications.manage",
                })
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": settings_controls_migration, "applied_at": utcnow()})

    # Backfill the navigation permissions introduced with the Payments,
    # Incentives and Credit Notes modules for the privileged roles. Existing
    # installations keep their role documents when the seed runs, so simply
    # adding these permissions to ROLE_PERMISSIONS is not enough for existing
    # administrators. Keep this scoped to read/navigation permissions only;
    # manager and user visibility remains governed by their assigned role.
    finance_navigation_migration = "finance-navigation-admin-permissions-v1"
    if not store.find_one("system_migrations", {"_id": finance_navigation_migration}):
        navigation_permissions = {"payments.view", "incentives.view", "credit_notes.view"}
        for role_id in ("superadmin", "admin"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role:
                permissions = set(role.get("permissions", []))
                permissions.update(navigation_permissions)
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": finance_navigation_migration, "applied_at": utcnow()})

    # Reconcile the remaining finance navigation/entry permissions for the
    # standard sales roles from the canonical role policy. This is deliberately
    # an allow-list intersection: no role receives a permission that is not
    # already defined for it in ROLE_PERMISSIONS, and bank confirmation stays
    # Superadmin-only in the route guard below.
    finance_role_baseline_migration = "finance-role-baseline-v1"
    if not store.find_one("system_migrations", {"_id": finance_role_baseline_migration}):
        finance_permissions = {"payments.view", "payments.create", "incentives.view", "credit_notes.view"}
        for role_id, canonical_permissions in ROLE_PERMISSIONS.items():
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role:
                permissions = set(role.get("permissions", []))
                permissions.update(finance_permissions.intersection(canonical_permissions))
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": finance_role_baseline_migration, "applied_at": utcnow()})

    incentive_delete_migration = "incentive-delete-admin-permissions-v1"
    if not store.find_one("system_migrations", {"_id": incentive_delete_migration}):
        # Cancellation is an audited financial correction, so only the two
        # privileged roles receive it. Paid/payout-linked rows are still
        # protected by the finance route regardless of this permission.
        for role_id in ("superadmin", "admin"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role:
                permissions = set(role.get("permissions", []))
                permissions.add("incentives.delete")
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": incentive_delete_migration, "applied_at": utcnow()})

    # Repair installations that already recorded the original migration but
    # later lost the Superadmin permission through a manual role edit/import.
    # This is intentionally narrow: it restores only the canonical privileged
    # capability and does not broaden manager/user access.
    incentive_delete_repair = "incentive-delete-superadmin-permission-v2"
    if not store.find_one("system_migrations", {"_id": incentive_delete_repair}):
        role = store.find_one("roles", {"_id": "superadmin"}) or {}
        if role and "incentives.delete" not in set(role.get("permissions") or []):
            store.update_one("roles", {"_id": "superadmin"}, {
                "permissions": sorted(set(role.get("permissions") or []).union({"incentives.delete"})),
            })
        _insert_default(store, "system_migrations", {"_id": incentive_delete_repair, "applied_at": utcnow()})

    manager_finance_migration = "manager-finance-bank-details-v1"
    if not store.find_one("system_migrations", {"_id": manager_finance_migration}):
        # Managers and users receive only scoped bank-detail capabilities. The
        # existing payment confirmation route remains Superadmin-only.
        for role_id, allowed in {
            "superadmin": {"bank_details.view", "bank_details.update", "payments.confirm"},
            "admin": {"bank_details.view", "bank_details.update"},
            "manager_sales_admin": {"bank_details.view", "bank_details.update"},
            "user": {"bank_details.view", "bank_details.update"},
        }.items():
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role:
                permissions = set(role.get("permissions", []))
                permissions.update(allowed)
                if role_id == "admin":
                    permissions.discard("payments.confirm")
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": manager_finance_migration, "applied_at": utcnow()})

    # Order Confirmation deletion is an administrative control. Existing
    # installations need this permission backfilled explicitly; manager and
    # user roles intentionally remain unable to delete financial documents.
    order_delete_migration = "order-confirmation-delete-permission-v1"
    if not store.find_one("system_migrations", {"_id": order_delete_migration}):
        for role_id in ("superadmin", "admin"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role:
                permissions = set(role.get("permissions", []))
                permissions.add("orders.delete")
                store.update_one("roles", {"_id": role_id}, {"permissions": sorted(permissions)})
        _insert_default(store, "system_migrations", {"_id": order_delete_migration, "applied_at": utcnow()})

    # Repair installations where the original migration marker was written
    # before the role existed, or where an older role document was restored
    # without the administrative delete capability.  This remains narrowly
    # scoped to the canonical privileged roles and is safe to run repeatedly;
    # manager/user roles are intentionally never broadened here.
    order_delete_repair_migration = "order-confirmation-delete-permission-v2"
    if not store.find_one("system_migrations", {"_id": order_delete_repair_migration}):
        for role_id in ("superadmin", "admin"):
            role = store.find_one("roles", {"_id": role_id}) or {}
            if role and "orders.delete" not in set(role.get("permissions") or []):
                permissions = sorted(set(role.get("permissions") or []).union({"orders.delete"}))
                store.update_one("roles", {"_id": role_id}, {"permissions": permissions})
        _insert_default(store, "system_migrations", {"_id": order_delete_repair_migration, "applied_at": utcnow()})

    pricing_policy_migration = "eur-only-no-tax-v1"
    if not store.find_one("system_migrations", {"_id": pricing_policy_migration}):
        # This deliberately does not rewrite historical quotations or customer tax fields.
        _insert_default(store, "system_migrations", {"_id": pricing_policy_migration, "applied_at": utcnow()})

    incentive_percentage_migration = "incentive-percentage-v4-zero-rate"
    if not store.find_one("system_migrations", {"_id": incentive_percentage_migration}):
        # Normalize the legacy scalar field for old records. The later
        # product-matrix migration makes the product map authoritative.
        eligible_roles = {"admin", "manager_sales_admin", "user"}
        users, _ = store.list("users", limit=100_000)
        for user in users:
            role_id = str(user.get("role_id") or "")
            if role_id not in eligible_roles:
                if user.get("incentive_percentage") is not None:
                    store.update_one("users", {"_id": user["_id"]}, {"incentive_percentage": None})
                continue
            raw_configured = user.get("incentive_percentage")
            if raw_configured in (None, ""):
                store.update_one("users", {"_id": user["_id"]}, {"incentive_percentage": 0.0})
                continue
            try:
                configured = float(raw_configured)
            except (TypeError, ValueError):
                configured = -1.0
            if configured not in {index / 2 for index in range(0, 201)}:
                store.update_one("users", {"_id": user["_id"]}, {"incentive_percentage": 0.0})
        _insert_default(store, "system_migrations", {"_id": incentive_percentage_migration, "applied_at": utcnow()})

    # Category-wise incentives are authoritative.  Do not infer a rate for
    # every category from the legacy scalar field; Superadmin must explicitly
    # configure each applicable category before an Order Confirmation can be
    # created.
    incentive_matrix_migration = "incentive-category-matrix-v1"
    if not store.find_one("system_migrations", {"_id": incentive_matrix_migration}):
        users, _ = store.list("users", limit=100_000)
        for user in users:
            role_id = str(user.get("role_id") or "")
            store.update_one("users", {"_id": user["_id"]}, {"incentive_rates": {}, "incentive_percentage": None})
        legacy_configs, _ = store.list("incentive_configurations", limit=100_000)
        for config in legacy_configs:
            if config.get("product_id") and not config.get("category_id"):
                store.delete_one("incentive_configurations", {"_id": config.get("_id")})
        _insert_default(store, "system_migrations", {"_id": incentive_matrix_migration, "applied_at": utcnow()})

    # Explicit hierarchy/client-type migration.  Existing relationships are
    # preserved; only missing or invalid values receive the documented safe
    # defaults and no manager is guessed from names or email addresses.
    hierarchy_migration = "hierarchy-client-type-v1"
    if not store.find_one("system_migrations", {"_id": hierarchy_migration}):
        for user in store.list("users", limit=100_000)[0]:
            manager_id = user.get("manager_id")
            manager = store.find_one("users", {"_id": manager_id}) if manager_id else None
            if manager_id and (not manager or str(manager.get("role_id") or "") not in MANAGER_ROLE_IDS):
                store.update_one("users", {"_id": user["_id"]}, {"manager_id": None})
        for customer in store.list("customers", limit=100_000)[0]:
            value = normalize_client_type(customer.get("client_type"))
            if customer.get("client_type") != value:
                store.update_one("customers", {"_id": customer["_id"]}, {"client_type": value})
        _insert_default(store, "system_migrations", {"_id": hierarchy_migration, "applied_at": utcnow()})

    # Defaults live in data, not in a frontend constant.  They are used only
    # for the manager allocation branch; existing per-user category settings
    # remain authoritative for creator eligibility.
    _seed_default_incentive_rules(store)

    catalog = _catalog_seed(data_directory)
    dealer_pricing = catalog["dealer_underpacking_pricing"]
    existing_client_pricing = store.find_one("pricing_configurations", {"_id": "client-pricing"})
    pricing_configuration = _client_pricing_document(
        dealer_pricing, existing_client_pricing,
        catalog["distributor_mpack_price_list"], catalog["dealer_mpack_price_list"],
    )
    if existing_client_pricing:
        store.update_one("pricing_configurations", {"_id": "client-pricing"}, pricing_configuration)
    else:
        _insert_default(store, "pricing_configurations", pricing_configuration)
    families = catalog["families"]
    canonical_products = catalog["products"]
    blanket_bars = catalog["blanket_bars"]
    blanket_categories = catalog["blanket_categories"]
    family_ids = {item["_id"] for item in families}
    existing_categories, _ = store.list("categories", limit=1000)
    for existing in existing_categories:
        if existing["_id"] not in family_ids:
            store.delete_one("categories", {"_id": existing["_id"]})
    for category in families:
        if store.find_one("categories", {"_id": category["_id"]}):
            store.update_one("categories", {"_id": category["_id"]}, category)
        else:
            _insert_default(store, "categories", category)

    canonical_ids = {item["_id"] for item in canonical_products}
    existing_products, _ = store.list("products", limit=100_000)
    for existing in existing_products:
        if existing.get("source") in {"moneda_catalogue", "legacy_structure_only", "canonical_catalogue"} and existing["_id"] not in canonical_ids:
            store.update_one("products", {"_id": existing["_id"]}, {"active": False, "calculator_enabled": False})
    for item in canonical_products:
        existing = store.find_one("products", {"_id": item["_id"]})
        if existing:
            # MongoDB is authoritative after an administrator changes pricing.
            if item["pricing"].get("manage_by_thickness"):
                # Blanket sync owns this migration and preserves the pre-split record.
                item["pricing"] = existing.get("pricing", item["pricing"])
                item["pricing_status"] = existing.get("pricing_status", item["pricing_status"])
                item["active"] = existing.get("active", item["active"])
            elif store.count("price_history", {"product_id": item["_id"]}) and not item.get("configuration", {}).get("machine_sizes"):
                item["pricing"] = existing.get("pricing", item["pricing"])
                item["tax"] = existing.get("tax", item["tax"])
                item["pricing_status"] = existing.get("pricing_status", item["pricing_status"])
                item["active"] = existing.get("active", item["active"])
                for field in ("price_updated_at", "price_updated_by", "price_updated_by_name"):
                    if field in existing:
                        item[field] = existing[field]
            store.update_one("products", {"_id": item["_id"]}, item)
        else:
            _insert_default(store, "products", item)

    canonical_bar_ids = {item["_id"] for item in blanket_bars}
    existing_bars, _ = store.list("blanket_bars", limit=1000)
    for existing in existing_bars:
        if existing["_id"] not in canonical_bar_ids:
            store.delete_one("blanket_bars", {"_id": existing["_id"]})
    for item in blanket_bars:
        existing = store.find_one("blanket_bars", {"_id": item["_id"]})
        if existing:
            if store.count("price_history", {"resource_id": item["_id"], "entity_type": "bar"}):
                item["pricing"] = existing.get("pricing", item["pricing"])
                item["pricing_status"] = existing.get("pricing_status", item["pricing_status"])
                item["active"] = existing.get("active", item["active"])
                for field in ("price_updated_at", "price_updated_by", "price_updated_by_name"):
                    if field in existing:
                        item[field] = existing[field]
            store.update_one("blanket_bars", {"_id": item["_id"]}, item)
        else:
            _insert_default(store, "blanket_bars", item)

    blanket_category_ids = {item["_id"] for item in blanket_categories}
    for existing in store.list("blanket_categories", limit=1000)[0]:
        if existing["_id"] not in blanket_category_ids:
            store.delete_one("blanket_categories", {"_id": existing["_id"]})
    for item in blanket_categories:
        if store.find_one("blanket_categories", {"_id": item["_id"]}):
            store.update_one("blanket_categories", {"_id": item["_id"]}, item)
        else:
            _insert_default(store, "blanket_categories", item)

    # Machine names are canonical data, shared by blanket configuration and
    # the /machines API. User-recorded machines are intentionally preserved.
    for item in catalog["machines"]:
        machine = {
            "_id": item["id"], "name": item["name"],
            "manufacturer": item.get("manufacturer"),
            "machine_model": item.get("machine_model"),
            "active": True, "source": "canonical_catalogue",
        }
        if store.find_one("machines", {"_id": machine["_id"]}):
            store.update_one("machines", {"_id": machine["_id"]}, machine)
        else:
            _insert_default(store, "machines", machine)

    # Older demo seeds contained fabricated FX values. They are not valid
    # exchange-rate history and must never be used as a fallback.
    for legacy_rate in store.list("exchange_rates", {"provider": "demo-bootstrap"}, limit=100)[0]:
        store.delete_one("exchange_rates", {"_id": legacy_rate["_id"]})

    for collection, rows in (
        ("mpack_types", catalog["mpack_types"]),
        ("chemical_categories", catalog["chemical_categories"]),
        ("catalog_options", catalog["catalog_options"]),
    ):
        canonical_row_ids = {item["_id"] for item in rows}
        for existing in store.list(collection, limit=10_000)[0]:
            if existing["_id"] not in canonical_row_ids:
                store.delete_one(collection, {"_id": existing["_id"]})
        for item in rows:
            if store.find_one(collection, {"_id": item["_id"]}):
                store.update_one(collection, {"_id": item["_id"]}, item)
            else:
                _insert_default(store, collection, item)

    if not store.find_one("app_settings", {"_id": "system"}):
        _insert_default(store, "app_settings", {
            "_id": "system",
            "brand_name": "Moneda Technologies",
            "brand_logo_path": "/brand/image.png",
            "watermark_enabled": True,
            "issuer": {
                "name": "Moneda Technologies",
                "email": "business@monedatechnologies.com",
                "phone": None,
                "address": None,
            },
            "master_currency": "EUR",
            "supported_currencies": ["EUR", "USD", "INR"],
            "quotation_pricing_policy": "eur_only_no_tax_v1",
            "quotation_prefix": "MON_Q",
            "quotation_validity_days": 30,
            "commercial_conditions": {
                "payment": "Prepayment against Pro-Forma.",
                "despatch": "Between 1 Week - 8 Weeks.",
                "duties_taxes_bank_charges": "To be borne by the consignee.",
            },
            "discount_rules": {
                "bulk_rolls": {"enabled": False, "minimum_quantity": 10, "discount_percent": 0, "applies_to_categories": ["blankets"]},
            },
            "surcharge_rules": {
                "cut_format": {"enabled": False, "percent": 5, "applies_to_categories": ["blankets"]},
            },
                "payment_terms": ["Advance", "POD", "30 Days from receipt", "60 Days", "Custom"],
            "transport_options": ["by_consignee", "by_moneda_team"],
            "post_order_follow_up_days": [15, 25],
        })
    else:
        settings = store.find_one("app_settings", {"_id": "system"}) or {}
        discount_rules = {**settings.get("discount_rules", {})}
        # There is no approved automatic bulk discount. Keep the legacy key
        # disabled so an older seeded 2.5% value cannot affect new pricing.
        discount_rules["bulk_rolls"] = {
            **discount_rules.get("bulk_rolls", {}), "enabled": False,
            "discount_percent": 0,
        }
        surcharge_rules = {**settings.get("surcharge_rules", {})}
        surcharge_rules["cut_format"] = {
            **surcharge_rules.get("cut_format", {}), "enabled": False,
            "percent": surcharge_rules.get("cut_format", {}).get("percent", 5),
            "applies_to_categories": ["blankets"],
        }
        store.update_one("app_settings", {"_id": "system"}, {
            "watermark_enabled": bool(settings.get("watermark_enabled", True)),
            "issuer": {
                **settings.get("issuer", {}),
                "name": "Moneda Technologies",
                "email": settings.get("issuer", {}).get("email") or "business@monedatechnologies.com",
                "phone": settings.get("issuer", {}).get("phone"),
                "address": settings.get("issuer", {}).get("address"),
            },
            "surcharge_rules": surcharge_rules,
            "discount_rules": discount_rules,
            "quotation_pricing_policy": "eur_only_no_tax_v1",
            "payment_terms": ["Advance", "POD", "30 Days from receipt", "60 Days", "Custom"],
            "transport_options": ["by_consignee", "by_moneda_team"],
        })

    if demo_mode:
        company_id = "company-moneda-demo"
        if not store.find_one("companies", {"_id": company_id}):
            _insert_default(store, "companies", {
                "_id": company_id,
                "name": "Moneda Technologies",
                "legal_name": "Moneda Technologies",
                "issuer": True, "default_currency": "EUR", "active": True,
            })
        else:
            store.update_one("companies", {"_id": company_id}, {
                "name": "Moneda Technologies", "legal_name": "Moneda Technologies", "issuer": True,
            })
        demo_admin = store.find_one("users", {"email": "demo@moneda.local"})
        demo_admin_fields = {
            "username": "Admin",
            "name": "Superadmin",
            "phone": "+91 00000 00000",
            "password_hash": generate_password_hash("123@Admin"),
            "role_id": "superadmin",
            "company_ids": [company_id],
            "customer_company_ids": [company_id],
            # Do not add retired dummy customer accounts back to the demo
            # administrator when the seed runs. Existing records are left
            # untouched so an operator can remove them from MongoDB safely.
            "customer_ids": ["customer-demo-2"],
            "active": True,
            "demo": True,
            "device_access_mode": "any_authorized_device",
        }
        if not demo_admin:
            _insert_default(store, "users", {
                "_id": "user-demo-admin", "email": "demo@moneda.local", **demo_admin_fields,
            })
        else:
            # Keep the documented local credentials available after a demo
            # restart, even when a test or a previous seed created the row.
            store.update_one("users", {"_id": demo_admin["_id"]}, demo_admin_fields)
        # Keep only the still-supported demo customer. The Moneda Technologies
        # demo snapshot and Northstar Printworks were dummy accounts and must
        # not be recreated after an operator removes them from MongoDB.
        demo_customers = [
            ("customer-demo-2", "Orbit Packaging", "Rahul Iyer", "operations@orbit.example"),
        ]
        for customer_id, name, contact, email in demo_customers:
            preferred_currency = "EUR" if customer_id == company_id else "INR"
            if not store.find_one("customers", {"_id": customer_id}):
                _insert_default(store, "customers", {
                    "_id": customer_id, "customer_id": customer_id, "name": name, "company_name": name,
                    "contact_name": contact, "email": email, "phone": "+91 00000 00000",
                    "address": "Customer address pending", "country": "India", "preferred_currency": preferred_currency,
                    "continent": "Asia", "country_code": "IN", "country_name": "India",
                    "default_currency": preferred_currency,
                    "payment_terms": "30 days", "status": "active", "active": True,
                    "demo": True, "is_issuer": customer_id == company_id, "customer_code": customer_code(name),
                })
            else:
                store.update_one("customers", {"_id": customer_id}, {
                    "customer_id": customer_id, "name": name, "company_name": name,
                    "contact_name": contact, "email": email, "active": True, "status": "active",
                    "preferred_currency": preferred_currency, "default_currency": preferred_currency,
                    "continent": "Asia", "country_code": "IN", "country_name": "India",
                    "customer_code": (store.find_one("customers", {"_id": customer_id}) or {}).get("customer_code") or customer_code(name),
                    "is_issuer": customer_id == company_id,
                })


@_serialized_initializer
def sync_underpacking_catalog(store: Store, data_directory: Path) -> dict[str, int]:
    """Reconcile live Underpacking rows without reseeding the whole app.

    Production MongoDB is normally not fully auto-seeded on every restart.
    Underpacking is nevertheless a canonical, source-owned catalog: stale
    Polipack/Mark3ZET rows must not remain selectable and MPack must carry the
    structured machine price list. This focused, idempotent reconciliation
    keeps historical cart/quotation documents intact while updating only the
    Underpacking collections.
    """
    catalog = _catalog_seed(data_directory)
    # Production restarts run this focused reconciliation even when AUTO_SEED
    # is disabled.  Keep the persisted source matrix in sync as well, while
    # preserving any Superadmin MPack overrides already stored in MongoDB.
    existing_pricing = store.find_one("pricing_configurations", {"_id": "client-pricing"})
    pricing_configuration = _client_pricing_document(
        catalog["dealer_underpacking_pricing"], existing_pricing,
        catalog["distributor_mpack_price_list"], catalog["dealer_mpack_price_list"],
    )
    store.update_one("pricing_configurations", {"_id": "client-pricing"}, pricing_configuration, upsert=True)
    canonical_products = [row for row in catalog["products"] if row.get("category_id") == "mpacks"]
    canonical_ids = {row["_id"] for row in canonical_products}
    deactivated = 0

    for existing in store.list("products", {"category_id": "mpacks"}, limit=100_000)[0]:
        if existing.get("_id") not in canonical_ids and (
            existing.get("active", True) or existing.get("calculator_enabled", True)
        ):
            store.update_one("products", {"_id": existing["_id"]}, {
                "active": False, "available": False, "catalog_visible": False,
                "calculator_enabled": False,
            })
            deactivated += 1

    upserted = 0
    for item in canonical_products:
        # The structured MPack matrix is canonical and server-owned. Replacing
        # this product document clears stale generic/pending configuration.
        if store.find_one("products", {"_id": item["_id"]}):
            store.update_one("products", {"_id": item["_id"]}, item)
        else:
            _insert_default(store, "products", item)
        upserted += 1

    canonical_types = catalog["mpack_types"]
    canonical_type_ids = {row["_id"] for row in canonical_types}
    for existing in store.list("mpack_types", limit=10_000)[0]:
        if existing.get("_id") not in canonical_type_ids:
            store.delete_one("mpack_types", {"_id": existing["_id"]})
    for item in canonical_types:
        if store.find_one("mpack_types", {"_id": item["_id"]}):
            store.update_one("mpack_types", {"_id": item["_id"]}, item)
        else:
            _insert_default(store, "mpack_types", item)

    options = next((row for row in catalog["catalog_options"] if row.get("_id") == "mpacks"), None)
    if options:
        if store.find_one("catalog_options", {"_id": "mpacks"}):
            store.update_one("catalog_options", {"_id": "mpacks"}, options)
        else:
            _insert_default(store, "catalog_options", options)

    return {"deactivated": deactivated, "canonical_products": upserted}


@_serialized_initializer
def sync_blanket_catalog(store: Store, data_directory: Path) -> dict[str, int]:
    """Reconcile blanket products so Mongo and the JSON catalogue share IDs."""
    catalog = _catalog_seed(data_directory)
    canonical = [row for row in catalog["products"] if row.get("category_id") == "blankets"]
    ids = {row["_id"] for row in canonical}
    deactivated = 0
    for existing in store.list("products", {"category_id": "blankets"}, limit=100_000)[0]:
        if existing.get("_id") not in ids and existing.get("active", True):
            store.update_one("products", {"_id": existing["_id"]}, {"active": False, "available": False, "catalog_visible": False})
            deactivated += 1
    upserted = 0
    for item in canonical:
        existing = store.find_one("products", {"_id": item["_id"]})
        if existing:
            if item["pricing"].get("manage_by_thickness"):
                previous = existing.get("pricing") or {}
                defaults = item["pricing"]
                existing_rates = previous.get("variant_prices") or {}
                variant_rates = {
                    key: next((value for old_key, value in existing_rates.items() if float(old_key) == float(key) and (value is not None or previous.get("manage_by_thickness"))), default)
                    for key, default in defaults["variant_prices"].items()
                }
                if previous and not previous.get("manage_by_thickness") and "legacy_model_pricing" not in existing:
                    item["legacy_model_pricing"] = {
                        "pricing": previous, "pricing_status": existing.get("pricing_status"),
                        "price_updated_at": existing.get("price_updated_at"),
                        "price_updated_by": existing.get("price_updated_by"),
                        "price_updated_by_name": existing.get("price_updated_by_name"),
                    }
                item["pricing"] = {**previous, **defaults, "variant_prices": variant_rates}
                item["pricing_status"] = "configured" if any(rate is not None for rate in variant_rates.values()) else "pending"
                item["active"] = existing.get("active", item["active"])
            store.update_one("products", {"_id": item["_id"]}, item)
        else:
            _insert_default(store, "products", item)
        upserted += 1
    return {"deactivated": deactivated, "canonical_products": upserted}


@_serialized_initializer
def sync_machine_catalog(store: Store, data_directory: Path) -> int:
    """Load the dedicated machine JSON into MongoDB on every startup."""
    document = _load(data_file(data_directory, "machines.json"))
    rows = document.get("machines", [])
    canonical_ids = {row.get("id") for row in rows}
    if any(not value for value in canonical_ids) or len(canonical_ids) != len(rows):
        raise ValueError("Machine IDs must be present and unique")
    updated = 0
    for row in rows:
        machine = {
            "_id": row["id"], "name": row["name"],
            "manufacturer": row.get("manufacturer"),
            "machine_model": row.get("machine_model"),
            "active": True, "source": "canonical_catalogue",
        }
        if store.find_one("machines", {"_id": machine["_id"]}):
            store.update_one("machines", {"_id": machine["_id"]}, machine)
        else:
            _insert_default(store, "machines", machine)
        updated += 1
    # Existing production blanket documents may predate machines.json. Keep
    # their configuration in sync so product detail, selectors and pricing all
    # consume the same canonical machine IDs without requiring a full reseed.
    machine_options = [
        {"id": row["_id"], "name": row["name"], "manufacturer": row.get("manufacturer"), "machine_model": row.get("machine_model")}
        for row in store.list("machines", {"active": {"$ne": False}}, limit=2000, sort="name", direction=1)[0]
    ]
    for product in store.list("products", {"category_id": "blankets"}, limit=100_000)[0]:
        configuration = dict(product.get("configuration") or {})
        if configuration.get("machine_options") != machine_options:
            configuration["machine_options"] = machine_options
            store.update_one("products", {"_id": product["_id"]}, {"configuration": configuration})
    return updated


@_serialized_initializer
def sync_commercial_units(store: Store) -> int:
    """Backfill the canonical commercial unit on existing product documents."""
    units = {"blankets": "pc", "mpacks": "box", "chemicals": "litre"}
    updated = 0
    for category_id, commercial_unit in units.items():
        for product in store.list("products", {"category_id": category_id}, limit=100_000)[0]:
            if product.get("commercial_unit") != commercial_unit:
                store.update_one("products", {"_id": product["_id"]}, {"commercial_unit": commercial_unit})
                updated += 1
    return updated
