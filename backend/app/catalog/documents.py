"""Read-only catalogue presentation and verified in-house technical documents."""
import json
from pathlib import Path
from urllib.parse import quote
from flask import current_app, has_app_context


def data_root():
    return Path(current_app.config["DATA_DIRECTORY"]) if has_app_context() else Path(__file__).resolve().parents[3] / "data"


def category_display(name):
    path = data_root() / "catalog/category_display.json"
    names = json.loads(path.read_text(encoding="utf-8"))["names"]
    return next((value for key, value in names.items() if key.casefold() == str(name).strip().casefold()), name)


def tds_document(product):
    root = data_root().resolve()
    mapping = root / "catalog/tds.json"
    if not mapping.is_file():
        return None
    config = json.loads(mapping.read_text(encoding="utf-8"))
    for entry in config["products"]:
        if entry.get("product_id") != product.get("_id") or entry.get("available") is not True:
            continue
        brand = str(entry.get("brand", "")).casefold()
        if brand not in {"sunrise", "pmbl", "b4p"}:
            continue
        if brand == "b4p" and str(product.get("category_id", "")).casefold() not in {"bars", "bar"}:
            continue
        # Verify the product's stored brand. A mapping cannot relabel a third-party product.
        actual = str(product.get("brand") or "").casefold()
        if actual != brand:
            continue
        path = (root / str(entry.get("path", ""))).resolve()
        if not path.is_relative_to(root / "tds") or path.suffix.lower() != ".pdf" or not path.is_file():
            continue
        with path.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                continue
        return path
    return None


def present_product(row):
    result = dict(row)
    result["category_name"] = category_display(row.get("category_name", ""))
    result["tds"] = None
    if tds_document(row):
        result["tds"] = {"url": "/api/products/" + quote(str(row["_id"]), safe="") + "/tds"}
    return result
