from __future__ import annotations


def test_separated_catalog_contracts_are_available(authenticated):
    product_types = authenticated.get("/api/v1/catalog/product-types")
    assert product_types.status_code == 200
    assert [row["id"] for row in product_types.json["data"]] == ["blankets", "mpacks", "chemicals"]
    assert product_types.json["data"][1]["name"] == "Underpacking"

    assert authenticated.get("/api/v1/catalog/blankets/options").status_code == 200
    bars = authenticated.get("/api/v1/catalog/blankets/bars")
    assert bars.status_code == 200
    assert bars.json["data"]["total"] == 6
    assert all(row["pricing"]["unit"] == "bar" for row in bars.json["data"]["items"])

    assert authenticated.get("/api/v1/catalog/mpacks/types").status_code == 200
    assert authenticated.get("/api/v1/catalog/mpacks/options").status_code == 200
    mpack_products = authenticated.get("/api/v1/catalog/mpacks/products").json["data"]
    assert mpack_products["total"] == 1
    assert [row["_id"] for row in mpack_products["items"]] == ["mtech-mpack"]
    assert mpack_products["items"][0]["description"] == "Calibrated underpacking material."
    assert authenticated.get("/api/v1/catalog/chemicals/categories").status_code == 200
    assert authenticated.get("/api/v1/catalog/chemicals/options").status_code == 200
    assert authenticated.get("/api/v1/catalog/chemicals/products").json["data"]["total"] == 22


def test_admin_can_edit_eur_product_variant_and_bar_with_history(authenticated):
    listing = authenticated.get("/api/v1/admin/pricing/products?family=bars")
    assert listing.status_code == 200
    assert listing.json["data"]["total"] == 6
    underpacking = authenticated.get("/api/v1/admin/pricing/products?family=mpacks")
    assert underpacking.json["data"]["items"][0]["family_name"] == "Underpacking"

    product_update = authenticated.patch("/api/v1/admin/pricing/products/mtech_kleber_bf", json={
        "currency": "EUR", "price_map": "variant_prices", "price_key": "0.95",
        "price_eur": 64.25, "pricing_status": "configured", "reason": "Quarterly price review",
    })
    assert product_update.status_code == 200
    assert product_update.json["data"]["pricing"]["variant_prices"]["0.95"] == 64.25

    bar_update = authenticated.patch("/api/v1/admin/pricing/products/aluminium", json={
        "currency": "EUR", "price_eur": 2.15, "pricing_status": "configured", "reason": "Supplier update",
    })
    assert bar_update.status_code == 200
    assert bar_update.json["data"]["pricing"]["price_eur"] == 2.15
    history = authenticated.get("/api/v1/admin/pricing/history/aluminium")
    assert history.status_code == 200
    assert history.json["data"]["items"][0]["new_price_eur"] == 2.15


def test_master_price_api_rejects_non_eur_and_invalid_values(authenticated):
    assert authenticated.patch("/api/v1/admin/pricing/products/aluminium", json={
        "currency": "USD", "price_eur": 3,
    }).status_code == 422
    assert authenticated.patch("/api/v1/admin/pricing/products/aluminium", json={
        "currency": "EUR", "price_eur": -1,
    }).status_code == 422
    zero = authenticated.patch("/api/v1/admin/pricing/products/aluminium", json={
        "currency": "EUR", "price_eur": 0, "pricing_status": "configured",
    })
    assert zero.status_code == 200
    assert zero.json["data"]["pricing"]["price_eur"] == 0


def test_manager_can_view_pricing_but_cannot_edit(app, authenticated):
    store = app.extensions["store"]
    store.update_one("users", {"_id": "user-demo-admin"}, {"role_id": "manager_sales_admin"})
    view = authenticated.get("/api/v1/admin/pricing/products")
    assert view.status_code == 200
    edit = authenticated.patch("/api/v1/admin/pricing/products/aluminium", json={
        "currency": "EUR", "price_eur": 3, "pricing_status": "configured",
    })
    assert edit.status_code == 403


