# Moneda commission system — Step 6 UI and readiness report

Date: 2026-12-01 (Asia/Calcutta). Worktree: existing `main`, HEAD `1af03028b1c7784ac428cbc862b485cbb01e5f68`. No commit or push.

## Delivered interface

The commission workspace replaces the shared legacy incentive screen with four sections. It uses the existing Moneda charcoal, red and yellow palette, typography, page scaffold, buttons, dialogs, notifications, API client and authentication/session behavior. Styling is scoped to the commission workspace and its action forms.

| Section | Route | Behavior |
| --- | --- | --- |
| Overview | `/incentives/overview` | Separate backend totals by recipient category and currency: accrued, eligible, pending, settled, reversed, recovery and available. Explains that accrued does not mean payable. |
| Commission Rules | `/incentives/rules` | Existing configurator plus effective saved user/manager percentages and connected-manager display. Preserves existing scopes and permissions; validates percentage inputs and requires confirmation before saving. |
| Allocations | `/incentives/allocations` | Order/customer, recipient/category, product line, exact base/rate/accrual, backend availability/state, and read-only detail/audit trail. |
| Settlements | `/incentives/settlements` | Recipient account balances, approval/payment records, references/dates/actors, partial settlement, payment recording, pending cancellation and traceable reversal/recovery history. |

Existing `/incentives`, `/incentives/user` and `/incentives/payouts` paths remain aliases. `/incentives/customer` opens the allocation view with the customer category selected. Sidebar changes are limited to commission links. No unrelated page was redesigned.

## Rules and historical calculations

The Rules page calls the existing admin configurator projection and existing configuration write APIs. It displays backend-resolved percentages for the chosen customer type/product, including individual user rate, connected manager and separate manager team/creator rate. No browser calculation determines effective rates.

The existing authority distinction remains visible: Admins with `incentives.manage` can edit supported generic/product rules; individual configurations still require Superadmin. Ordinary employees cannot access the rule editor. No permission grant, progressive slab or employee–manager-specific override was added. Inputs retain 0–100% in 0.5% steps and server-side ceilings; confirmation explicitly says changes apply to future OCs and preserve historical snapshots. Success reloads saved configuration; backend errors remain visible.

Allocation detail shows source/publication/accrual identifiers, product, customer, frozen recipient, exact calculation base and rate, original accrued amount, calculation timestamp and original actor where recorded. It displays live backend state and separate amount buckets, eligibility reasons and linked financial movements/reversal reasons. No historical snapshot editor exists.

Historical records have a separate paginated read-only section. Their observed line values are explicitly marked **precision unverified**, scoped per recipient and excluded from exact financial totals. No numeric legacy value is converted into a newly exact entitlement. Historical records are listed across the actor's authorized history separately from the exact-ledger filters, as the UI states; unknown historical recipient/payment mappings are not guessed.

## Authoritative financial integration

Step 5 calculation/state/transaction functions remain unchanged. The frontend uses:

- GET `/commission-settlements/balances?view=workspace` for the scoped presentation projection.
- GET `/commission-settlements/<id>` for the existing fresh completion token.
- POST `/commission-settlements/approve` for recipient-specific approval/reservation.
- POST `/commission-settlements/<id>/record-payment` for internal recording of completed payment.
- POST `/commission-settlements/<id>/cancel` for explicit release of an unpaid reservation.
- POST `/commission-reversals` for linked correction and recovery obligations.
- Existing `/admin/incentive-configurator` and rule/individual configuration APIs for Rules.

All routes retain `/api` and `/api/v1` registrations. Rather than add a duplicate financial endpoint, the existing balance read endpoint accepts an explicit workspace view. Its old default contract remains Superadmin-only and unchanged.

`commission_view.py` is a read-only presentation layer around Step 5 `project`. It joins safe source labels, projects whitelisted workflow/audit facts, applies authorization and filters, pages results, and sums **existing exact bucket values** using the existing Decimal sum helper. It does not resolve a percentage, multiply a base, invent financial states, activate an accrual or write to storage.

Reports group separately by category/currency and recipient/category/currency. Totals cover all authorized matching accruals rather than just the current page. Date filters select the accrual creation cohort in UTC; the associated settlement history is not mislabeled as a cash-payment-date period report. Filters support search, date range, recipient, category, currency, financial state, source/final order ID, customer and exact accrual ID. Entry, settlement and historical pages are handled separately.

`exactMoney` formats decimal strings through string operations, preserving very large amounts and original fractional precision. It rejects numeric/unknown values as unverified rather than using JavaScript floating point. No browser sum, commission multiplication, balance subtraction or FX conversion exists.

## Financial actions and states

