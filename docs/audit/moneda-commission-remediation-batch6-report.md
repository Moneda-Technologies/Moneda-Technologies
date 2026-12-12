# Moneda commission remediation Batch 6: legacy OC read compatibility

Date: 2026-12-11 (Asia/Calcutta). Existing branch `main`, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`. No commit or push.

## Root cause and affected paths

Batch 3 R7 was traced through `GET /api/order-confirmations` and
`GET /api/orders/<id>` and their `/api/v1` aliases. The confirmation list merges
historical rows from `orders` with `order_confirmations`, labels origin and
calls `_enrich_order_rows`. Detail resolves either storage collection and calls
the same strict `payment_rollup`. The working-order list also shares enrichment.

`payment_rollup` calls `receipt_policy.invoice_eur`. A historical OC without
authoritative grand-total evidence throws 409 `INVOICE_CURRENCY_REVIEW_REQUIRED`,
making the whole list or detail unavailable. Batch 3's null-data TypeError is
the test's downstream symptom, not the backend cause.

Historical schema evidence is the existing
`test_confirmation_origin_contract_distinguishes_linked_and_historical` fixture:
both a linked final OC and an old `orders` OC lack amounts. The existing
`_is_final_confirmation_record` supports legacy OC-number rows without modern
record metadata. Modern records support persisted EUR master/eur grand totals,
total_eur and the existing EUR order amount/grand-total sources. No new source,
FX calculation or fallback financial value was introduced.

Read first: Batch 3, Batch 4A and Batch 5 reports. Optional Batch 4B report is
absent. Batch 4A startup transaction sequencing is unchanged; Batch 5's real
MongoDB acceptance gate remains NOT VERIFIED.

## Compatibility decision and implementation

Added `payment_read_summary`, a display-only wrapper around the existing strict
rollup. Valid records retain the existing calculation and numeric outputs,
including explicit zero. On known invoice/receipt evidence errors it returns
null financial comparison fields, `REVIEW_REQUIRED` status and a
`payment_review` object containing the existing policy code and reason. Missing,
malformed and conflicting evidence have different reasons; none is converted
to zero or inferred from cached payment-state mirrors. Pending receipt count
remains a count, independent of unknown money. Other exceptions propagate.

Only OC/order list enrichment and detail use this wrapper. They expose the
existing payment summary fields plus `payment_review` (null on valid records).
Original stored invoice fields and snapshots remain present and untouched;
missing fields are not backfilled. The response conventions use JSON null and
the existing `success` / `json_safe` serializer.

Financial commands, strict `payment_rollup`, `invoice_eur`, startup repair,
publication and receipt confirmation were not relaxed. Authoritative invalid
totals still raise before financial changes can commit. The other order-route
rollup used during a financial operation still calls the strict function.

Access runs before projection: existing `orders.view` permission checks,
customer-scoped list queries and owner/customer detail checks are unchanged.
Admins retain their existing global customer list grant; unrelated-customer detail access still returns 403 under the existing detail policy. Employee/manager scope,
Batch 1 finance DTO allowlists and recipient filtering are unchanged. No customer
payout policy or authorization was added. Review messages contain validation
reasons, not other account/recipient data.

The helper performs no storage access or writes. Reads use existing copied
records and enrich response objects only. No snapshot, invoice amount, receipt,
commission or audit write is introduced. Existing BSON-decoded datetime
serialization is unchanged; naive/aware datetimes are tested through endpoints.
DatetimeMS and extended-JSON dates are tested through the unknown projection
without conversion or mutation; this does not claim expanded generic JSON
serializer support for out-of-range DatetimeMS.

## Files changed in this batch

- `backend/app/finance/service.py`: display-only summary helper.
- `backend/app/orders/routes.py`: list/detail projection calls and review DTO field.
- `backend/tests/test_commission_remediation_batch6.py`: new isolated regression cases.
- `docs/audit/moneda-commission-remediation-batch6-report.md`: this report.

No migration, backfill, configuration or frontend change.

## Tests and evidence

Focused coverage includes both API prefixes and storage collections; missing,
zero, nonzero, malformed, negative and conflicting totals; list/detail
readability; unchanged snapshots and financial collections; write guards;
unknown versus valid summary values; distinct review reasons; malformed receipt
evidence; BSON-decoded datetime endpoint serialization; extended date helper
compatibility; employee/manager customer restrictions; existing Admin access;
unauthenticated requests; strict synchronization rejection; and actual receipt
confirmation rejection with complete rollback of synthetic financial state.

Tests use the Batch 5 offline Python prelude: dotenv disabled, provider/Mongo
environment cleared, synthetic keys, empty Mongo URI, memory rate-limit store,
Temp PDF/upload directories and denied outbound sockets. No database connection
or provider action was used. `pytest.main` was invoked with `-q --tb=short
--show-capture=no -p no:cacheprovider`.

Combined selection: new Batch 6 tests, the original R7 node in
`test_production_cleanup.py`, plus `test_commission_calculation.py`,
`test_commission_lifecycle.py`, `test_commission_ledger.py`,
`test_commission_settlements.py`, `test_commission_workspace.py`, and
`test_commission_remediation_batch1.py`, `batch2.py`, `batch4a.py` (the latter
names have the same full `test_commission_remediation_` prefix).

Intermediate focused runs reported 47/50 passes and one incorrect new Admin
access expectation each. Existing policy grants global customer listing but
returns 403 for this unassigned-customer detail fixture. Assertions were corrected
to preserve both existing behaviors; no authorization code changed. These were
new test expectation errors, not dismissed as baseline application failures.

Final focused suite: **51 passed in 32.45 seconds**. Combined selection:
**563 passed in 219.36 seconds**, including the original Batch 3 R7 test and
the first 41 Batch 6 cases. Ten subsequently added access/date/confirmation
cases are covered by the final focused run. These overlapping totals are not
additive. No application source changed between these runs.

The Batch 3 R7 assertion now passes. All selected existing commission,
recipient-filtering, access-control and lifecycle cases pass; no new application
failure was observed. The broader 42 Batch 3 baseline failures were outside
this selection and were not rerun or claimed fixed. No passing claim is made
for those tests.

Python syntax checks and `git diff --check` passed. New test/report whitespace
checks passed. Existing Git LF/CRLF notices are normalization warnings.

Preservation manifest: **341 pre-existing versionable files**, none missing.
Only the two source files listed above changed; **339 remain byte-identical**.
Exactly two new files were added (the focused test and this report). Every prior
tracked/untracked change remains present. Final branch is `main`, HEAD unchanged,
index empty; all changes remain uncommitted. The existing unrelated template
edit remains untouched. Batch 6 is complete and stopped.

## Remaining limitations and stop boundary

Unknown records remain review-only for financial commands; this batch supplies
no missing invoice evidence and performs no historical correction. Consumers
must handle nullable read balances and REVIEW_REQUIRED status. No production
or browser acceptance is claimed. Real MongoDB transaction acceptance remains
unverified as documented in Batch 5.

No stale approval, external side-effect recovery, startup sequencing,
deployment workflow or Mongo infrastructure work was performed. No production
access, persistent database change, migration, deployment, staging, commit,
push, branch creation/switch, reset, clean, stash or discard operation occurred.
