# Moneda commission remediation — Batch 1

Date: 2026-12-01, Asia/Calcutta. Existing branch: `main`. HEAD: `1af03028b1c7784ac428cbc862b485cbb01e5f68`. All work remains uncommitted.

## Scope and outcome

This batch addresses only the three requested financial/lifecycle/access defects from the final audit:

1. Receipt operations reviving cancelled working Orders.
2. Hidden customer/manager information exposed by legacy incentive reads.
3. EUR receipts compared with display-currency invoice amounts at Advance finalization.

The final audit and Steps 3–6 reports were read and cross-checked against source. Original behavior was reproduced with isolated MemoryStore fixtures and a replay of original HEAD functions in private Python namespaces: cancelled Order became **Ready for Dispatch**; EUR 100 against an INR 10,000 / EUR 100 invoice was **PARTIALLY_PAID**; employee DTO retained a bearer alias and full internal exact gross **4.00**, despite only a visible employee allocation of **3.00**. No checkout file was reverted/replaced to perform those original-function probes.

The corrections preserve the exact commission engine, creator/rate scopes, publication transactions, append-only ledger and Step 5 settlement/reversal policies. No frontend, role document, dependency, configuration, migration or infrastructure change was introduced. This is not a production-readiness declaration or authorization for Batch 2.

## A. Terminal Orders stay terminal

### Root cause

`finance/routes.py:create_payment`, `update_payment`, `submit_payment` and confirmation paths called `finance/service.py:sync_order_payment_state`. The old rollup writer unconditionally selected a live working lifecycle from receipt/dispatch state, overwriting Cancelled. A later finalization guard then saw a live Order rather than the original cancellation. Working-order readiness/item writers offered a second implicit reopening route.

### Correction

- `finance/receipt_policy.py:terminal_order` recognizes terminal persisted status markers (`status`, `order_status`, `lifecycle_state`, `document_status`), deleted flags and common cancelled/canceled/deleted/archived forms.
- `finance/publication.py:require_receipt_source_live` checks both the persisted working source and linked final OC. Receipt create/edit/resubmit, confirmation, activation and publication use this common guard. It runs after existing caller authority/customer checks where applicable, inside the existing financial transaction/lock boundary.
- Invalid actions return **409 `ORDER_TERMINAL`** with an explanation that no reopening was performed. Client `status`/lifecycle fields cannot replace persisted evidence. Repeated rejected requests remain rejected, with no receipt, ledger, source-state or audit mutation committed.
- `sync_order_payment_state` returns a terminal source unchanged rather than selecting a live status. It no longer acts as an implicit reopen helper.
- `orders/routes.py:_write_working_order` checks the current stored source as well as the caller's snapshot, and includes terminal-state exclusions in its CAS query. Stale edits or materials-ready writes cannot erase the cancellation to bypass receipt/publication guards.
- Explicit existing void/delete cleanup remains available under its existing authorization/history protections. For unverified historical invoice evidence, cleanup does not infer currency or rewrite the order's monetary/state rollup. Receipt audit/history remains intact. This exception cannot confirm a receipt or finalize an Order.

### Endpoints

Both `/api` and `/api/v1` registrations remain supported:

- POST `/payments`
- PATCH `/payments/<id>`
- POST `/payments/<id>/submit`
- POST `/payments/<id>/confirm`
- POST `/incentives/<id>/confirm-payment` (compatibility activation)
- POST `/orders/<id>/finalize`
- Working-order writes/readiness use the same terminal invariant.

No reopen endpoint or new reopening permission was invented. Existing valid active-order partial receipts and the 30-day activation date are unchanged. Existing successful-receipt creation semantics were not redesigned; the duplicate/retry tests here verify that terminal-state rejection cannot be bypassed.

## B. Legacy incentive responses are recipient-scoped

### Root cause

`_serialize_incentive_for_actor` copied the entire parent and then filtered only its line array and a short list of prefixed customer fields. This left generic bearer aliases, nested identity/configuration data and the new exact parent gross in the response. For an employee, a numeric gross of 3 beside an unscoped exact gross of 4 exposed another recipient's amount. Filters/grouping could also retain aggregates created before the recipient/product filter.

### Correction

