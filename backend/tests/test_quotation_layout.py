from __future__ import annotations

from datetime import timedelta
from io import BytesIO

import pytest
from pypdf import PdfReader

from app.quotations.pdf import _display_date, _line_configuration
from app.quotations.pdf import render_quotation_pdf
from app.repositories.store import utcnow


@pytest.mark.parametrize(
    ("line_count", "long_description", "table_pages"),
    [(1, False, [1]), (10, False, [2]), (17, False, None), (30, False, None), (17, True, None)],
)
def test_quotation_pdf_paginates_product_rows(app, line_count, long_description, table_pages):
    lines = [
        {
            "product_name": f"Synthetic Product {index:02}",
            "description": (
                f"Description {index:02} start "
                + "Compatible with high-speed commercial sheet-fed production. " * 8
                + f"Description {index:02} end"
                if long_description else "Commercial sheet-fed packaging for conventional inks"
            ),
            "configuration": {"thickness_mm": 1.96, "length": 1000, "width": 1000 + index, "format_type": "cut_format"},
            "quantity": 1, "unit_price": 42, "line_total": 41.37, "discount_percent": 1.5,
        }
        for index in range(1, line_count + 1)
    ]
    grand_total = round(41.37 * line_count, 2)
    with app.app_context():
        document = render_quotation_pdf({
            "quotation_number": "SYNTHETIC", "currency": "EUR", "lines": lines,
            "totals": {"subtotal": 42 * line_count, "discount_amount": 0.63 * line_count, "grand_total": grand_total},
        })

    assert document.startswith(b"%PDF-")
    reader = PdfReader(BytesIO(document), strict=True)
    pages = [page.extract_text() for page in reader.pages]
    for index, (page, text) in enumerate(zip(reader.pages, pages), start=1):
        assert float(page.mediabox.width) == pytest.approx(595.276, abs=0.01)
        assert float(page.mediabox.height) == pytest.approx(841.89, abs=0.01)
        assert f"Page {index}\n" in text
    pages_with_products = []
    for index, text in enumerate(pages, start=1):
        if "Synthetic Product" in text:
            pages_with_products.append(index)
            assert text.count("PRODUCT AND DESCRIPTION") == 1
            assert text.index("PRODUCT AND DESCRIPTION") < text.index("Synthetic Product")
    if table_pages is None:
        assert len(pages_with_products) > 1
    else:
        assert pages_with_products == table_pages
        if line_count == 1:
            assert len(pages) == 1

    text = "\n".join(pages)
    cursor = 0
    for index, line in enumerate(lines, start=1):
        name = line["product_name"]
        assert text.count(name) == 1
        cursor = text.index(name, cursor) + len(name)
        row_page = next(page for page in pages if name in page)
        assert f"Size: 1000 x {1000 + index} mm" in row_page
        if long_description:
            start = row_page.index(f"Description {index:02} start")
            end = row_page.index(f"Description {index:02} end", start)
            assert "\n" in row_page[start:end]
    assert text.count("1.5% discount") == line_count
    assert text.count("Grand total") == 1
    assert f"EUR {grand_total:,.2f}" in text[text.index("Grand total", cursor):]