def test_price_list_exposes_distributor_dealer_mpack_matrix_and_restricts_editing(app, authenticated):
    accounts = authenticated.get("/api/v1/admin/price-lists")
    assert accounts.status_code == 200
    assert [row["code"] for row in accounts.json["data"]["account_types"]] == ["DISTRIBUTOR", "DEALER"]
    assert all(row["code"] != "CUSTOMER" for row in accounts.json["data"]["account_types"])

    machines = authenticated.get("/api/v1/admin/price-lists?account_type=DISTRIBUTOR&category=mpacks")
    assert machines.status_code == 200
    machine = machines.json["data"]["machines"][0]
    matrix = authenticated.get(f"/api/v1/admin/price-lists?account_type=DISTRIBUTOR&category=mpacks&machine={machine['id']}")
    assert matrix.status_code == 200
    rows = matrix.json["data"]["matrix"]
    assert rows
    assert len(rows) == machine["sizes"]
    assert matrix.json["data"]["thicknesses"]
    assert set(rows[0]["prices_eur"]) == {"DISTRIBUTOR", "DEALER"}
    assert matrix.json["data"]["source"]["source"] == "RGF EUROPE"
    assert matrix.json["data"]["source"]["source_document"] == "Distributor.pdf"
    assert rows[0]["source_prices_eur"]["DISTRIBUTOR"]["50"] == 0.037
    assert rows[0]["source_box_prices_eur"]["DISTRIBUTOR"]["50"] == 7.34
    assert rows[0]["sheets_per_box"]["50"] == 200

    dealer_matrix = authenticated.get(f"/api/v1/admin/price-lists?account_type=DEALER&category=mpacks&machine={machine['id']}")
    assert dealer_matrix.status_code == 200
    assert dealer_matrix.json["data"]["source"]["source"] == "RGF USA"
    assert dealer_matrix.json["data"]["source"]["source_document"] == "Dealer.pdf"
    assert dealer_matrix.json["data"]["matrix"][0]["source_prices_eur"]["DEALER"]["50"] == 0.044
    assert dealer_matrix.json["data"]["matrix"][0]["source_box_prices_eur"]["DEALER"]["50"] == 8.81

    thickness = matrix.json["data"]["thicknesses"][0]
    updated = authenticated.patch("/api/v1/admin/price-lists/mpack", json={
        "account_type": "DEALER", "machine": machine, "width_mm": rows[0]["width_mm"],
        "length_mm": rows[0]["length_mm"], "thickness_micron": thickness,
        "price_per_sheet_eur": 0.123, "price_per_box_eur": 12.34,
    })
    assert updated.status_code == 200
    assert updated.json["data"]["price_per_sheet_eur"] == 0.123
    assert updated.json["data"]["price_per_box_eur"] == 12.34
    refreshed = authenticated.get(f"/api/v1/admin/price-lists?account_type=DEALER&category=mpacks&machine={machine['id']}")
    assert refreshed.json["data"]["matrix"][0]["prices_eur"]["DEALER"][str(thickness)] == 0.123
    assert refreshed.json["data"]["matrix"][0]["box_prices_eur"]["DEALER"][str(thickness)] == 12.34
    assert refreshed.json["data"]["matrix"][0]["source_prices_eur"]["DEALER"][str(thickness)] == 0.044

    store = app.extensions["store"]
    store.update_one("users", {"_id": "user-demo-admin"}, {"role_id": "manager_sales_admin"})
    denied = authenticated.patch("/api/v1/admin/price-lists/mpack", json={
        "account_type": "DEALER", "machine": machine, "width_mm": rows[0]["width_mm"],
        "length_mm": rows[0]["length_mm"], "thickness_micron": matrix.json["data"]["thicknesses"][0],
        "price_per_sheet_eur": 0.1, "price_per_box_eur": 1,
    })
    assert denied.status_code == 403


