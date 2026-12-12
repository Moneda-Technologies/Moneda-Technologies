import json
import pytest
from app.catalog.documents import tds_document, present_product, category_display


@pytest.mark.parametrize("brand,category,available,exists,expected", [
    ("Sunrise", "blankets", True, True, True),
    ("PMBL", "blankets", True, True, True),
    ("B4P", "bars", True, True, True),
    ("B4P", "blankets", True, True, False),
    ("Third party", "blankets", True, True, False),
    ("Sunrise", "blankets", False, True, False),
    ("Sunrise", "blankets", True, False, False),
])
def test_document_eligibility(app, tmp_path, brand, category, available, exists, expected):
    (tmp_path / "catalog").mkdir()
    (tmp_path / "tds").mkdir()
    (tmp_path / "catalog/tds.json").write_text(json.dumps({"products": [{"product_id": "test", "brand": brand, "available": available, "path": "tds/test.pdf"}]}))
    if exists:
        (tmp_path / "tds/test.pdf").write_bytes(b"%PDF-1.7 synthetic fixture")
    app.config["DATA_DIRECTORY"] = tmp_path
    with app.app_context():
        assert bool(tds_document({"_id": "test", "brand": brand, "category_id": category})) == expected


def test_no_existing_tds_or_fabricated_mapping(app):
    with app.app_context():
        assert present_product({"_id": "image_sunrise", "category_name": "Offset"})["tds"] is None
        assert category_display("Offset") == "Offset printing blankets"
        assert category_display("Unclassified") == "Unclassified"


def test_pdf_preview_download_and_missing(app, authenticated, tmp_path):
    (tmp_path / "catalog").mkdir()
    (tmp_path / "tds").mkdir()
    (tmp_path / "catalog/tds.json").write_text(json.dumps({"products": [{"product_id": "test", "brand": "Sunrise", "available": True, "path": "tds/test.pdf"}]}))
    (tmp_path / "tds/test.pdf").write_bytes(b"%PDF-1.7 synthetic fixture")
    app.extensions["store"].insert_one("products", {"_id": "test", "brand": "Sunrise", "active": True, "category_id": "blankets"})
    app.config["DATA_DIRECTORY"] = tmp_path
    # Category projection config remains required for catalog detail serialization.
    (tmp_path / "catalog/category_display.json").write_text(json.dumps({"names": {}}))
    preview = authenticated.get("/api/products/test/tds")
    assert preview.status_code == 200 and preview.mimetype == "application/pdf"
    assert "inline" in preview.headers["Content-Disposition"]
    preview.close()
    download = authenticated.get("/api/products/test/tds?download=1")
    assert download.headers["Content-Disposition"].startswith("attachment")
    download.close()
    (tmp_path / "tds/test.pdf").unlink()
    assert authenticated.get("/api/products/test/tds").status_code == 404