def test_customer_facing_pdf_template_has_four_columns_equal_stripe_and_conditional_discounts(app):
    now = utcnow()
    base_line = {
        "product_id": "internal-product-id", "article_no": "105", "sku": "INTERNAL-SKU",
        "product_name": "MTech Magnum SF", "description": "Premium Packaging",
        "configuration": {}, "quantity": 10, "unit_price": 5246.15,
        "line_total": 60356.95, "tax_amount": 9206.99, "tax_rate": 18,
    }
    quotation = {
        "quotation_number": "MT-MONEDA-001", "currency": "INR", "created_at": now,
        "expiry_date": now + timedelta(days=30), "proforma_validity_days": 30,
        "issuer_snapshot": {"name": "Moneda Technologies"},
        "customer_company_snapshot": {"name": "Moneda Unicus LLP"},
        "customer_snapshot": {"name": "Moneda Unicus LLP"},
        "creator_snapshot": {"name": "Athul Nair", "email": "athul@example.com", "phone": "+91 98765 43210"},
        "salesperson_snapshot": {"name": "Changed Later", "email": "changed@example.com"}, "payment_terms": "Advance",
        "transport": {"label": "By Consignee", "description": "To be borne by consignee"},
        "exchange_rate": 109.821, "exchange_rate_provider": "Test",
        "lines": [
            {**base_line, "discount_percent": 0},
            {**base_line, "discount_percent": 2.5},
            {**base_line, "discount_percent": 5},
        ],
        "totals": {
            "subtotal": 157384.5, "discount_amount": 3934.61, "taxable_amount": 153449.89,
            "tax_amount": 27620.98, "transport_cost": 0, "transport_tax_amount": 0,
            "grand_total": 181070.87,
        },
        "commercial_conditions": {"incoterms": "ICC INCOTERMS 2020: Ex Works unless specified."}, "notes": "",
        "customer_notes": "Please confirm delivery schedule before dispatch.\n<script>alert(1)</script>",
    }
    with app.app_context():
        html = app.jinja_env.get_template("quotation/quotation.html").render(
            quotation=quotation, logo_uri="logo.svg", display_date=_display_date,
            line_configuration=_line_configuration,
        )

    assert "article" not in html.lower()
    assert "internal-product-id" not in html and "INTERNAL-SKU" not in html and ">105<" not in html
    assert "Product and description" in html
    assert "<th class=\"center\">Qty</th>" in html
    assert "<th class=\"right\">Unit price</th>" in html
    assert "<th class=\"right\">Total</th>" in html
    assert "2.5% discount" in html and "5% discount" in html and "0% discount" not in html
    assert "33.333333%" in html and "66.666666%" in html
    assert "Converted from the EUR master catalog" not in html
    assert "Rate provider" not in html
    assert "exchange-rate metadata" not in html
    assert "ICC INCOTERMS 2020" not in html
    assert "Ex Works unless specified" not in html
    assert "Customer Notes" in html
    assert "Please confirm delivery schedule before dispatch." in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html
    assert "Made by: Athul Nair" in html
    assert "Creator email: athul@example.com" in html
    assert "Creator phone: +91 98765 43210" in html
    assert "Changed Later" not in html
    assert "Skip to content" not in html

    historical = dict(quotation)
    historical.pop("customer_notes")
    historical.pop("creator_snapshot")
    historical["salesperson_snapshot"] = {"name": "Historical Creator"}
    with app.app_context():
        historical_html = app.jinja_env.get_template("quotation/quotation.html").render(
            quotation=historical, logo_uri="logo.svg", display_date=_display_date,
            line_configuration=_line_configuration,
        )
    assert "Customer Notes" not in historical_html
    assert "Made by: Historical Creator" in historical_html
    assert "Creator email:" not in historical_html
    assert "Creator phone:" not in historical_html
    assert "undefined" not in historical_html and "None" not in historical_html

    with app.app_context():
        pdf_bytes = render_quotation_pdf(quotation)
    pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf_bytes)).pages)
    assert "Converted from the EUR master catalog" not in pdf_text
    assert "Rate provider" not in pdf_text
    assert "ICC INCOTERMS 2020" not in pdf_text
    assert "This document preserves" not in pdf_text
    assert "CUSTOMER NOTES" in pdf_text
    assert "Please confirm delivery schedule before dispatch." in pdf_text
    assert "<script>alert(1)</script>" in pdf_text
    assert "Made by: Athul Nair" in pdf_text
    assert "Creator email: athul@example.com" in pdf_text
    assert "Creator phone: +91 98765 43210" in pdf_text
    assert "Skip to content" not in pdf_text
