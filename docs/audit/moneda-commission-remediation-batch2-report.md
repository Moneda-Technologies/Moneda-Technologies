# Moneda commission remediation - Batch 2

Date: 2026-12-01, Asia/Calcutta. Existing `main`, HEAD `1af03028b1c7784ac428cbc862b485cbb01e5f68`. All changes remain uncommitted; index empty.

## Scope and outcome

The final audit, Batch 1 report, Step 5 settlement report and Step 6 UI validation report were read and checked against the current source/tests. Batch 1 terminal-state, recipient DTO and exact EUR guards remain present. Only findings A/H4, B/M1 and C/M2 are addressed here. No frontend redesign, role grant, migration, data correction, financial-policy change or infrastructure work was undertaken.

| Finding | Result |
| --- | --- |
| A - Mongo-shaped dates crash legacy incentive reads | Fixed locally. Central date normalization and non-mutating compatibility reads cover all four legacy list/detail paths. Invalid evidence is explicit and no date is invented. |
| B - Verified zero-liability publication cannot archive | Fixed locally. A fully verified empty publication or explicit zero-amount accrual set can pass the existing archive/cancellation workflow. Missing/corrupt/unknown and outstanding liability remain blocked. |
| C - Customer-only reversal blocked after a legacy read | Fixed for verified records: reads no longer create the false PAID lock, and existing authorized linked reversal works without enabling customer payout. Previously contaminated/ambiguous PAID history remains blocked for evidence review; no automatic historical correction is authorized. |

These are isolated local results, not a declaration of production readiness or live Mongo transaction acceptance.

## A. Date normalization and read-only compatibility presentation

### Confirmed root cause and affected paths

Default PyMongo/BSON decoding produces naive UTC `datetime` values. `service.recompute_incentive_totals` directly compared the stored due value with aware `utcnow()`, causing `TypeError`. Native calendar dates, ISO strings and extended JSON representations also cannot safely participate in that direct comparison. The internal list additionally compared unnormalized `created_at` with aware request filters.

Both API prefixes (`/api` and `/api/v1`) share the affected handlers:

- GET `/incentives`: recomputation and creation-date range comparisons.
- GET `/incentives/<id>`: recomputation.
- GET `/customer-incentives/<id>`: recomputation.
- GET `/customer-incentives`: did not previously recompute, but returned unnormalized date representations; it now uses the same read-only presentation.

The old recomputation also wrote totals/status/updated_at on GET. This was the independent cause of finding C, not a permission or payout-eligibility change.

### Implemented contract

`finance/dates.py:finance_date` centralizes legacy read date handling and reuses the repository's `ensure_utc` for datetimes:

- Aware datetimes preserve their instant and normalize to UTC. Default naive BSON/PyMongo datetimes retain their documented UTC meaning, not the operating system's local timezone.
- Native `date` values and timezone-free ISO API dates/times use the existing finance API's UTC calendar convention. Date-only values represent midnight of that UTC day. No new IST/server-local reinterpretation is introduced.
- ISO timestamps with `Z` or explicit offsets preserve their instant.
- Mongo extended JSON `$date` ISO, epoch milliseconds and canonical `$numberLong` milliseconds, plus BSON `DatetimeMS`, normalize without a Mongo connection. Millisecond arithmetic does not pass through floating point.
- Missing/invalid/unsupported/out-of-range evidence returns `None`. Raw unlabelled epoch numbers, malformed wrappers and booleans are rejected. No current-date or +30-day fallback is used.

`read_incentive_totals` uses compatibility arithmetic with persistence disabled. Date issues appear as `date_review_required` and a fixed list of `date_review_fields`; invalid output date fields are null. An activated record without a valid due date is flagged and its stored lifecycle label is retained, rather than becoming ACTIVE/DUE/OVERDUE by inference. Missing optional activation dates remain null. Managed records retain their stored lifecycle; canonical recipient balances still come from the ledger projection. Terminal legacy labels remain terminal.

Legacy internal creation-date filters use the same normalizer. Invalid/blank filters and an overflowing inclusive end day return 422 `INVALID_INCENTIVE_DATE_FILTER`, without modifying financial records. Unknown creation dates cannot pass an active date range.