The UI displays ACCRUED, ELIGIBLE_FOR_SETTLEMENT, PENDING_SETTLEMENT, PARTIALLY_SETTLED, SETTLED and REVERSED from the backend. Recovery is a separate explicit amount and linked correction, never a negative available balance or automatic payroll deduction. Eligible denotes economic entitlement, including reserved/paid portions; available excludes both. The UI explains this distinction.

Approval accepts an exact positive amount for a selected original accrual, supporting partial settlement. Payment recording has no editable amount/recipient fields. It requires payment reference, method, payment date and explicit confirmation; it does not transfer funds. An unpaid reservation can instead be cancelled with a reason. Reversals require an exact correction, reason and confirmation; linked recovery is visible in financial details and account totals.

Forms prevent duplicate submission and carry a stable per-dialog idempotency key. Fresh backend tokens/evidence are obtained immediately before commands, and the backend still rechecks source, identity, eligibility, balances and authority inside its transaction. Success refreshes financial records. On failure or an ambiguous network outcome, no success is assumed: resubmission is disabled and displayed records are cleared until refresh/review. Backend validation and sanitized transaction errors are shown. No blind automatic retry/new payout key is generated after uncertainty.

Loading, empty, stale/error, retry and success states are explicit. Requests use a revision counter to prevent an older response overwriting a newer filter result. A generated-at timestamp identifies the financial snapshot. No screen open or background read can approve/pay an amount.

## Authorization and privacy

- Superadmin can read the full authorized workspace and use existing Step 5 commands. Self-approval and self-payment recording remain blocked.
- Ordinary Admin reads remain within existing customer access. Generic rate editing requires existing `incentives.manage`; individual rate edits and settlement writes remain unavailable.
- Employees receive only their own attributable internal entries, scoped totals and associated history.
- Managers receive only existing authorized team/self information; unrelated manager recipients are excluded.
- Customer bearer records additionally require the existing customer-incentive visibility policy. Ordinary Admin does not silently acquire customer-bearer visibility. Crafted filters cannot widen scope.
- Settlement and reversal APIs retain their original service-layer Superadmin checks. Scoped read responses do not return a usable balance token to lower roles.
- Backend capability flags govern visible actions. Lost eligibility disables payment recording while a valid pending cancellation can remain available. Source-integrity failures disable unsafe actions.
- New responses whitelist source labels, calculation facts, actors, references and financial movements. No bank account details, credentials, cookies, GPS coordinates or OTPs are exposed by this view. Existing bank-detail endpoints and restrictions are unchanged.

Customer incentives remain accrued only: the UI explains the missing verified beneficiary mapping and unapproved customer eligibility policy. No beneficiary creation, remapping or payout bypass was introduced. Customer corrections retain the original frozen bucket under Step 5 policy.

## Reports and exports

Overview and settlement account tables form exact scoped financial reports with category/currency separation. Allocations provide the source detail and financial movements needed to trace each report amount. Legacy observations stay separate. Existing report and quotation-export APIs remain untouched. No commission export existed in the inspected frontend/backend, so no new export dependency or misleading client-side financial CSV calculation was added.

## Validation results and boundaries

All backend tests use the existing isolated MemoryStore harness: dotenv loading disabled, Mongo URI blank, outbound socket connections denied, synthetic credentials and test fixtures, and temporary PDF/upload directories. No production or development database was contacted or changed, and no migration/repair script ran.

| Check | Result |
| --- | --- |
| Initial scoped report/API suite | 10 passed after fixing a test's decimal-display assumption (`100` and `100.00` are equal exact values). |
| Expanded scope and manager-creator tests | Valid employee and manager sessions verify exact recipient privacy. A manager fixture initially retained itself as its direct manager; corrected to the supported creator-only source shape. |
| Consolidated backend regression | **397 passed, 86 deselected**, 81.96 seconds. Includes calculations, lifecycle, ledger, settlements, workspace, Superadmin account policy, business structure, pricing, customer profile, payment/OC deletion, order deletion and relevant quotation/order/payment/incentive API cases. |
| Final affected backend regression | **135 passed**, 31.98 seconds: 16 workspace/report tests + 68 settlement tests + 51 ledger tests after historical/capability/integrity additions. Final source-order-filter assertion was subsequently rerun with all 16 workspace tests: **16 passed**, 8.54 seconds. |
| Explicit baseline recheck | **15 failed, 97 deselected**. All failed at the same assertions/status differences documented in Step 2; no newly different failure was dismissed as baseline. |
| Frontend unit/regression tests | **27 passed**: six exact-format/reason tests and 21 existing mandatory login-location tests. |
| TypeScript | `node node_modules/typescript/bin/tsc --noEmit` passed. |
| Production build | `node node_modules/vite/bin/vite.js build --outDir <temporary directory>` passed; 1,606 modules. The repository's existing dist folder was preserved. |
| Configured lint | No lint script/configured frontend lint command exists in `package.json`; TypeScript strict/no-unused checks and executable tests were run. No unrelated lint tooling was installed. |
| Real Chromium UI fixture | **27 responsive/action checks passed**. 1440/768/390px: all four sections have no document overflow. Desktop and mobile screenshots were inspected. Tests exercise detail/audit views, customer denial, employee action hiding, approval payload, payment payload without editable amount, reversal, pending cancellation, confirmation rejection/acceptance, rate step validation, empty/filter state, report failure/retry, transaction failure and dialog bounds. |
| Diff/preservation | Final `git diff --check` and prior-work hash comparison recorded below. |