- Legacy parent and line DTOs now use explicit field allowlists. Customer/person/source-context nested snapshots are projected rather than blindly copied. Raw creator/manager snapshots, arbitrary extra parent fields, hidden bearer aliases and unscoped exact aggregates are not inherited.
- Internal lines are filtered to the employee's identity or the manager's existing permitted team/self set. Existing Admin/Superadmin customer authority remains in force; unsupported roles are rejected server-side.
- `_visible_accrual_totals` recomputes numeric and exact gross values only from the authorized, filtered lines. Exact strings are not invented for numeric-only legacy lines. Per-recipient grouping and product/category/recipient filters recompute the aggregate after filtering.
- Unattributable legacy parent paid/deduction/remaining fields are **null**, with `financial_totals_scope=VISIBLE_ACCRUALS_ONLY`, rather than exposing another recipient's financial activity or guessing its allocation. Full-internal legacy values remain available only where all contributing internal lines are visible. Customer views never inherit internal payout/deduction values.
- Detail `allocations`, totals and customer extras are built after recipient filtering. A crafted other-recipient ID cannot select hidden lines. A selected internal recipient does not receive unrelated customer extras.
- Internal list search runs against the scoped DTO: a hidden manager's name cannot be used to select the employee's row as an existence oracle. Authorization also precedes legacy read-side refreshes, so a denied row is not refreshed as a side effect of listing.
- Customer list/detail retains the existing visibility policy **and** the applicable source/recipient access boundary. Approved customer views preserve safe bearer aliases and supported fields; hidden customer views return 403. No customer payout is enabled.
- The newer workspace, ledger and settlement read/write endpoints keep their existing financial policy; the legacy changes do not create a second entitlement/settlement engine.

### Existing Admin authority — clarification

The actual seeded Admin role includes `customers.view_all`. Therefore “all Admin reads are assigned-customer-only” was too broad a description in the earlier audit. This batch preserves the actual existing grant, including internal records for customers without an explicit Admin assignment. It does **not** grant Admin customer-bearer visibility or settlement authority. Tests exercise that distinction. No role/permission records or business-role definitions were changed.

### Affected reads and callers

- GET `/incentives` — authorized recipient groups and their scoped scalar totals; existing search/status/date/product/category/recipient/order/customer/limit behavior remains subject to scope.
- GET `/incentives/<id>` — authorized lines, detail allocations and consistent exact/numeric totals; forged recipient IDs return no permitted allocation.
- GET `/customer-incentives` and `/customer-incentives/<id>` — customer-only DTO under existing visibility plus source access.
- GET `/customer-incentive-visibility` retains its existing safe visibility flag contract.
- Both API prefixes use the same functions. Legacy finance callers in `frontend/src/api/index.ts` and `frontend/src/pages/finance.ts` retain supported URLs. No frontend redesign or endpoint removal was used as a security control. No commission export endpoint exists; unrelated quotation/report exports were not altered.

## C. Advance validation uses a common authoritative EUR basis

### Root cause

`payment_rollup` summed float receipt mirrors and compared them with `order_amount`, which represents selected/display-currency commercial totals. Receipts are stored by the existing receipt workflow in EUR. The new transactional publisher reused that old result as its full-payment Advance gate.

### Correction

- `receipt_policy.invoice_eur` resolves a persisted **EUR invoice grand total** from the existing master/EUR total fields (`master_totals.grand_total`, `eur_totals.grand_total`, `total_eur`). If multiple authoritative EUR grand totals conflict at currency precision, the operation fails with **409 `INVOICE_CURRENCY_REVIEW_REQUIRED`**.
- If no explicit EUR master total exists, only an explicitly EUR invoice can use its legacy EUR `order_amount` / `totals.grand_total` evidence for strict validation. Unknown/invalid currency, missing non-EUR master total, net/subtotal-only evidence or ambiguous totals fail safely. Net-only evidence is not substituted for an invoice grand total that could include transport.
- Display `order_amount` / `totals` are not allowed to override a present authoritative EUR master total. This is also necessary for exact master values whose numeric compatibility mirrors may have lost precision. Customer-facing prices, totals, currencies and FX snapshots are left unchanged.
- `receipt_policy.receipt_eur` validates positive finite EUR amounts. New receipt writes persist `amount_decimal` and `payment_amount_decimal` exact strings, alongside legacy numeric mirrors. Existing labelled legacy numeric records are parsed through Decimal spelling; no historical record is backfilled/repriced.
- `payment_rollup` now sums and compares Decimal values, computes remainder/credit with the existing exact sum helper and returns exact rollup fields plus `comparison_currency=EUR`. Compatibility numeric values are emitted only after the financial decision. Receipt-specific previous-paid rollup also uses exact arithmetic.
- New receipt creation/editing, bank confirmation, mutable state rollups and publication enforce verified currency/amount evidence. Finalization always invokes strict currency validation. Direct `confirm_receipt`, `publish_final` and activation/terminal helpers share the appropriate protections, not merely a button condition.
- Unknown evidence does not advance a working lifecycle. Void/delete metadata cleanup may retain an old source rollup unchanged when it cannot be verified; it cannot promote it to paid/ready or supply new confirmation/finalization evidence.