The existing explicit mutation paths may still call the persistence-enabled recomputation helper; they are not GET-side repairs. Normalized dates and diagnostics are response-only, never a historical date migration. Batch 1 authorization precedes presentation, and its parent/nested/line allowlists and recipient aggregate scope remain intact. Only the two safe date-diagnostic fields were added to the response contract.

## B. Verified empty liability and archive lifecycle

### Confirmed root cause

`settlements.require_reversed` contained `or not ids`, rejecting every managed parent without an ACCRUAL. A Superadmin-created order with customer incentive disabled validly publishes zero internal/customer lines, zero gross and zero ledger entries under existing creator policy. There is nothing to submit to the reversal endpoint, so archive was permanently blocked.

### Before and after

Before: even a valid empty publication returned 409 `COMMISSION_ADJUSTMENT_REQUIRED`.

After: removal of the blanket empty-set rejection is guarded by positive verification, not an assumption that an absent balance is zero:

1. `validate_allocations` still validates the exact snapshot/allocation set and ledger publication; `expected_entries` still requires the canonical engine/version, source references, explicit EUR and exact internal gross reconciliation.
2. Empty expected entries require matching persisted source/final/publication IDs, PUBLISHED states and ledger versions. Parent order must be the actual final OC.
3. The empty customer policy must be explicitly disabled; customer amount, internal mirror, paid amount and deduction must be present, valid and zero. PAID/payout-linked history, credit notes and adjustments remain review blockers.
4. The existing global financial projection must have no discrepancy. Missing expected accruals, broken allocation sets and orphaned movements remain rejected.
5. Nonempty sets retain the existing all-accruals-reversed/no-pending-reservations guard, including explicit zero-amount entries. No nonzero entitlement is written off, deleted or silently reversed.

DELETE `/orders/<id>` remains Superadmin-only, transactional and subject to active-payment, paid-history and credit-note checks. DELETE `/incentives/<id>` and the direct cancellation service retain their existing policies and shared guard. Ordinary Admin already has the existing `incentives.delete` grant; this batch preserves it, while OC archiving remains Superadmin-only. Employees/managers remain denied. No new permission was added.

Snapshots, source references, original accruals and prior audit rows remain intact; archive/cancellation appends its existing history. Repeated incentive cancellation returns 200 without another cancellation audit or financial mutation; the existing transaction source-lock revision/timestamp can advance. Repeated OC archive retains its existing 404 not-found response and has no further effect. No API status contract was broadened merely for retries.

Existing fully reversed cash history and separate recovery obligations remain governed by the prior ledger rules, never erased or discharged by this change. No recovery-collection/write-off policy was introduced.

## C. Customer-only correction and unchanged payout restrictions

### Confirmed root cause

For a managed customer-only parent, internal gross/remaining is zero even while the customer accrual is nonzero. Legacy GET recomputation used that internal mirror and receipt confirmation to persist parent status PAID. `_eligibility` correctly treats unexplained PAID history as `UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY`; `reverse` then refused a previously valid correction.

### Correction and safeguards

All legacy GETs are now non-mutating, and managed compatibility recomputation no longer derives PAID from the internal parent balance. Existing `reverse` policy is unchanged: an active stored Superadmin, exact original accrual, fresh balance token, reason, exact capped amount and idempotency key are required. The transaction/source lock, immutable movement/audit references, duplicate/conflicting request protection and reservation safeguards remain in force.

The Step 5 approved model explicitly permits customer liability cancellation within the original frozen bearer bucket. This is an economic reversal, not a payout to an unverified beneficiary. Both `CUSTOMER_BENEFICIARY_UNVERIFIED` and `CUSTOMER_ELIGIBILITY_POLICY_UNAPPROVED` remain; customer settlement approval continues to fail server-side. No beneficiary mapping, payment amount, FX rate, eligibility rule or payout authority was invented.

Tests exercise customer-only publication -> all four legacy reads -> exact customer reversal -> duplicate retry -> all four reads again, while preserving original ledger/snapshot/audit facts. Mixed-recipient tests prove employee and manager balances are unchanged by a customer correction. Unauthorized service/API and unauthenticated requests leave financial records unchanged.

