# Product terminology and technical data sheets

Catalogue category labels are mapped in `data/catalog/category_display.json`. The keys preserve existing IDs and pricing. Only exact category labels are translated. Mini Offset and product application specifications are retained. Underpacking material descriptions are retained where paper or polyester cannot be established.

`data/catalog/tds.json` is the single mapping source. No TDS files were found in the catalogue assets. The three files in `data/price_lists/` are price lists and have no TDS mapping. The products array is empty, so no View TDS button is currently displayed.

To add a real sheet, place the PDF beneath `data/tds/` and add a products entry containing `product_id`, `product_name`, `brand`, `available` (true), and `path` (relative to data, beginning with tds/). The stored product brand must match Sunrise or PMBL, or B4P on a bar category. Third-party brands, missing files, paths outside data/tds and files without a PDF signature are rejected. These checks run for both product metadata and each document request. Existing product records without authoritative brand fields need verified brand metadata before eligibility can be enabled. No brand is inferred from a product name.

The calculator product configurator opens the document in the existing modal component, with a PDF frame and a download action. The modal retains the existing close button, Escape and focus behavior.

Unresolved catalogue scope follows the available data. No standalone Strip Plate, roller, plotter, AWC, die punching, inline or cylinder catalogue products were found. Their requested label translations are configured for matching category labels. MPack is described as calibrated underpacking material, with insufficient evidence to classify it as paper or polyester. Legacy Polipack records stay excluded from new selection. No technical description, pricing or archived quotation/order snapshot was rewritten.

Validation completed with 17 backend catalogue/TDS checks and 36 frontend unit tests. TypeScript and build validation are rerun after the final viewer integration. No actual product TDS PDF was available for product-level visual acceptance.

Final validation passed TypeScript, production build, all 36 Node tests, 17 focused backend tests and Chromium checks for the TDS frame, download filename and modal close with a synthetic PDF response. Real product TDS content was unavailable. The frontend Docker build receives the shared category JSON explicitly. Docker image execution was not performed. `git diff --check` passed and the Git index remains empty on main.