### Foreign-currency receipts and FX policy

The inspected existing receipt API writes EUR and bank confirmation accepts EUR. There is **no verified foreign-receipt conversion representation/policy** in this module. A quote/display exchange rate is not evidence of a bank receipt's conversion. This batch does not invent a rate or trust frontend `exchange_rate`, `amount_eur` or similar crafted metadata. Non-EUR receipts return **422 `RECEIPT_CURRENCY_OR_AMOUNT_INVALID`**.

The requested “non-EUR receipt with valid conversion” positive case cannot be implemented honestly without an approved trusted conversion source/schema. Negative tests prove such client metadata cannot masquerade as verification. Non-EUR **display invoices with persisted EUR master totals** are supported and tested. Missing/currently changed display FX rates do not affect a comparison whose EUR total is already frozen. No rate service/provider was called or changed.

Unlabelled receipts may still be observed under the existing legacy read/previously-confirmed activation compatibility convention; this does not make them valid for a **new** bank confirmation or strict Advance publication. Those decisions require explicit stored currency evidence. No historical record was silently assigned a currency.

### Examples verified

| Persisted invoice | Confirmed receipt | Result |
| --- | --- | --- |
| EUR grand total 100 | EUR 100 | PAID; existing Advance finalization succeeds. |
| INR display 10,000, EUR grand total 100 | EUR 100 | PAID; final OC still displays INR 10,000 and retains EUR 100 master total. |
| USD display 120, EUR grand total 100 | EUR 99.99 | PARTIALLY_PAID; publication rejected atomically. |
| EUR grand total 100 | EUR 100.01 | PAID; EUR 0.01 credit, no mixed units. |
| EUR grand total 0.30, net amount 0.20 | EUR 0.10 + 0.20 | Exactly PAID at 0.30; invoiced grand total is not replaced by net. |
| EUR grand total 9007199254740992.01 | Exact receipt 9007199254740992.00, imprecise float mirror | PARTIALLY_PAID with exact remaining 0.01. |
| Non-EUR display amount and exchange rate only; no EUR grand total | EUR receipt | Rejected; no guessed conversion or persisted partial receipt after rollback. |
| USD/INR receipt with client-supplied `amount_eur`/rate | Any | Rejected; unsupported verification cannot be fabricated. |

## Tests, regressions and baseline comparison

All tests used the existing isolated MemoryStore/TestConfig harness: dotenv loading disabled, Mongo/provider settings cleared, synthetic credentials, outbound socket connections denied and document artifacts redirected into Temp. No persistent Mongo instance, production session, real mail/OTP, FX provider, migration or correction was used. Original-function replay used private namespaces and synthetic records only; it did not overwrite current modules or Git files.

### Execution record

| Run | Result / classification |
| --- | --- |
| Initial existing lifecycle/settlement/workspace check | 129 passed. |
| Initial Batch 1 targeted run | 74 passed, 1 test assertion failure: authorized void writes a transaction lock revision/timestamp; the assertion now checks that business state is unchanged while allowing those expected lock fields. |
| First expanded regression | 473 passed, 3 **new** failures, 86 deselected. Not classified as baseline: authoritative master totals were being over-checked against stale display mirrors in two ledger fixtures; the policy now prefers master totals. The third fixture omitted receipt currency even though the real writer persists EUR; it now explicitly models EUR and a separate negative test verifies missing currency rejection. |
| Targeted ledger/receipt verification after that correction | 129 passed. |
| Second expanded regression | 476 passed, 1 **new** legacy-cleanup regression, 86 deselected. Fixed by retaining unverified order rollups during void/delete rather than assigning a currency or blocking unpaid historical cleanup. |
| Extended Admin tests | Initially expected assignment removal to remove Admin access; source showed the existing `customers.view_all` grant. The tests now assert preservation of that actual grant, while customer-bearer/payout restrictions remain. No permission code was changed to accommodate the test. |
| Latest focused Batch 1 + existing payment/OC deletion suite | **87 passed** in 53.07 seconds: 83 Batch 1 tests and 4 existing deletion-flow tests. |
| Final consolidated relevant regression | **483 passed, 86 deselected**, 181.79 seconds. No newly introduced failure remains in the executed selection. Includes all 83 new checks plus the 400 prior selected cases. |
| Explicit 15-case baseline rerun | **15 failed, 97 deselected**, 15.72 seconds. Every failure matches the individually documented baseline assertion/status; none was counted as fixed or passing. |