### Historical ambiguity remains blocked

A previously stored PAID flag cannot safely be distinguished from genuine legacy payout activity using internal gross zero alone. Reads retain that flag; reversal still rejects it. An authorized evidence review must establish actual payments, payout/credit/adjustment links and the exact original source before a separately approved correction can be designed. This batch does not clear flags, backfill ledger movements, invent beneficiaries or run data repairs.

## Exact files changed

Existing files changed relative to the pre-Batch-2 working tree:

1. `backend/app/finance/service.py` - non-mutating read presentation, normalized legacy date comparison, managed/terminal lifecycle preservation.
2. `backend/app/finance/routes.py` - four read handlers use non-mutating presentation, normalized/validated date filters and safe diagnostic fields.
3. `backend/app/finance/settlements.py` - verified-empty publication exception to the existing reversal/archive guard; no settlement/reversal command policy change.

New files:

4. `backend/app/finance/dates.py` - centralized UTC/calendar/BSON legacy read normalization.
5. `backend/tests/test_commission_remediation_batch2.py` - focused isolated date/read/archive/customer-correction regression checks.
6. `docs/audit/moneda-commission-remediation-batch2-report.md` - this report.

All prior Step 2-6 and Batch 1 changes remain, including their shared-file edits. No existing test assertion was removed or weakened. No frontend/configuration/dependency/seed/migration/template file changed in Batch 2.

## Validation and baseline

All executions disable dotenv loading, clear Mongo/provider environment configuration, use synthetic credentials and MemoryStore/TestConfig, deny outbound socket connections and put document artifacts in Temp. BSON round trips are offline encode/decode operations. No real provider, production account, persistent Mongo instance, VPS or migration is involved.

Final focused/combined results and integrity evidence are recorded below after completion.

Development checks exposed test-fixture/assertion issues, not baseline exceptions: MemoryStore collections are lists; exact zero can be spelled `0`; successful idempotent commands advance lock metadata; Admin's existing incentive-delete grant must be preserved. A zero-rate fixture lacked a valid supported configuration, so the explicit-zero test now uses a valid positive rate on a zero base rather than changing configuration policy. These corrections preserve the original business/security rules. The initial 139-check run was 132 passed/7 failed; the next subset was 59 passed/3 failed. The corrected archive/reversal subset passed 65 checks. A subsequent 150-check full focused run passed before the final additional negative empty-customer-policy check. An intermediate combined run was stopped to include that last guard/check and is not reported as completed validation.

Frontend tests, TypeScript and build were not rerun because no frontend code changed; all frontend bytes are preserved. Prior browser/build results remain historical evidence, not new acceptance claims.

## Remaining acceptance boundaries and stop condition

- Real Mongo replica-set transactions, collection provisioning/indexes, concurrent clients, retry/failover and uncertain commits remain unverified. The transaction requirement/no-sequential-fallback remains unchanged. No live Mongo connection was attempted.
- Historical ambiguous PAID/unknown financial evidence needs explicit review, not automatic repair. Customer payout beneficiary/eligibility and recovery collection policies remain outstanding.
- Final-audit H5, M3 (token review UX), M4 (global scan/quarantine scale), bundle size and unrelated quotation-template typo remain outside Batch 2. Batch 1's foreign-receipt conversion-policy limitation remains.
- No production readiness, deployed browser success or live payout outcome is claimed.

All work remains on existing `main`, with no commit, push, deployment, VPS/production access, migration or persistent database change. **Stop after Batch 2. Do not begin Batch 3.**


### Explicit baseline recheck

The complete known selection was rerun against `test_api.py`, `test_business_restructure.py` and `test_order_deletion.py`: **15 failed, 97 deselected**, 15.30 seconds. Each matches the original audit/Batch 1 failure; no new result was dismissed based only on a similar status code.