def test_mpack_machine_catalog_uses_all_persisted_source_models(app, authenticated):
    expected_models = {
        "GTO 46", "QUICKMASTER 46", "GTO 52 - PRINTMASTER 52",
        "SPEEDMASTER 52 / SX 52", "MO 65 / SORK", "SPEEDMASTER 72 / SORM",
        "SPEEDMASTER 74 (OLD MODEL) - SX 74", "SPEEDMASTER 74 - CD",
        "SPEEDMASTER 74 / 75 XL", "SPEEDMASTER 102 / SX 102",
        "SPEEDMASTER 102 CD / 102 CX", "SPEEDMASTER 105 XL / 106 XL",
        "SPEEDMASTER 145 XL", "SPEEDMASTER 162 XL",
    }
    lists = {}
    for account_type in ("DISTRIBUTOR", "DEALER"):
        response = authenticated.get(f"/api/v1/admin/price-lists?account_type={account_type}&category=mpacks")
        assert response.status_code == 200
        manufacturers = {row["name"]: row for row in response.json["data"]["manufacturers"]}
        assert manufacturers["Heidelberg"]["size_rows"] == 15
        heidelberg = {row["machine_model"]: row for row in response.json["data"]["machines"] if row["manufacturer"] == "Heidelberg"}
        assert set(heidelberg) == expected_models
        assert len(heidelberg) == len(expected_models)
        lists[account_type] = heidelberg
        filtered = authenticated.get(f"/api/v1/admin/price-lists?account_type={account_type}&category=mpacks&manufacturer=Heidelberg")
        assert filtered.status_code == 200
        assert filtered.json["data"]["manufacturer"] == "Heidelberg"
        assert {row["manufacturer"] for row in filtered.json["data"]["machines"]} == {"Heidelberg"}
        assert len(filtered.json["data"]["machines"]) == len(expected_models)
        grouped_models = {row["model"] for row in filtered.json["data"]["models"]}
        assert grouped_models == expected_models
        assert all(row["machine_model"] in expected_models for row in filtered.json["data"]["models"])
        assert all(row["rows"] for row in filtered.json["data"]["models"])
    assert set(lists["DISTRIBUTOR"]) == set(lists["DEALER"])
    assert lists["DISTRIBUTOR"]["SPEEDMASTER 102 CD / 102 CX"]["sizes"] == 2

    machine_id = "Heidelberg::SPEEDMASTER 102 CD / 102 CX"
    detail = authenticated.get(f"/api/v1/admin/price-lists?account_type=DISTRIBUTOR&category=mpacks&machine={machine_id}")
    assert detail.status_code == 200
    assert len(detail.json["data"]["matrix"]) == 2
    assert len(detail.json["data"]["thicknesses"]) == 12
    assert all("price_per_box" not in cell for row in detail.json["data"]["matrix"] for cell in row["prices_eur"].values())

    distributor_gto = authenticated.get("/api/v1/admin/price-lists?account_type=DISTRIBUTOR&category=mpacks&machine=Heidelberg%3A%3AGTO%2046")
    dealer_gto = authenticated.get("/api/v1/admin/price-lists?account_type=DEALER&category=mpacks&machine=Heidelberg%3A%3AGTO%2046")
    assert distributor_gto.status_code == dealer_gto.status_code == 200
    distributor_row = distributor_gto.json["data"]["matrix"][0]
    dealer_row = dealer_gto.json["data"]["matrix"][0]
    assert distributor_row["source_prices_eur"]["DISTRIBUTOR"]["50"] == 0.037
    assert dealer_row["source_prices_eur"]["DEALER"]["50"] == 0.044
    assert distributor_row["sheets_per_box"]["50"] == dealer_row["sheets_per_box"]["50"] == 200


def test_exchange_cache_has_provider_dates_expiry_and_cached_fallback(app):
    service = app.extensions["exchange_rate_service"]
    live = service.get_rates(force=True)
    assert live["source"] == "live"
    for target in ("USD", "INR"):
        row = app.extensions["store"].find_one("exchange_rates", {"_id": f"EUR_{target}"})
        assert row["base_currency"] == "EUR"
        assert row["target_currency"] == target
        assert row["provider"] == "test-rates"
        assert row["fetched_at"] is not None
        assert row["expires_at"] is not None

    class UnavailableProvider:
        name = "ECB"
        source = "Frankfurter API"

        def get_rates(self, _base, _targets):
            raise RuntimeError("provider offline")

    service.provider = UnavailableProvider()
    cached = service.get_rates(force=True)
    assert cached["source"] == "cached"
    assert cached["stale"] is True
    assert "last stored rate" in cached["warning"]


def test_quotation_persists_eur_master_and_conversion_snapshot(app, authenticated):
    app.extensions["store"].update_one("products", {"_id": "mtech-mpack"}, {
        "pricing": {"pricing_type": "formula", "price": 10, "master_currency": "EUR", "unit": "sqm"},
        "pricing_status": "configured",
    })
    added = authenticated.post("/api/v1/cart/items", json={
        "customer_id": "company-moneda-demo", "product_id": "mtech-mpack", "currency": "USD", "quantity": 1,
        "configuration": {"length": 1000, "width": 1000, "dimension_unit": "mm", "thickness_micron": 100},
    })
    assert added.status_code == 201
    created = authenticated.post("/api/v1/quotations", json={
        "customer_id": "company-moneda-demo", "currency": "USD",
    })
    assert created.status_code == 201
    quote = created.json["data"]
    assert quote["master_currency"] == "EUR"
    assert quote["quotation_currency"] == "EUR"
    assert quote["currency"] == "EUR"
    assert quote["pricing_policy"] == "eur_only_no_tax_v1"
    assert quote["exchange_rate"] == 1
    assert quote["exchange_rate_provider"] == "master"
    assert quote["exchange_rate_source"] == "master"
    assert quote["lines"][0]["master_price_eur"] == quote["lines"][0]["master_unit_price"]
    assert quote["lines"][0]["converted_price"] == quote["lines"][0]["unit_price"]
    assert "tax_amount" not in quote["lines"][0]
    assert "tax_amount" not in quote["totals"]