The final consolidated selection includes calculations, publication lifecycle, ledger, settlements/reversals, workspace scope, Superadmin account policy, business structure, pricing, customer profile, receipt/OC deletion, order deletion and relevant quotation/order/payment/incentive API cases. Frontend/build/browser suites were not rerun for this backend-only batch; all frontend files remain byte-identical. Real Mongo transaction/concurrency/failover and live browser acceptance still require separately authorized infrastructure.

### Focused coverage

- Both API prefixes; cancelled/canceled/deleted markers across persisted lifecycle fields.
- Create, edit, resubmit and confirmation rejection; crafted client status, duplicate/retried rejected requests; unchanged source, receipts, ledger and financial audit on failed commands.
- Compatibility activation, direct rollup/working-writer checks, stale writer and materials-ready rejection; authorized cleanup without deletion of historical receipts or implicit reopening.
- Valid active receipt and positive partial activation; publication consistency and existing due date exactly +30 days.
- Employee own/other, manager team/unrelated, Admin existing authority, Superadmin existing authority; nested bearer aliases, exact/numeric scalar aggregates, hidden-recipient search, forged recipient/order IDs, product/group/pagination filtering boundaries, unauthenticated and unsupported roles.
- Customer visibility toggles and dedicated customer DTO contract; internal allocations do not inherit customer data; customer DTO does not inherit internal paid totals.
- EUR/USD/INR display scenarios, frozen EUR invoice evidence, multiple receipts, partial/exact/overpayment thresholds, rounding, large exact values, missing/invalid/conflicting currency, missing FX with known EUR basis, fake conversion metadata and missing invoice evidence rollback including counters.

### All 15 known baseline cases checked individually

| Case | Current failure versus documented original |
| --- | --- |
| `test_user_cannot_read_or_modify_incentive_configuration` | Same 401 vs 403. |
| `test_superadmin_can_delete_oc_and_lower_roles_remain_denied` | Same initial 401 vs 200. |
| `test_quotation_sequence_and_snapshot_immutability` | Same `MT-MONEDA-001` vs old `MT-MONEDA-DEMO-001` expectation. |
| `test_sent_quotation_can_be_resent_without_duplication_and_logs_event` | Same first-send 422 vs 200. |
| `test_customer_specific_quotation_sequences_are_independent` | Same retired-customer selection 403 vs 200. |
| `test_user_can_convert_own_authorized_quotation` | Same configuration 401 vs 200. |
| `test_user_cannot_convert_another_users_quotation_outside_scope` | Same 401 vs 403. |
| `test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm` | Same incentive GET 401 vs 200. |
| `test_authorized_admin_can_view_and_record_payment_but_not_confirm` | Same incentive GET 401 vs 200. |
| `test_order_confirmation_configuration_is_server_authoritative` | Same 403 vs 201. |
| `test_order_confirmation_rejects_more_than_five_additional_recipients` | Same 403 vs 422. |
| `test_order_confirmation_rejects_invalid_additional_recipient` | Same 403 vs 422. |
| `test_non_superadmin_cannot_confirm_payment` | Same 401 vs 403. |
| `test_category_incentive_configuration_is_superadmin_only` | Same configuration GET 401 vs 200. |
| `test_india_inr_display_creates_eur_tax_free_quotation` | Same retired-customer selection 403 vs 200. |

These baseline failures remain explicit outstanding test debt. They were not used to dismiss any newly introduced failure above. The final regression selection's 86 deselections comprise these known cases and unrelated API cases, not 86 passing tests.

## Exact files/functions changed in Batch 1

Existing files:

1. `backend/app/finance/service.py` — `payment_rollup` exact EUR comparison/metadata; `sync_order_payment_state` terminal preservation, strict financial evidence and bounded historical-cleanup behavior.
2. `backend/app/finance/publication.py` — new `require_receipt_source_live`; guards in `confirm_receipt`, `reconcile_activation`, `publish_final`; verified receipt amount/currency and strict finalization rollup.
3. `backend/app/finance/routes.py` — create/update/submit receipt guards and exact fields; policy error handling; allowlisted/scoped legacy incentive DTOs, totals, list/detail/customer authorization; exact previous-paid rollup; void/delete cleanup integration.
4. `backend/app/orders/routes.py` — `_write_working_order` terminal source guard and CAS exclusions, preventing another implicit readiness/item reopening route.
5. `backend/tests/test_commission_lifecycle.py` — shared synthetic receipt fixture now explicitly includes EUR, matching the real receipt producer. Existing assertions preserved.
6. `backend/tests/test_api.py` — one receipt lifecycle fixture explicitly supplies EUR on the source/receipt; prior Step 2 edits and all test assertions preserved.

New files:

7. `backend/app/finance/receipt_policy.py` — persisted terminal-state and exact EUR evidence policy, no FX calls.
8. `backend/tests/test_commission_remediation_batch1.py` — 83 focused checks.
9. `docs/audit/moneda-commission-remediation-batch1-report.md` — this report.

No other existing file is intended to differ from the pre-Batch-1 hash inventory. Exact calculation, ledger, settlement, workspace, business logic and frontend implementations are preserved. No role grants, new dependencies, environment/configuration changes or startup migration were added. The original final audit report is preserved as historical evidence, not edited to erase its findings.

## Corrected lifecycle and currency flow

```mermaid
flowchart TD
    R[Authorized receipt operation] --> T{Persisted source or linked OC terminal?}
    T -->|Yes| X[409 ORDER_TERMINAL; transaction rolls back]
    T -->|No| E{Verified EUR receipt amount/currency?}
    E -->|No| F[422; no guessed FX conversion]
    E -->|Yes| I[Store exact decimal strings plus compatibility mirrors]
    I --> C[Explicit Superadmin bank confirmation]
    C --> V{Persisted EUR invoice grand total verified?}
    V -->|No / conflicting| U[409 currency review; no live-state promotion]
    V -->|Yes| S[Exact Decimal sum of confirmed EUR receipts]
    S --> A{Advance: confirmed EUR sum covers EUR invoice?}
    A -->|No| P[Remain partial/pending; finalization denied]
    A -->|Yes| O[Existing authorized atomic final OC publication]
    O --> L[Unchanged exact commission snapshots and accrual ledger]
    L --> D[Existing positive receipt plus 30-day settlement eligibility]
    Z[Explicit void/delete cleanup] --> Q[Retain history and terminal state; never invent missing units]
```

## Remaining risks / Batch 2 dependencies

- Final-audit H4 (legacy timezone-naive date reader), H5 (real Mongo transaction readiness), M1/M2 (empty-liability archive and legacy-read false PAID/correction interaction), M3 (fresh token review UX), M4 (projection scale/global quarantine) and unrelated bundle/template issues are **not** declared fixed by this batch.
- Legacy read-side total/status refresh behavior remains outside this batch except that unauthorized rows are not refreshed. Existing historical precision and unattributed legacy payment amounts still require review; scoped null fields do not establish a new settlement allocation.
- A trusted foreign-receipt conversion policy and evidence schema would need separate approval before any positive non-EUR receipt-conversion path can be enabled. No client FX value is sufficient.
- Real Mongo replica-set concurrency/rollback/failover, actual production-like browser/API flow and operational acceptance remain unverified. The transaction requirement was not weakened.
- The existing main push workflow is deployment-coupled; no commit/push/deployment is authorized or performed here.

## Final integrity and stop boundary

Before editing, the index was empty on `main`; the complete existing worktree was inventoried and hashed (331 versionable files including the final audit report). Necessary changes are limited to the nine files above. All unrelated changes, frontend work, earlier reports and business rules remain preserved. No historical persistent data was modified, repriced, migrated or backfilled. Final hash/diff/test evidence is appended below.

No commit, push, deployment, VPS access, production access or persistent development database access occurred. **Stop after Batch 1. Do not begin Batch 2 automatically.**

Final integrity evidence: SHA-256 comparison retained all **331 pre-existing versionable files**. Exactly the six existing implementation/fixture files listed above changed; the other **325 remain byte-identical**, including the original final audit, all earlier reports, the canonical calculation engine, ledger, settlements, business logic, all frontend files and the unrelated quotation template. Exactly three new versionable files were added (policy, focused tests and this report). Branch and HEAD are unchanged; index remains empty. Changed Python syntax checks and `git diff --check` passed. No dependency/configuration change or historical persistent-data mutation was introduced. The complete changeset and Batch 1 additions were reviewed; prior work was not reset, discarded or overwritten.