Browser checks use the real page/components and a synthetic API contract fixture. They do **not** prove a live browser-to-Flask session or deployed backend integration. Backend HTTP/service tests independently exercise the real financial engine and authorization with valid synthetic sessions. A browser fixture initially selected a closing dialog before its close event removed it; the test now waits for removal before opening the next dialog. The corrected run passes; no application financial rule was changed to accommodate that test.

The production build retains a warning for a main chunk above 500 kB (about 550 kB before gzip). The prior architecture eagerly imports the broader application; unrelated chunk refactoring was not performed. Build output under a temporary directory also notes that Vite will not empty an outside-root directory; no deletion was requested.

### Explicit baseline failures

The 15 failures were rerun separately and compared individually:

- `test_user_cannot_read_or_modify_incentive_configuration`: 401 versus expected 403.
- `test_superadmin_can_delete_oc_and_lower_roles_remain_denied`: 401 versus expected 200.
- `test_quotation_sequence_and_snapshot_immutability`: existing `MT-MONEDA-001` versus old `MT-MONEDA-DEMO-001` expectation.
- `test_sent_quotation_can_be_resent_without_duplication_and_logs_event`: 422 versus expected 200.
- `test_customer_specific_quotation_sequences_are_independent`: retired customer selection 403 versus expected 200.
- `test_user_can_convert_own_authorized_quotation`: 401 versus expected 200.
- `test_user_cannot_convert_another_users_quotation_outside_scope`: 401 versus expected 403.
- `test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm`: 401 versus expected 200.
- `test_authorized_admin_can_view_and_record_payment_but_not_confirm`: 401 versus expected 200.
- `test_order_confirmation_configuration_is_server_authoritative`: 403 versus expected 201.
- `test_order_confirmation_rejects_more_than_five_additional_recipients`: 403 versus expected 422.
- `test_order_confirmation_rejects_invalid_additional_recipient`: 403 versus expected 422.
- `test_non_superadmin_cannot_confirm_payment`: 401 versus expected 403.
- `test_category_incentive_configuration_is_superadmin_only`: 401 versus expected 200.
- `test_india_inr_display_creates_eur_tax_free_quotation`: retired customer selection 403 versus expected 200.

The consolidated 86 deselections comprise these known baseline cases plus unrelated API cases. They are not counted as passing. No full unrelated backend suite was claimed.

## End-to-end financial scenario coverage

| Scenario | Evidence |
| --- | --- |
| User creator: employee + manager | Existing calculation/lifecycle suites and workspace scoped totals. |
| Manager creator only | Workspace manager-created publication/report test plus existing creator-policy calculations. |
| Customer bearer separated | Real publication/ledger/report tests; browser denial detail. |
| Positive partial receipt, existing 30-day due condition | Step 5 eligibility tests; no full-receipt or new waiting rule. |
| Approval, partial payment, remaining amount, full payment | Step 5 command/API tests and workspace report reconciliation; browser approval/payment contract checks. |
| Reversal before, after partial, after full payment | Step 5 linked movement/recovery tests and report reconciliation; browser reversal contract. |
| Duplicate/concurrent approval/payment/reversal | Existing transaction/idempotency/rollback tests; UI duplicate prevention. |
| Customer payout blocked | Service/API tests, report capabilities and browser detail explanation. |
| Historical readable, precision uncertain | Historical scope/pagination tests and read-only UI details; excluded from exact totals. |
| Different currencies | Existing ledger/settlement separation tests; exact formatter; scoped report currency filter. |
| Permissions | Superadmin account-policy suite, Step 5 direct/API denial tests and valid employee/manager workspace sessions. |

## MongoDB and deployment readiness

The Step 3 transaction architecture remains unchanged: Mongo snapshot transactions, majority write concern, source locks, driver retry and no sequential fallback. Existing contract tests and MemoryStore rollback/concurrency tests pass. The repository's standalone Docker Mongo configuration does not establish replica-set transaction support. No live Mongo topology was contacted and no persistent test Mongo was provisioned. **Production transaction readiness is unverified.**