| Test | Verified current failure, same as baseline |
| --- | --- |
| `test_user_cannot_read_or_modify_incentive_configuration` | Configurator GET 401 vs 403. |
| `test_superadmin_can_delete_oc_and_lower_roles_remain_denied` | Initial listing 401 vs 200. |
| `test_quotation_sequence_and_snapshot_immutability` | MT-MONEDA-001 vs old MT-MONEDA-DEMO-001. |
| `test_sent_quotation_can_be_resent_without_duplication_and_logs_event` | First send 422 vs 200. |
| `test_customer_specific_quotation_sequences_are_independent` | Retired-customer selection 403 vs 200. |
| `test_user_can_convert_own_authorized_quotation` | Configuration 401 vs 200. |
| `test_user_cannot_convert_another_users_quotation_outside_scope` | Denied request 401 vs 403. |
| `test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm` | Incentive GET 401 vs 200. |
| `test_authorized_admin_can_view_and_record_payment_but_not_confirm` | Incentive GET 401 vs 200. |
| `test_order_confirmation_configuration_is_server_authoritative` | Conversion 403 vs 201. |
| `test_order_confirmation_rejects_more_than_five_additional_recipients` | Conversion 403 vs 422. |
| `test_order_confirmation_rejects_invalid_additional_recipient` | Conversion 403 vs 422. |
| `test_non_superadmin_cannot_confirm_payment` | Confirmation 401 vs 403. |
| `test_category_incentive_configuration_is_superadmin_only` | Configuration GET 401 vs 200. |
| `test_india_inr_display_creates_eur_tax_free_quotation` | Retired-customer selection 403 vs 200. |

The first baseline command accidentally selected only the 13 cases in `test_api.py`; it reported 13 failed/174 deselected with the unrelated Superadmin-policy suite collected. The corrected command above included both remaining files and verified all 15. These are separate verification attempts, not 28 distinct failures.


### Final validation on the final source

| Check | Actual result |
| --- | --- |
| Batch 2 focused checks | **151 passed**, included in the final combined run. Covers ten valid date representations across four reads/two prefixes, invalid/missing dates and filters, read-only state, verified empty/zero archives, unknown/unreconciled/outstanding liability, retries/history, role boundaries, customer-only and mixed-recipient corrections, duplicate/excess/unauthorized requests and continued customer payout blocking. |
| Final combined relevant regression | **634 passed, 86 deselected**, 215.79 seconds. This includes the 151 Batch 2 tests plus all 483 previously selected Batch 1/existing cases. No new failing test remains in this executed selection. |
| Known baseline recheck | **15 failed, 97 deselected**, 15.30 seconds; each independently compared above. Not counted as passing. |
| Changed Python syntax | All five application/test files parse successfully. |
| Whitespace and diff | `git diff --check` passed; new Python/report whitespace checks passed. Git LF/CRLF normalization notices are not test failures. |
| Frontend/build/browser | Not rerun: no frontend bytes changed in Batch 2. No new browser or deployed acceptance claim. |
| Live Mongo transaction/concurrency | Not run. Offline BSON and isolated MemoryStore/mocks only. |

The combined run includes calculation, publication lifecycle, ledger, settlements/reversals, workspace scoping, Superadmin account policy, business structure, pricing, customer profile, receipt/OC deletion, order deletion and the relevant quotation/order/payment/incentive API selection. The 86 deselections are the 15 known baseline cases plus unrelated API cases, not passing checks. No full unrelated backend suite was claimed.

### Final preservation evidence

SHA-256 comparison covered all **334 pre-existing versionable project files**. All remain present. Only the three existing finance files listed above changed; **331 remain byte-identical**, including all existing tests, Batch 1 receipt/publication policy, canonical engine, ledger, prior audit reports, all frontend work, order routes/business logic and the unrelated quotation-template modification. Exactly the three documented new files were added. Shared-file edits build on the existing work rather than replacing it.

Branch remains `main`; HEAD remains `1af03028b1c7784ac428cbc862b485cbb01e5f68`; index empty. All earlier dirty/untracked work remains uncommitted. No branch operation, reset, clean, stash, commit, push, deployment, VPS/production access, migration, historical data correction or persistent database change occurred. **Batch 2 complete; stopped before Batch 3.**