def test_web_x_press_thickness_pricing_is_independent_and_preserves_snapshots(app, authenticated):
    from io import BytesIO
    from pathlib import Path

    from pypdf import PdfReader

    from app.services.seed import sync_blanket_catalog

    store = app.extensions["store"]
    g3, g8 = "mtech_web_x_press_g3", "mtech_web_x_press_g8"
    legacy = {**store.find_one("products", {"_id": g8})["pricing"], "price": 70, "variant_prices": {}}
    legacy.pop("manage_by_thickness")
    store.update_one("products", {"_id": g8}, {"pricing": legacy, "price_updated_by": "previous-admin"})
    store.insert_one("price_history", {
        "_id": "legacy-web-price", "resource_id": g8, "product_id": g8, "changed_by": "previous-admin",
    })
    data = Path(app.config["DATA_DIRECTORY"])
    sync_blanket_catalog(store, data)

    def listing():
        return authenticated.get("/api/v1/admin/pricing/products?family=blankets").json["data"]["items"]

    rows = listing()
    variants = {row["id"]: row for row in rows if "web_x_press" in row["id"]}
    expected = {f"{g3}:109:1.7": 70, f"{g3}:110:1.96": 70, f"{g8}:109:1.93": 79, f"{g8}:110:1.96": 79}
    assert {key: row["pricing"]["price_eur"] for key, row in variants.items()} == expected
    account = authenticated.get("/api/v1/admin/price-lists?account_type=DEALER&category=blankets").json["data"]
    assert {row["id"] for row in account["items"] if "web_x_press" in row["id"]} == set(expected)
    unrelated = next(row for row in rows if row["id"] == "mtech_active_sf")

    def payload(resource_id):
        model, article, thickness = resource_id.split(":")
        return {"company_id": "company-moneda-demo", "product_id": model, "currency": "EUR", "quantity": 1,
                "configuration": {"thickness_mm": float(thickness), "article_no": article,
                                  "length": 625, "width": 1600, "dimension_unit": "mm", "format_type": "cut_format"}}

    def preview(resource_id):
        request = payload(resource_id)
        response = authenticated.post(f"/api/v1/products/{request['product_id']}/price-preview", json=request)
        assert response.status_code == 200, response.json
        return response.json["data"]["line"]

    for key, price in expected.items():
        line = preview(key)
        assert (line["article_no"], line["base_unit_price_master"]) == (key.split(":")[1], price)

    selected = f"{g8}:109:1.93"
    assert authenticated.post("/api/v1/cart/items", json={**payload(selected), "customer_id": "company-moneda-demo"}).status_code == 201
    quote = authenticated.post("/api/v1/quotations", json={"customer_id": "company-moneda-demo", "currency": "EUR"})
    assert quote.status_code == 201, quote.json
    saved = quote.json["data"]
    assert saved["lines"][0]["article_no"] == "109"
    assert saved["lines"][0]["line_total"] == 79
    changed = authenticated.patch(f"/api/v1/admin/pricing/products/{selected}", json={"price_eur": 84})
    assert changed.status_code == 200, changed.json
    sync_blanket_catalog(store, data)
    sync_blanket_catalog(store, data)
    for key, price in expected.items():
        assert preview(key)["base_unit_price_master"] == (84 if key == selected else price)
        history = authenticated.get(f"/api/v1/admin/pricing/history/{key}").json["data"]
        assert history["total"] == (1 if key == selected else 0)
    refreshed = listing()
    assert sum("web_x_press" in row["id"] for row in refreshed) == 4
    assert next(row for row in refreshed if row["id"] == unrelated["id"])["pricing"] == unrelated["pricing"]
    assert store.find_one("price_history", {"_id": "legacy-web-price"})["changed_by"] == "previous-admin"
    assert store.find_one("products", {"_id": g8})["legacy_model_pricing"]["pricing"]["price"] == 70
    quote_url = f"/api/v1/quotations/{saved['_id']}"
    assert authenticated.get(quote_url).json["data"]["lines"] == saved["lines"]
    pdf = authenticated.get(quote_url + "/pdf?preview=true")
    assert pdf.status_code == 200
    pdf_text = " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf.data)).pages)
    assert "109" in pdf_text and "79.00" in pdf_text
    order = authenticated.post(quote_url + "/convert-to-order", json={})
    assert order.status_code == 201, order.json
    assert order.json["data"]["totals"]["grand_total"] == 79