Before a separately authorized rollout: verify a transaction-capable Mongo topology and collection provisioning/index needs, exercise real multi-connection concurrency/failover, run a staging browser-to-backend workflow with valid sessions, review deployment headers and production browser behavior, and resolve/review historical unknown financial activity. Do not enable customer payouts without the missing beneficiary/eligibility decisions. Recovery collection/discharge and commercial refund allocation remain unapproved; this UI only shows the existing obligation/correction records.

Read projections currently scan financial history and join source labels; high-volume query/index performance remains unverified. Tokens and financial quarantine retain Step 5's conservative global behavior. A UTC-accrual-cohort report is not a dedicated cash-basis/payment-date accounting report. No production login, payout, bank transfer or deployment success is claimed.

## Exact Step 6 files

Existing files changed:

1. `backend/app/finance/routes.py` — optional scoped workspace presentation on the existing balance endpoint; default and mutation contracts unchanged.
2. `frontend/src/state/store.ts` — commission routes/legacy aliases.
3. `frontend/src/layouts/shell.ts` — commission navigation labels/links only.
4. `frontend/src/pages/incentive-configurator.ts` — effective saved matrix, role-aware controls and save confirmations.
5. `frontend/src/styles/main.css` — import scoped commission stylesheet.

New files:

6. `backend/app/finance/commission_view.py` — read-only scoped report/enrichment.
7. `backend/tests/test_commission_workspace.py` — financial report/scope/API tests.
8. `frontend/src/api/commission.ts` — typed existing API integrations.
9. `frontend/src/pages/commission-workspace.ts` — four-section UI and guarded action/detail forms.
10. `frontend/src/utils/commission-display.ts` — exact string formatting and reason labels.
11. `frontend/src/styles/commission.css` — scoped responsive layout.
12. `frontend/tests/commission-display.test.mjs` — exact-format/security presentation tests.
13. `frontend/tests/commission-browser.html` — isolated fixture entrypoint.
14. `frontend/tests/commission-browser-fixture.ts` — synthetic API contracts; no real authentication/backend calls.
15. `frontend/tests/commission-browser.mjs` — Chromium/CDP responsive/action validation using existing local browser installation, no new dependency.
16. `docs/audit/moneda-commission-step6-ui-validation-report.md` — this report.

No package dependency, seed, migration, calculation, financial-state command, VPS configuration, bank integration or unrelated application page changed.

## Complete system flow

```mermaid
flowchart TD
    Q[Quotation] --> O[Working Order: frozen creator and commercial context]
    O --> C[Existing exact fixed-percentage calculation]
    C --> P[Atomic final OC and snapshot publication]
    P --> L[Append-only recipient accrual ledger]
    L --> V[Scoped overview, allocations and financial reports]
    L --> E{Verified positive receipt and existing 30-day due date?}
    E -->|Missing / not due / customer beneficiary unverified| A[Accrued and unavailable; explicit reason]
    E -->|Verified employee or manager| B[Backend eligible and unreserved balance]
    B --> S[Explicit Superadmin approval: reservation]
    S --> T[Recheck eligibility, authority and fresh balance]
    T --> R[Explicit completed-payment recording]
    R --> D[Atomic release and settlement debit]
    S -->|Explicit unpaid cancellation| B
    L --> X[Reasoned linked reversal]
    D --> X
    X --> K[Separate recovery obligation if cash exceeds remaining entitlement]
    D --> F[Read-only reconciliation and audit trace]
    X --> F
    V --> F
```

## Preservation and stop boundary

A temporary baseline copied and hashed all 24 files dirty/untracked before Step 6. All remain present. Of those files, only `backend/app/finance/routes.py` changed, limited to the optional scoped read-view integration shown above; all other 23—including calculation, publication, ledger, settlements, existing tests, prior audit documents and the unrelated quotation-template edit—remain byte-for-byte unchanged. Clean frontend files have only the documented commission edits. No reset, stash, clean, branch switch or history rewrite occurred.

Final checks and any final rerun evidence are appended below. Work remains uncommitted on `main` with an empty index. No commit, push, deployment, VPS access, production access, persistent database mutation or migration occurred. **Stop after Step 6.**

Final evidence: TypeScript and the reviewed production build passed after the last source edits (main chunk 550.29 kB, 143.86 kB gzip; existing large-chunk warning retained). Chromium repeated all 27 checks successfully. Final screenshots are in `C:\Users\athul\AppData\Local\Temp\moneda-commission-ui-gOaeyf` (`overview-1440.png`, `overview-768.png`, `overview-390.png`). `git diff --check` and new-file whitespace checks passed. All 24 prior files remain present, 23 byte-identical; the only shared prior file modified is the reviewed optional workspace-read addition in finance routes. Index empty; branch and HEAD unchanged.
